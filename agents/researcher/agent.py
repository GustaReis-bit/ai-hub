import re

from agents.core.base import BaseAgent
from agents.core.contracts import AgentManifest, AgentRequest, Permission, ToolOutcome

REFERENCE = re.compile(r"https?://[^\s)>\]\"']+|\b10\.\d{4,9}/[^\s)>\]\"']+", re.IGNORECASE)


def references(text: str) -> set[str]:
    return {match.rstrip(".,;:*_`").casefold() for match in REFERENCE.findall(text)}


class ResearcherAgent(BaseAgent):
    manifest = AgentManifest(
        slug="researcher",
        name="Pesquisador",
        description="Lê documentos, compara conteúdos, aponta contradições e escreve relatórios com evidências.",
        specialty="pesquisa e análise de documentos",
        capabilities=(
            "Analisar documentos e PDFs",
            "Organizar informações",
            "Comparar conteúdos",
            "Identificar contradições",
            "Resumir documentos",
            "Elaborar relatórios",
        ),
        keywords=(
            "documento",
            "documentos",
            "pesquisa",
            "pesquisar",
            "resumo",
            "resumir",
            "resuma",
            "relatório",
            "comparar",
            "compare",
            "contradição",
            "contradições",
            "pdf",
            "artigo",
            "analise o texto",
        ),
        tools=("list_files", "read_file", "search_files", "write_file"),
        permissions=frozenset({Permission.READ_FILES, Permission.WRITE_FILES}),
        temperature=0.2,
        max_iterations=12,
    )

    def review_output(self, output: str, request: AgentRequest, outcomes: list[ToolOutcome]) -> list[str]:
        """Aponta links e DOIs que não vieram do material consultado."""
        material = [request.instruction, *(c.output for c in request.context)]
        material += [m.content for m in request.history]
        material += [o.output for o in outcomes if o.ok]
        known = references("\n".join(material))
        invented = sorted(references(output) - known)
        if not invented:
            return []
        return [
            f"Referências que não estão no material consultado, confira antes de usar: {', '.join(invented)}"
        ]


AGENT = ResearcherAgent()
