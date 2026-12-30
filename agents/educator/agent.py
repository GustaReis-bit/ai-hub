from agents.core.base import BaseAgent
from agents.core.contracts import AgentManifest, Permission


class EducatorAgent(BaseAgent):
    manifest = AgentManifest(
        slug="educator",
        name="Educacional",
        description="Cria planos de aula, provas, exercícios e explicações adaptadas ao nível do aluno.",
        specialty="educação e didática",
        capabilities=(
            "Criar planos de aula",
            "Elaborar provas e questões",
            "Produzir material didático",
            "Explicar conteúdos",
            "Adaptar ao nível do aluno",
            "Criar exercícios de programação",
        ),
        keywords=(
            "aula",
            "aulas",
            "prova",
            "questão",
            "questões",
            "exercício",
            "exercícios",
            "aluno",
            "alunos",
            "explique",
            "ensinar",
            "ensino",
            "didático",
            "atividade",
            "professor",
            "turma",
            "aprender",
        ),
        tools=("list_files", "read_file", "write_file"),
        permissions=frozenset({Permission.READ_FILES, Permission.WRITE_FILES}),
        temperature=0.5,
    )


AGENT = EducatorAgent()
