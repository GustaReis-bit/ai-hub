import re

from agents.core.base import BaseAgent
from agents.core.contracts import AgentManifest, AgentRequest, Permission, ToolOutcome

CLAIMS_FILE = re.compile(
    r"\b(criei|gravei|salvei|alterei|arquivo\s+\S+\s+(?:foi\s+)?(?:criado|salvo|gravado|alterado))\b",
    re.IGNORECASE,
)


class DeveloperAgent(BaseAgent):
    manifest = AgentManifest(
        slug="developer",
        name="Desenvolvedor",
        description="Analisa projetos, escreve código, corrige bugs e cria testes.",
        specialty="engenharia de software (Python, Java, JavaScript, TypeScript, React, Node.js, NestJS, "
        "FastAPI, SQL, PostgreSQL, MySQL, APIs REST e Docker)",
        capabilities=(
            "Analisar projetos",
            "Criar código e componentes",
            "Corrigir bugs",
            "Sugerir arquiteturas",
            "Criar testes",
            "Explicar decisões técnicas",
        ),
        keywords=(
            "código",
            "programa",
            "função",
            "bug",
            "erro",
            "api",
            "componente",
            "react",
            "python",
            "java",
            "javascript",
            "typescript",
            "node",
            "nestjs",
            "fastapi",
            "sql",
            "postgresql",
            "mysql",
            "docker",
            "implementar",
            "desenvolver",
            "script",
            "endpoint",
            "classe",
            "refatorar",
        ),
        tools=(
            "list_files",
            "read_file",
            "search_files",
            "write_file",
            "check_syntax",
            "analyze_code",
            "run_code",
        ),
        permissions=frozenset({Permission.READ_FILES, Permission.WRITE_FILES, Permission.RUN_CODE}),
        temperature=0.2,
        max_iterations=12,
    )

    def tool_reminder(self, request: AgentRequest) -> str | None:
        reminder = super().tool_reminder(request)
        if reminder is None:
            return None
        return f"{reminder} Para criar um arquivo, chame write_file com path e content."

    def review_output(self, output: str, request: AgentRequest, outcomes: list[ToolOutcome]) -> list[str]:
        wrote_code = any(o.tool == "write_file" and o.ok for o in outcomes)
        executed = any(o.tool == "run_code" and o.ok for o in outcomes)
        if wrote_code and not executed:
            return ["O código gravado não foi executado. Rode os testes antes de usá-lo."]
        if not wrote_code and CLAIMS_FILE.search(output):
            return ["A resposta fala em arquivo criado ou alterado, mas nenhum arquivo foi gravado."]
        return []


AGENT = DeveloperAgent()
