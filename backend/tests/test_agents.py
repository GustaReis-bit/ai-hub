"""Agentes individualmente, permissões, limites e descoberta."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

from agents.core.contracts import AgentRequest, ChatMessage, Permission, ResultStatus
from agents.core.errors import LLMUnavailable, ManifestError
from agents.core.llm import LLMResponse
from agents.core.registry import AgentRegistry
from agents.core.runtime import AgentSettings, Budget, fit_messages
from agents.core.tools import ToolContext, TransactionData
from agents.tools import default_toolbox
from tests.support import TODAY, FixedApproval, ScriptedLLM, make_runtime, text, use

SPECIALISTS = ["developer", "finance", "educator", "researcher", "code_reviewer"]


def ask(message: str = "pedido") -> AgentRequest:
    return AgentRequest(instruction=message)


@pytest.mark.parametrize("slug", SPECIALISTS)
async def test_specialist_answers_with_its_own_identity(slug: str, tmp_path: Path) -> None:
    llm = ScriptedLLM(text("pronto"))
    runtime = make_runtime(tmp_path, llm)
    result = await runtime.invoke(slug, ask())
    assert (result.agent, result.status, result.output) == (slug, ResultStatus.SUCCEEDED, "pronto")
    system = llm.requests[0].messages[0].content
    manifest = runtime.registry.get(slug).manifest
    assert manifest.name in system
    assert runtime.registry.get(slug).instructions() in system
    assert "2026-03-15" in system


@pytest.mark.parametrize("slug", SPECIALISTS)
async def test_specialist_offers_only_declared_tools(slug: str, tmp_path: Path) -> None:
    llm = ScriptedLLM(text("ok"))
    runtime = make_runtime(tmp_path, llm)
    await runtime.invoke(slug, ask())
    offered = {tool["function"]["name"] for tool in llm.requests[0].tools}
    # run_code fica de fora porque a sandbox está desligada.
    assert offered == set(runtime.registry.get(slug).manifest.tools) - {"run_code"}


async def test_tool_result_returns_to_the_model(tmp_path: Path) -> None:
    (tmp_path / "notas.txt").write_text("conteúdo do arquivo")
    llm = ScriptedLLM(use("read_file", path="notas.txt"), text("resumo"))
    result = await make_runtime(tmp_path, llm).invoke("researcher", ask())
    assert result.output == "resumo"
    assert llm.requests[1].messages[-1].content == "conteúdo do arquivo"
    assert [(o.tool, o.ok, o.approved) for o in result.tools] == [("read_file", True, None)]


async def test_reviewer_cannot_write_even_if_the_model_tries(tmp_path: Path) -> None:
    approvals = FixedApproval()
    llm = ScriptedLLM(use("write_file", path="a.py", content="x"), text("ok"))
    result = await make_runtime(tmp_path, llm, approvals=approvals).invoke("code_reviewer", ask())
    assert not result.tools[0].ok
    assert "não pode usar" in result.tools[0].output
    assert approvals.previews == []
    assert not (tmp_path / "a.py").exists()


async def test_write_waits_for_approval_and_shows_the_diff(tmp_path: Path) -> None:
    approvals = FixedApproval()
    approvals.while_waiting = lambda: pytest.fail("gravou antes") if (tmp_path / "a.py").exists() else None
    llm = ScriptedLLM(use("write_file", path="a.py", content="x = 1\n"), text("ok"))
    result = await make_runtime(tmp_path, llm, approvals=approvals).invoke("developer", ask())
    assert "+x = 1" in approvals.previews[0].detail
    assert (tmp_path / "a.py").read_text() == "x = 1\n"
    assert result.tools[0].approved is True
    assert "não foi executado" in result.warnings[0]


async def test_rejected_write_changes_nothing_and_is_not_asked_twice(tmp_path: Path) -> None:
    approvals = FixedApproval(answer=False)
    write = use("write_file", path="a.py", content="x")
    result = await make_runtime(tmp_path, ScriptedLLM(write, write, text("ok")), approvals=approvals).invoke(
        "developer", ask()
    )
    assert not (tmp_path / "a.py").exists()
    assert len(approvals.previews) == 1
    assert [o.ok for o in result.tools] == [False, False]


async def test_approval_is_void_if_the_file_changes_meanwhile(tmp_path: Path) -> None:
    target = tmp_path / "a.py"
    target.write_text("original")
    approvals = FixedApproval()
    approvals.while_waiting = lambda: target.write_text("editado pela pessoa")  # type: ignore[assignment]
    llm = ScriptedLLM(
        use("read_file", path="a.py"), use("write_file", path="a.py", content="novo"), text("ok")
    )
    result = await make_runtime(tmp_path, llm, approvals=approvals).invoke("developer", ask())
    assert target.read_text() == "editado pela pessoa"
    assert not result.tools[1].ok


async def test_existing_file_must_be_read_before_writing(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("original")
    llm = ScriptedLLM(use("write_file", path="a.py", content="novo"), text("ok"))
    result = await make_runtime(tmp_path, llm).invoke("developer", ask())
    assert "Leia com read_file" in result.tools[0].output
    assert (tmp_path / "a.py").read_text() == "original"


async def test_read_after_write_is_not_served_from_memory(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("velho")
    read = use("read_file", path="a.py")
    llm = ScriptedLLM(read, use("write_file", path="a.py", content="novo"), read, text("ok"))
    result = await make_runtime(tmp_path, llm).invoke("developer", ask())
    assert [o.output for o in result.tools][::2] == ["velho", "novo"]


async def test_invalid_arguments_go_back_to_the_model(tmp_path: Path) -> None:
    llm = ScriptedLLM(use("read_file"), text("ok"))
    result = await make_runtime(tmp_path, llm).invoke("researcher", ask())
    assert "Argumentos inválidos" in result.tools[0].output
    assert result.status is ResultStatus.SUCCEEDED


async def test_researcher_flags_references_absent_from_the_material(tmp_path: Path) -> None:
    (tmp_path / "a.md").write_text("Veja https://real.example/estudo.")
    answer = "Fontes: https://real.example/estudo e https://inventada.example/x (doi 10.1234/falso)"
    llm = ScriptedLLM(use("read_file", path="a.md"), text(answer))
    result = await make_runtime(tmp_path, llm).invoke("researcher", ask())
    assert len(result.warnings) == 1
    assert "inventada.example" in result.warnings[0]
    assert "10.1234/falso" in result.warnings[0]
    assert "real.example" not in result.warnings[0]


async def test_finance_flags_a_claim_without_any_record(tmp_path: Path) -> None:
    result = await make_runtime(tmp_path, ScriptedLLM(text("Despesa registrada!"))).invoke("finance", ask())
    assert "nada foi gravado" in result.warnings[0]


async def test_model_without_tools_produces_a_warning(tmp_path: Path) -> None:
    llm = ScriptedLLM(LLMResponse(content="oi", tools_supported=False))
    result = await make_runtime(tmp_path, llm).invoke("developer", ask())
    assert "não aceita ferramentas" in result.warnings[0]


async def test_iteration_limit_gives_a_partial_result(tmp_path: Path) -> None:
    loop = [use("list_files", path=f"p{i}") for i in range(8)]
    llm = ScriptedLLM(*loop, text("o que deu para fazer"))
    result = await make_runtime(tmp_path, llm).invoke("educator", ask())
    assert result.status is ResultStatus.PARTIAL
    assert result.output == "o que deu para fazer"
    assert llm.requests[-1].tools == []


async def test_empty_answer_is_not_reported_as_success(tmp_path: Path) -> None:
    result = await make_runtime(tmp_path, ScriptedLLM(text("  "))).invoke("educator", ask())
    assert result.status is ResultStatus.PARTIAL


@pytest.mark.parametrize(
    ("options", "code"),
    [
        ({"agent_settings": {"developer": AgentSettings(enabled=False)}}, "agent_disabled"),
        ({"default_model": None}, "model_not_selected"),
        ({"llm": ScriptedLLM(LLMUnavailable("fora do ar"))}, "llm_unavailable"),
        ({"llm": ScriptedLLM(RuntimeError("segredo interno"))}, "internal_error"),
        ({"budget": Budget(max_llm_calls=0)}, "budget_exceeded"),
        ({"budget": Budget(active_seconds=0)}, "budget_exceeded"),
    ],
)
async def test_failures_become_structured_results(options: dict, code: str, tmp_path: Path) -> None:
    result = await make_runtime(tmp_path, options.pop("llm", ScriptedLLM()), **options).invoke(
        "developer", ask()
    )
    assert result.status is ResultStatus.FAILED
    assert result.error is not None
    assert result.error.code == code
    assert "segredo" not in result.error.message


async def test_unknown_agent_is_a_structured_failure(tmp_path: Path) -> None:
    result = await make_runtime(tmp_path, ScriptedLLM()).invoke("nao_existe", ask())
    assert result.error is not None
    assert result.error.code == "agent_not_found"


def test_time_waiting_for_a_person_is_not_charged() -> None:
    now = [0.0]
    budget = Budget(active_seconds=10, clock=lambda: now[0])
    now[0] = 100
    budget.exclude(95)
    assert budget.remaining() == 5


async def test_model_precedence(tmp_path: Path) -> None:
    settings = {"developer": AgentSettings(model="do-agente")}
    runtime = make_runtime(tmp_path, ScriptedLLM(), agent_settings=settings)
    manifest = runtime.registry.get("developer").manifest
    assert runtime.model_for(manifest) == "do-agente"
    assert runtime.model_for(runtime.registry.get("finance").manifest) == "fake:1b"
    runtime.model_override = "da-tarefa"
    assert runtime.model_for(manifest) == "da-tarefa"


def test_long_conversation_fits_without_losing_the_system_prompt() -> None:
    messages = [
        ChatMessage(role="system", content="S" * 500),
        *[ChatMessage(role="user", content="h" * 1000) for _ in range(5)],
        ChatMessage(role="user", content="pergunta"),
        ChatMessage(role="tool", content="t" * 9000),
    ]
    fitted = fit_messages(messages, 4000, history_length=5)
    assert sum(len(m.content) for m in fitted) <= 4000
    assert fitted[0].content == "S" * 500
    assert any(m.content == "pergunta" for m in fitted)
    assert len(messages[-1].content) == 9000


NEW_AGENT = """
from agents.core.base import BaseAgent
from agents.core.contracts import AgentManifest, Permission

class Extra(BaseAgent):
    manifest = AgentManifest(slug="{slug}", name="Extra", description="d", specialty="s",
                             tools={tools}, permissions=frozenset())

AGENT = Extra()
"""


def add_package(root: Path, monkeypatch: pytest.MonkeyPatch, package: str, source: str) -> object:
    folder = root / package / "extra"
    folder.mkdir(parents=True)
    (root / package / "__init__.py").touch()
    (folder / "__init__.py").touch()
    (folder / "agent.py").write_text(source)
    (folder / "prompt.md").write_text("Instruções do agente extra.")
    monkeypatch.syspath_prepend(str(root))
    __import__(package)
    return sys.modules[package]


async def test_new_agent_works_without_touching_the_system(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = add_package(tmp_path, monkeypatch, "plugins_ok", NEW_AGENT.format(slug="extra", tools="()"))
    registry = AgentRegistry(default_toolbox()).discover().discover(package)  # type: ignore[arg-type]
    llm = ScriptedLLM(text("oi"))
    result = await make_runtime(tmp_path, llm, registry=registry).invoke("extra", ask())
    assert result.output == "oi"
    assert "Instruções do agente extra." in llm.requests[0].messages[0].content


@pytest.mark.parametrize(
    ("name", "tools", "problem"),
    [("plugins_perm", "('write_file',)", "exige a permissão"), ("plugins_tool", "('nada',)", "não existe")],
)
def test_manifest_with_wrong_tools_is_refused(
    name: str, tools: str, problem: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = add_package(tmp_path, monkeypatch, name, NEW_AGENT.format(slug="extra", tools=tools))
    with pytest.raises(ManifestError, match=problem):
        AgentRegistry(default_toolbox()).discover(package)  # type: ignore[arg-type]


def test_only_the_orchestrator_can_delegate() -> None:
    manifests = AgentRegistry(default_toolbox()).discover().manifests()
    assert [m.slug for m in manifests if Permission.DELEGATE in m.permissions] == ["orchestrator"]


async def test_approval_is_void_if_the_record_changes_meanwhile(tmp_path: Path) -> None:
    deleted: list[int] = []

    class ChangingStore:
        amount = 1

        async def get_transaction(self, transaction_id: int) -> TransactionData:
            self.amount += 1  # outra aba alterou o registro entre a análise e a decisão
            return TransactionData(
                id=1,
                kind="despesa",
                amount=Decimal(self.amount),
                category="c",
                description="d",
                occurred_on=TODAY,
            )

        async def delete_transaction(self, transaction_id: int) -> bool:
            deleted.append(transaction_id)
            return True

    context = ToolContext(workspace=tmp_path, today=TODAY, finance=ChangingStore())  # type: ignore[arg-type]
    llm = ScriptedLLM(use("delete_transaction", transaction_id=1), text("ok"))
    result = await make_runtime(tmp_path, llm, context=context).invoke("finance", ask())
    assert "não vale mais" in result.tools[0].output
    assert deleted == []


async def test_answer_without_tools_is_challenged_once(tmp_path: Path) -> None:
    (tmp_path / "login.py").write_text("eval(x)")
    llm = ScriptedLLM(text("nenhum problema"), use("analyze_code", path="login.py"), text("há um eval"))
    result = await make_runtime(tmp_path, llm).invoke("code_reviewer", ask("Revise login.py"))
    assert (result.output, result.warnings) == ("há um eval", [])
    assert "login.py" in llm.requests[1].messages[-1].content


@pytest.mark.parametrize(
    ("slug", "message"), [("code_reviewer", "Revise login.py"), ("finance", "qual meu saldo?")]
)
async def test_persistent_answer_without_tools_is_not_trusted(
    slug: str, message: str, tmp_path: Path
) -> None:
    llm = ScriptedLLM(text("tudo certo"), text("tudo certo"))
    result = await make_runtime(tmp_path, llm).invoke(slug, ask(message))
    assert result.status is ResultStatus.PARTIAL
    assert "sem usar nenhuma ferramenta" in result.warnings[0]


async def test_developer_flags_a_file_that_was_never_written(tmp_path: Path) -> None:
    llm = ScriptedLLM(use("list_files"), text("Criei o arquivo soma.py."))
    result = await make_runtime(tmp_path, llm).invoke("developer", ask("crie soma.py"))
    assert any("nenhum arquivo foi gravado" in w for w in result.warnings)


async def test_finance_flags_invented_amounts(tmp_path: Path) -> None:
    llm = ScriptedLLM(use("x"), text("Gasto de R$ 49,90. O saldo atual é R$ 0,00."))
    result = await make_runtime(tmp_path, llm).invoke("finance", ask("gastei 49,90"))
    assert result.warnings == ["Valores que não vieram dos seus registros, não confie neles: R$ 0,00."]
