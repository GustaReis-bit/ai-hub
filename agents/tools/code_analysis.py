"""Análise estática. Lê o código sem nunca executá-lo."""

from __future__ import annotations

import ast
import asyncio
import json
import re
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from agents.core.contracts import Permission
from agents.core.errors import ToolError
from agents.core.tools import Tool, ToolContext
from agents.tools.workspace import iter_files, read_text, resolve

MAX_FINDINGS = 80
JS_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
CODE_SUFFIXES = JS_SUFFIXES | {".py", ".java", ".sql"}


@dataclass(frozen=True)
class Finding:
    severity: str
    line: int
    rule: str
    message: str


SECRET_ASSIGNMENT = re.compile(
    r"""(?i)\b[\w-]*(password|passwd|senha|secret|api_?key|access_?token|private_?key)[\w-]*["']?\s*[:=]\s*["']([^"'\s]{6,})["']"""
)
PLACEHOLDER = re.compile(r"(?i)^(\$\{|\{|<|your|sua|change|example|exemplo|xxx|\*+$|test|dummy|placeholder)")
JS_RULES = [
    ("alta", r"\beval\s*\(", "js-eval", "eval() executa texto como código."),
    ("alta", r"new\s+Function\s*\(", "js-function", "new Function() executa texto como código."),
    (
        "alta",
        r"dangerouslySetInnerHTML",
        "js-inner-html",
        "HTML sem escape: risco de XSS se vier de usuário.",
    ),
    ("alta", r"\.innerHTML\s*=", "js-inner-html", "innerHTML com dado externo permite XSS."),
    ("alta", r"\.(query|execute|raw)\s*\(\s*`[^`]*\$\{", "sql-injection", "SQL montado com interpolação."),
    ("média", r"rejectUnauthorized\s*:\s*false", "tls-off", "Verificação de certificado TLS desligada."),
    ("média", r"catch\s*(\([^)]*\))?\s*\{\s*\}", "empty-catch", "Erro ignorado em silêncio."),
    ("baixa", r":\s*any\b", "ts-any", "'any' desliga a checagem de tipos."),
]
JAVA_RULES = [
    ("alta", r"Runtime\.getRuntime\(\)\.exec", "java-exec", "Execução de comando: valide os argumentos."),
    ("alta", r"(execute|executeQuery|executeUpdate)\s*\(\s*\".*\"\s*\+", "sql-injection", "SQL concatenado."),
    ("média", r"catch\s*\([^)]*\)\s*\{\s*\}", "empty-catch", "Erro ignorado em silêncio."),
    ("baixa", r"\.printStackTrace\(\)", "java-stacktrace", "Use um logger em vez de printStackTrace()."),
]


def _dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    return node.id if isinstance(node, ast.Name) else "?"


SQL_MESSAGE = "SQL montado com texto: use parâmetros."
SQL_START = re.compile(
    r"\s*(SELECT\s.+\sFROM|INSERT\s+INTO|UPDATE\s.+\sSET|DELETE\s+FROM)\s", re.IGNORECASE | re.DOTALL
)


def _is_sql(node: ast.AST) -> bool:
    return any(
        isinstance(n, ast.Constant) and isinstance(n.value, str) and SQL_START.match(n.value + " ")
        for n in ast.walk(node)
    )


def _dynamic_string(node: ast.expr) -> bool:
    if isinstance(node, ast.JoinedStr):
        return any(isinstance(part, ast.FormattedValue) for part in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add | ast.Mod):
        return any(isinstance(n, ast.Constant) and isinstance(n.value, str) for n in ast.walk(node))
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format"


def analyze_python(source: str) -> Iterator[Finding]:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as exc:
        line = getattr(exc, "lineno", None) or 1
        yield Finding("alta", line, "syntax-error", f"Erro de sintaxe: {getattr(exc, 'msg', exc)}")
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            yield from _check_call(node)
        elif isinstance(node, ast.JoinedStr | ast.BinOp) and _dynamic_string(node) and _is_sql(node):
            yield Finding("alta", node.lineno, "sql-injection", SQL_MESSAGE)
        elif isinstance(node, ast.ExceptHandler):
            if node.type is None:
                yield Finding("média", node.lineno, "bare-except", "'except:' captura até interrupções.")
            if all(isinstance(s, ast.Pass) for s in node.body):
                yield Finding("média", node.lineno, "silent-except", "Erro ignorado em silêncio.")
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield from _check_function(node)
        elif isinstance(node, ast.ImportFrom) and any(a.name == "*" for a in node.names):
            yield Finding("baixa", node.lineno, "star-import", "'import *' esconde a origem dos nomes.")


def _check_call(node: ast.Call) -> Iterator[Finding]:
    name = _dotted(node.func)
    keywords = {k.arg: k.value for k in node.keywords}

    def is_bool(key: str, value: bool) -> bool:
        given = keywords.get(key)
        return isinstance(given, ast.Constant) and given.value is value

    if name in {"eval", "exec"}:
        yield Finding("alta", node.lineno, "code-exec", f"{name}() executa texto como código.")
    if name in {"os.system", "os.popen"} or is_bool("shell", True):
        yield Finding("alta", node.lineno, "shell-injection", "Comando via shell: use lista de argumentos.")
    if name in {"pickle.load", "pickle.loads"}:
        yield Finding("alta", node.lineno, "unsafe-pickle", "pickle executa código ao ler dados externos.")
    if name == "yaml.load" and "Loader" not in keywords and len(node.args) < 2:
        yield Finding("alta", node.lineno, "unsafe-yaml", "Use yaml.safe_load().")
    if name in {"hashlib.md5", "hashlib.sha1"}:
        yield Finding("média", node.lineno, "weak-hash", f"{name} é fraco para uso em segurança.")
    if is_bool("verify", False):
        yield Finding("média", node.lineno, "tls-off", "Verificação de certificado TLS desligada.")
    if is_bool("debug", True) and name.endswith(".run"):
        yield Finding("média", node.lineno, "debug-on", "Modo debug ligado expõe o sistema em produção.")
    if name.split(".")[-1] in {"execute", "executemany"} and node.args and _dynamic_string(node.args[0]):
        yield Finding("alta", node.lineno, "sql-injection", SQL_MESSAGE)


def _check_function(node: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterator[Finding]:
    defaults = [*node.args.defaults, *(d for d in node.args.kw_defaults if d is not None)]
    if any(isinstance(d, ast.List | ast.Dict | ast.Set) for d in defaults):
        yield Finding("média", node.lineno, "mutable-default", f"{node.name}: valor padrão mutável.")
    length = (node.end_lineno or node.lineno) - node.lineno + 1
    if length > 60:
        yield Finding("baixa", node.lineno, "long-function", f"{node.name} tem {length} linhas.")
    branches = sum(
        isinstance(
            n, ast.If | ast.For | ast.AsyncFor | ast.While | ast.ExceptHandler | ast.BoolOp | ast.IfExp
        )
        for n in ast.walk(node)
    )
    if branches > 12:
        yield Finding("média", node.lineno, "complexity", f"{node.name} tem {branches} desvios.")


def analyze(suffix: str, source: str) -> list[Finding]:
    findings: list[Finding] = []
    if suffix == ".py":
        findings += analyze_python(source)
    rules = JS_RULES if suffix in JS_SUFFIXES else JAVA_RULES if suffix == ".java" else []
    for severity, pattern, rule, message in rules:
        for match in re.finditer(pattern, source):
            findings.append(Finding(severity, source.count("\n", 0, match.start()) + 1, rule, message))
    for number, line in enumerate(source.splitlines(), start=1):
        secret = SECRET_ASSIGNMENT.search(line)
        if secret and not PLACEHOLDER.match(secret.group(2)):
            findings.append(
                Finding("alta", number, "hardcoded-secret", "Possível segredo escrito no código.")
            )
    order = {"alta": 0, "média": 1, "baixa": 2}
    return sorted(set(findings), key=lambda f: (order[f.severity], f.line, f.rule))


class AnalyzeCodeArgs(BaseModel):
    path: str = Field(default=".", description="Arquivo ou pasta com o código")


async def analyze_code(args: AnalyzeCodeArgs, ctx: ToolContext) -> str:
    def work() -> str:
        root = ctx.workspace.resolve()
        target = resolve(root, args.path)
        if not target.exists():
            raise ToolError(f"Caminho não encontrado: {args.path}")
        candidates = [target] if target.is_file() else list(iter_files(root, target))
        files = [p for p in candidates if p.suffix.lower() in CODE_SUFFIXES]
        if not files:
            return "Nenhum arquivo de código reconhecido (Python, JavaScript, TypeScript, Java ou SQL)."
        lines: list[str] = []
        skipped = 0
        for path in files:
            try:
                found = analyze(path.suffix.lower(), read_text(path))
            except ToolError:
                skipped += 1
                continue
            lines += [
                f"{path.relative_to(root)}:{f.line} [{f.severity}] {f.rule}: {f.message}" for f in found
            ]
        names = [p.name.lower() for p in candidates]
        tests = sum(bool(re.search(r"(^test_|_test\.|\.test\.|\.spec\.|tests?\.java$)", n)) for n in names)
        summary = (
            f"{len(files)} arquivo(s) analisado(s), {len(lines)} achado(s), {tests} arquivo(s) de teste."
        )
        if skipped:
            summary += f" {skipped} arquivo(s) não puderam ser lidos."
        if len(lines) > MAX_FINDINGS:
            lines = [*lines[:MAX_FINDINGS], f"[... {len(lines) - MAX_FINDINGS} achados omitidos]"]
        return "\n".join([summary, *lines, "Regras automáticas: confirme cada achado lendo o código."])

    return await asyncio.to_thread(work)


class CheckSyntaxArgs(BaseModel):
    path: str = Field(description="Arquivo .py, .json ou .toml")


async def check_syntax(args: CheckSyntaxArgs, ctx: ToolContext) -> str:
    def work() -> str:
        path = resolve(ctx.workspace, args.path)
        source = read_text(path)
        return _syntax_report(path, source)

    return await asyncio.to_thread(work)


def _syntax_report(path: Path, source: str) -> str:
    try:
        match path.suffix.lower():
            case ".py":
                ast.parse(source)
            case ".json":
                json.loads(source)
            case ".toml":
                tomllib.loads(source)
            case other:
                raise ToolError(f"Não há verificador de sintaxe para '{other}'.")
    except SyntaxError as exc:
        return f"Sintaxe inválida em {path.name}, linha {exc.lineno}: {exc.msg}"
    except ValueError as exc:
        return f"Sintaxe inválida em {path.name}: {exc}"
    return f"Sintaxe válida: {path.name}. Isso não garante que o comportamento esteja correto."


TOOLS = [
    Tool(
        "analyze_code",
        "Análise estática de segurança e qualidade em um arquivo ou pasta, sem executar o código.",
        AnalyzeCodeArgs,
        Permission.READ_FILES,
        analyze_code,
    ),
    Tool(
        "check_syntax",
        "Verifica a sintaxe de um arquivo .py, .json ou .toml, sem executá-lo.",
        CheckSyntaxArgs,
        Permission.READ_FILES,
        check_syntax,
    ),
]
