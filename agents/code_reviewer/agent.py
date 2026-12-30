from agents.core.base import BaseAgent
from agents.core.contracts import AgentManifest, Permission


class CodeReviewerAgent(BaseAgent):
    """Só leitura: não declara permissão de escrita, então nunca altera o código."""

    manifest = AgentManifest(
        slug="code_reviewer",
        name="Revisor de Código",
        description="Revisa código em busca de falhas, vulnerabilidades e problemas de desempenho e arquitetura.",
        specialty="qualidade e segurança de software",
        capabilities=(
            "Revisar código",
            "Identificar vulnerabilidades",
            "Avaliar arquitetura e desempenho",
            "Verificar testes",
            "Sugerir melhorias",
            "Produzir relatórios técnicos",
        ),
        keywords=(
            "revisar",
            "revise",
            "revisão",
            "review",
            "vulnerabilidade",
            "vulnerabilidades",
            "segurança",
            "qualidade",
            "boas práticas",
            "desempenho",
            "auditoria",
            "code review",
        ),
        tools=("list_files", "read_file", "search_files", "analyze_code", "check_syntax"),
        permissions=frozenset({Permission.READ_FILES}),
        temperature=0.1,
        max_iterations=12,
    )


AGENT = CodeReviewerAgent()
