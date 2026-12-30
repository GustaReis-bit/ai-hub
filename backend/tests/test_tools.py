"""Ferramentas e seus limites de segurança."""

from __future__ import annotations

import asyncio
import subprocess
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from agents.core.errors import ToolError
from agents.core.tools import ToolContext, TransactionData
from agents.tools import finance, workspace
from agents.tools.code_analysis import AnalyzeCodeArgs, analyze, analyze_code
from app.services.sandbox import DockerSandbox
from tests.support import TODAY


def context(path: Path) -> ToolContext:
    return ToolContext(workspace=path, today=TODAY)


@pytest.mark.parametrize(
    "path",
    [
        "../fora.txt",
        "/etc/passwd",
        "a/../../fora.txt",
        ".env",
        "sub/.env.local",
        "chave.pem",
        ".git/config",
        "a\0b",
    ],
)
async def test_forbidden_paths(path: str, tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    (tmp_path / "fora.txt").write_text("segredo")
    with pytest.raises(ToolError, match="Acesso negado|relativos|inválido"):
        await workspace.read_file(workspace.ReadFileArgs(path=path), context(root))


async def test_symlink_cannot_escape(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    (tmp_path / "fora.txt").write_text("segredo")
    (root / "link.txt").symlink_to(tmp_path / "fora.txt")
    (root / "pasta").symlink_to(tmp_path)
    for path in ("link.txt", "pasta/fora.txt"):
        with pytest.raises(ToolError, match="Acesso negado"):
            await workspace.read_file(workspace.ReadFileArgs(path=path), context(root))
    assert "segredo" not in await workspace.search_files(
        workspace.SearchFilesArgs(text="segredo"), context(root)
    )
    assert await workspace.list_files(workspace.ListFilesArgs(), context(root)) == "A pasta está vazia."


async def test_long_file_is_read_in_parts(tmp_path: Path) -> None:
    content = "".join(f"linha {i}\n" for i in range(3000))
    (tmp_path / "longo.txt").write_text(content)
    parts = []
    for page in (1, 2, 3, 4):
        out = await workspace.read_file(
            workspace.ReadFileArgs(path="longo.txt", page=page), context(tmp_path)
        )
        assert out.startswith(f"[longo.txt - parte {page} de 4]\n")
        parts.append(out.split("\n", 1)[1])
    assert "".join(parts) == content


async def test_binary_and_broken_pdf_are_explained(tmp_path: Path) -> None:
    (tmp_path / "a.bin").write_bytes(b"\x00\x01")
    (tmp_path / "a.pdf").write_bytes(b"isto nao e um pdf")
    for name, message in (("a.bin", "binário"), ("a.pdf", "ler o PDF")):
        with pytest.raises(ToolError, match=message):
            await workspace.read_file(workspace.ReadFileArgs(path=name), context(tmp_path))


async def test_write_keeps_file_mode_and_leaves_no_temporary(tmp_path: Path) -> None:
    script = tmp_path / "s.sh"
    script.write_text("a")
    script.chmod(0o755)
    ctx = context(tmp_path)
    await workspace.read_file(workspace.ReadFileArgs(path="s.sh"), ctx)
    await workspace.write_file(workspace.WriteFileArgs(path="s.sh", content="b"), ctx)
    assert script.stat().st_mode & 0o777 == 0o755
    assert [p.name for p in tmp_path.iterdir()] == ["s.sh"]


@pytest.mark.parametrize(
    ("suffix", "code", "rule"),
    [
        (".py", "eval(x)", "code-exec"),
        (".py", "subprocess.run(c, shell=True)", "shell-injection"),
        (".py", 'db.execute(f"SELECT * FROM t WHERE id={x}")', "sql-injection"),
        (".py", 'db.execute("SELECT " + x)', "sql-injection"),
        (".py", "q = f\"SELECT * FROM users WHERE nome='{x}'\"", "sql-injection"),
        (".py", "try:\n    f()\nexcept:\n    pass", "bare-except"),
        (".py", "def f(a=[]): ...", "mutable-default"),
        (".py", "def f(:", "syntax-error"),
        (".py", 'SENHA_MESTRA = "admin12345"', "hardcoded-secret"),
        (".py", 'db_password = "s3nh4-real"', "hardcoded-secret"),
        (".ts", 'const apiKey = "ab12cd34ef"', "hardcoded-secret"),
        (".tsx", "<div dangerouslySetInnerHTML={x} />", "js-inner-html"),
        (".ts", "db.query(`SELECT ${id}`)", "sql-injection"),
        (".java", 'st.executeQuery("SELECT " + id)', "sql-injection"),
    ],
)
def test_analysis_finds(suffix: str, code: str, rule: str) -> None:
    assert rule in {finding.rule for finding in analyze(suffix, code)}


@pytest.mark.parametrize(
    ("suffix", "code"),
    [
        (".py", 'db.execute("SELECT * FROM t WHERE id=%s", (x,))'),
        (".py", 'password = os.environ["DB_PASSWORD"]'),
        (".py", 'api_key = "your-api-key"'),
        (".py", "subprocess.run(['ls'], shell=False)"),
        (".ts", "db.query('SELECT $1', [id])"),
    ],
)
def test_analysis_does_not_accuse_good_code(suffix: str, code: str) -> None:
    assert analyze(suffix, code) == []


async def test_analysis_reports_file_and_line(tmp_path: Path) -> None:
    (tmp_path / "ruim.py").write_text("x = 1\neval(x)\n")
    report = await analyze_code(AnalyzeCodeArgs(), context(tmp_path))
    assert "ruim.py:2 [alta] code-exec" in report
    assert "0 arquivo(s) de teste" in report


@pytest.mark.parametrize(
    ("description", "category"),
    [
        ("Almoço no restaurante", "Alimentação"),
        ("Uber para casa", "Transporte"),
        ("xyz", "Outros"),
        ("barbearia", "Outros"),
        ("Conta de água", "Moradia"),
    ],
)
def test_categorize(description: str, category: str) -> None:
    assert finance.categorize(description) == category


def test_brazilian_currency() -> None:
    assert finance.brl(Decimal("1234567.891")) == "R$ 1.234.567,89"
    assert finance.brl(Decimal("-5")) == "-R$ 5,00"


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (date(2026, 3, 1), date(2026, 3, 15), (date(2026, 2, 1), date(2026, 2, 15))),
        (date(2026, 3, 1), date(2026, 3, 31), (date(2026, 2, 1), date(2026, 2, 28))),
        (date(2026, 3, 1), date(2026, 3, 30), (date(2026, 2, 1), date(2026, 2, 28))),
        (date(2026, 2, 1), date(2026, 2, 28), (date(2026, 1, 1), date(2026, 1, 31))),
        (date(2026, 3, 10), date(2026, 3, 16), (date(2026, 3, 3), date(2026, 3, 9))),
    ],
)
def test_comparable_previous_period(start: date, end: date, expected: tuple[date, date]) -> None:
    assert finance._previous(start, end) == expected


class MemoryStore:
    def __init__(self, *items: TransactionData) -> None:
        self.items = items

    async def list_transactions(self, start, end, category, limit):
        return [
            i
            for i in self.items
            if (not start or i.occurred_on >= start) and (not end or i.occurred_on <= end)
        ]


async def test_summary_math_is_exact(tmp_path: Path) -> None:
    def item(number: int, kind: str, amount: str, category: str, day: date) -> TransactionData:
        return TransactionData(
            id=number, kind=kind, amount=Decimal(amount), category=category, description="x", occurred_on=day
        )

    store = MemoryStore(
        item(1, "receita", "1000.00", "Salário", date(2026, 3, 5)),
        item(2, "despesa", "0.10", "Lazer", date(2026, 3, 6)),
        item(3, "despesa", "0.20", "Lazer", date(2026, 3, 7)),
        item(4, "despesa", "99.70", "Moradia", date(2026, 3, 8)),
        item(5, "despesa", "50.00", "Moradia", date(2026, 2, 8)),
    )
    ctx = ToolContext(workspace=tmp_path, today=TODAY, finance=store)  # type: ignore[arg-type]
    report = await finance.finance_summary(finance.SummaryArgs(), ctx)
    assert "Despesas: R$ 100,00" in report
    assert "Resultado do período: R$ 900,00" in report
    assert "Saldo acumulado de todos os registros: R$ 850,00" in report
    assert "Despesas sobre receitas: 10,0%" in report
    assert "- Moradia: R$ 99,70 (99,7%); antes R$ 50,00" in report
    assert "- Lazer: R$ 0,30" in report


def test_sandbox_is_locked_down(tmp_path: Path) -> None:
    box = DockerSandbox({"python": "python:3.13-slim"}, 5)
    line = " ".join(box.command("python", ["a.py"], tmp_path, "n"))
    for flag in (
        "--network none",
        "--read-only",
        "--cap-drop ALL",
        "--pull never",
        "no-new-privileges",
        ",readonly",
    ):
        assert flag in line
    # O que o modelo escolhe vem depois da imagem, então não vira opção do Docker.
    assert line.endswith("python:3.13-slim a.py")


def _has_image() -> bool:
    try:
        return (
            subprocess.run(["docker", "image", "inspect", "python:3.13-slim"], capture_output=True).returncode
            == 0
        )
    except FileNotFoundError:
        return False


@pytest.mark.skipif(not _has_image(), reason="exige Docker com a imagem python:3.13-slim")
async def test_sandbox_really_isolates(tmp_path: Path) -> None:
    (tmp_path / "ok.py").write_text("print('rodou')")
    (tmp_path / "escreve.py").write_text("open('/work/x', 'w')")
    (tmp_path / "rede.py").write_text("import socket; socket.create_connection(('1.1.1.1', 53), 2)")
    (tmp_path / "trava.py").write_text("import time; time.sleep(60)")
    box = DockerSandbox({"python": "python:3.13-slim"}, 20)
    assert "Código de saída: 0" in (ok := await box.run("python", ["ok.py"], tmp_path))
    assert "rodou" in ok
    assert "Read-only file system" in await box.run("python", ["escreve.py"], tmp_path)
    assert "Network is unreachable" in await box.run("python", ["rede.py"], tmp_path)
    with pytest.raises(ToolError, match="encerrada"):
        await DockerSandbox({"python": "python:3.13-slim"}, 2).run("python", ["trava.py"], tmp_path)
    # Limite tão curto que o contêiner ainda está sendo criado quando o tempo acaba.
    for limit in (0.05, 0.15, 0.3):
        with pytest.raises(ToolError, match="encerrada"):
            await DockerSandbox({"python": "python:3.13-slim"}, limit).run("python", ["trava.py"], tmp_path)
    with pytest.raises(ToolError, match="não criou"):
        await DockerSandbox({"python": "aihub/nao-existe:1"}, 5).run("python", ["ok.py"], tmp_path)
    for delay in (0.02, 0.2, 1):  # cancelamento pela pessoa em momentos diferentes
        job = asyncio.create_task(box.run("python", ["trava.py"], tmp_path))
        await asyncio.sleep(delay)
        job.cancel()
        with pytest.raises(asyncio.CancelledError):
            await job
    left = subprocess.run(
        ["docker", "ps", "-aq", "--filter", "name=aihub-sandbox-"], capture_output=True, text=True
    )
    assert left.stdout == ""


@pytest.mark.parametrize(
    ("written", "value"),
    [
        ("gastei 49,90", "49.9"), ("gastei R$49.90.", "49.9"), ("R$ 1.250,50", "1250.5"), ("1.250 reais", "1250"),
        ("2500 de salário", "2500"), ("ganhei 2,5 mil", "2500"), ("foram 3k", "3000"),
    ],
)  # fmt: skip
def test_amounts_are_read_as_brazilians_write(written: str, value: str) -> None:
    assert Decimal(value) in finance.amounts_in(written)


@pytest.mark.parametrize("amount", ["4990", "1250.50", "49.91"])
async def test_amount_the_person_did_not_write_is_refused(amount: str, tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path, today=TODAY, user_text="gastei 49,90 no mercado")
    args = finance.AddTransactionArgs(kind="despesa", amount=Decimal(amount), description="mercado")
    with pytest.raises(ToolError, match=r"nada foi gravado.*49\.90"):
        await finance.add_transaction(args, ctx)
    with pytest.raises(ToolError, match="nada foi gravado"):
        await finance.save_goal(finance.SaveGoalArgs(name="x", target_amount=Decimal(amount)), ctx)
