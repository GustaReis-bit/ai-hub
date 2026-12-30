from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from agents.core.contracts import AgentRequest, ExecutionPlan, ResultStatus
from agents.core.errors import LLMError, LLMUnavailable
from agents.core.llm import LLMResponse
from agents.core.runtime import AgentSettings
from tests.support import RecordingObserver, ScriptedLLM, make_runtime, text


def plan(*steps: tuple[str, str, list[int]], reply: str = "") -> LLMResponse:
    items = [{"id": i, "agent": a, "instruction": t, "depends_on": d} for i, (a, t, d) in enumerate(steps, 1)]
    return text(json.dumps({"steps": items, "direct_reply": reply}))


async def run(tmp_path: Path, llm: ScriptedLLM, message: str = "pedido", **options):
    observer = RecordingObserver()
    runtime = make_runtime(tmp_path, llm, observer=observer, **options)
    return await runtime.invoke("orchestrator", AgentRequest(instruction=message)), observer


async def test_greeting_needs_no_specialist(tmp_path: Path) -> None:
    result, observer = await run(tmp_path, ScriptedLLM(plan(reply="Olá!")))
    assert result.output == "Olá!"
    assert len(observer.parents) == 1


async def test_single_specialist_gets_the_original_words(tmp_path: Path) -> None:
    llm = ScriptedLLM(plan(("educator", "reescrito com erro", [])), text("feito"))
    result, observer = await run(tmp_path, llm, "quero uma aula de frações")
    assert result.output == "feito"
    assert llm.requests[1].messages[-1].content == "quero uma aula de frações"
    assert len(llm.requests) == 2  # não gasta outra chamada para consolidar
    assert observer.parents["educator-1"] == "orchestrator-0"


async def test_dependent_step_receives_the_previous_result(tmp_path: Path) -> None:
    llm = ScriptedLLM(
        plan(("developer", "criar", []), ("code_reviewer", "revisar", [1])),
        text("CÓDIGO"),
        text("REVISÃO"),
        text("consolidado"),
    )
    result, _ = await run(tmp_path, llm)
    assert (result.output, result.status) == ("consolidado", ResultStatus.SUCCEEDED)
    assert "CÓDIGO" in llm.requests[2].messages[-1].content
    final = llm.requests[3].messages[-1].content
    assert "CÓDIGO" in final
    assert "REVISÃO" in final


async def test_failure_skips_dependents_and_keeps_the_rest(tmp_path: Path) -> None:
    llm = ScriptedLLM(
        plan(("developer", "a", []), ("code_reviewer", "b", [1]), ("educator", "c", [])),
        LLMError("resposta quebrada"),
        text("AULA"),
    )
    result, observer = await run(tmp_path, llm)
    assert result.status is ResultStatus.PARTIAL
    assert result.output == "AULA"
    assert any("Desenvolvedor: resposta quebrada" in w for w in result.warnings)
    assert any("Revisor de Código: etapa não executada" in w for w in result.warnings)
    assert "step_skipped" in [kind for _, kind, _ in observer.events]


async def test_unavailable_model_stops_everything(tmp_path: Path) -> None:
    llm = ScriptedLLM(plan(("developer", "a", []), ("educator", "c", [])), LLMUnavailable("fora do ar"))
    result, _ = await run(tmp_path, llm)
    assert result.status is ResultStatus.FAILED
    assert result.error is not None
    assert result.error.code == "llm_unavailable"
    assert len(llm.requests) == 2


async def test_results_survive_a_failed_consolidation(tmp_path: Path) -> None:
    llm = ScriptedLLM(
        plan(("developer", "a", []), ("educator", "c", [])), text("UM"), text("DOIS"), LLMError("caiu")
    )
    result, _ = await run(tmp_path, llm)
    assert "## Desenvolvedor\n\nUM" in result.output
    assert "## Educacional\n\nDOIS" in result.output
    assert any("sem consolidação" in w for w in result.warnings)


@pytest.mark.parametrize("bad", ["isto não é json", '{"steps": [], "direct_reply": ""}'])
async def test_invalid_plan_falls_back_to_keywords(bad: str, tmp_path: Path) -> None:
    llm = ScriptedLLM(text(bad), text("feito"))
    result, observer = await run(tmp_path, llm, "Crie uma prova com dez questões para a turma")
    assert result.output == "feito"
    assert "educator-1" in observer.parents


async def test_invalid_plan_without_keywords_gets_a_general_answer(tmp_path: Path) -> None:
    result, observer = await run(tmp_path, ScriptedLLM(text("{"), text("resposta geral")), "hmm")
    assert result.output == "resposta geral"
    assert len(observer.parents) == 1


async def test_disabled_agent_is_neither_offered_nor_accepted(tmp_path: Path) -> None:
    llm = ScriptedLLM(plan(("finance", "x", [])), text("geral"))
    off = {"finance": AgentSettings(enabled=False)}
    _, observer = await run(tmp_path, llm, "gastei 10 reais", agent_settings=off)
    schema = llm.requests[0].json_schema
    assert schema is not None
    assert "finance" not in schema["properties"]["steps"]["items"]["properties"]["agent"]["enum"]
    assert not any(key.startswith("finance") for key in observer.parents)


@pytest.mark.parametrize(
    "steps",
    [
        [{"id": 1, "agent": "a", "instruction": "x", "depends_on": [1]}],
        [{"id": 1, "agent": "a", "instruction": "x", "depends_on": [2]}],
        [{"id": 1, "agent": "a", "instruction": "x"}, {"id": 1, "agent": "b", "instruction": "y"}],
        [{"id": i, "agent": "a", "instruction": "x"} for i in range(1, 8)],
    ],
    ids=["dela mesma", "futura", "repetida", "etapas demais"],
)
def test_plan_contract_refuses_bad_graphs(steps: list) -> None:
    with pytest.raises(ValidationError):
        ExecutionPlan.model_validate({"steps": steps})


@pytest.mark.parametrize("wrong", [plan(("educator", "plano de aula", [])), plan(reply="Registrado!")])
async def test_clear_request_overrides_a_wrong_route(wrong: LLMResponse, tmp_path: Path) -> None:
    _, observer = await run(
        tmp_path, ScriptedLLM(wrong, text("a"), text("b")), "gastei 49,90 no mercado hoje"
    )
    assert list(observer.parents) == ["orchestrator-0", "finance-1"]


async def test_small_talk_skips_planning(tmp_path: Path) -> None:
    llm = ScriptedLLM(text("Olá!"))
    result, observer = await run(tmp_path, llm, "oi, tudo bem?")
    assert (result.output, len(observer.parents)) == ("Olá!", 1)
    assert llm.requests[0].json_schema is None
