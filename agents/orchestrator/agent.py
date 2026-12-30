from __future__ import annotations

import re
import unicodedata
from typing import Any

from pydantic import ValidationError

from agents.core.base import COMMON_RULES, BaseAgent
from agents.core.contracts import (
    AgentManifest,
    AgentRequest,
    AgentResult,
    ChatMessage,
    ExecutionPlan,
    Permission,
    PlanStep,
    ResultStatus,
    StepContext,
)
from agents.core.errors import LLMError
from agents.core.runtime import AgentSession

# Com estes erros nenhuma outra etapa teria sucesso; insistir só faria a pessoa esperar.
FATAL_ERRORS = frozenset(
    {"llm_unavailable", "model_not_selected", "model_not_found", "budget_exceeded", "llm_timeout"}
)


SMALL_TALK = re.compile(
    r"^\W*(oi|ol[áa]|e a[íi]|bom dia|boa tarde|boa noite|obrigad[oa]|valeu|tudo bem|tchau)"
    r"([\s,!.?]+(oi|ol[áa]|tudo bem|tudo bom|como vai|bom dia|boa tarde|boa noite|obrigad[oa]|por tudo))*\W*$",
    re.IGNORECASE,
)


class OrchestratorAgent(BaseAgent):
    manifest = AgentManifest(
        slug="orchestrator",
        name="Orquestrador",
        description="Interpreta o pedido, escolhe os especialistas, acompanha cada etapa e reúne os resultados.",
        specialty="coordenação de agentes",
        capabilities=(
            "Interpretar e classificar solicitações",
            "Escolher agentes e delegar tarefas",
            "Acompanhar etapas dependentes",
            "Tratar falhas parciais",
            "Consolidar resultados",
        ),
        permissions=frozenset({Permission.DELEGATE}),
        temperature=0.1,
    )

    async def run(self, request: AgentRequest, session: AgentSession) -> AgentResult:
        colleagues = session.colleagues()
        plan, source = await self._plan(request, session, colleagues)
        await session.event(
            "plan",
            f"Plano com {len(plan.steps)} etapa(s)" if plan.steps else "Resposta direta, sem especialistas",
            {"source": source, "steps": [step.model_dump() for step in plan.steps]},
        )
        if not plan.steps:
            return AgentResult(
                agent=self.manifest.slug, status=ResultStatus.SUCCEEDED, output=plan.direct_reply
            )
        results = await self._execute(plan, request, session)
        return await self._consolidate(plan, results, request, session)

    # --- Planejamento ---

    async def _plan(
        self, request: AgentRequest, session: AgentSession, colleagues: list[AgentManifest]
    ) -> tuple[ExecutionPlan, str]:
        if SMALL_TALK.match(request.instruction):
            return ExecutionPlan(direct_reply=await self._answer(request, session)), "small_talk"
        roster = "\n".join(
            f"- {m.slug}: {m.description} Faz: {'; '.join(m.capabilities)}." for m in colleagues
        )
        system = f"{self.instructions()}\n\nAgentes disponíveis:\n{roster or '(nenhum)'}"
        response = await session.chat(
            [
                ChatMessage(role="system", content=system),
                *request.history,
                ChatMessage(role="user", content=request.instruction),
            ],
            history_length=len(request.history),
            json_schema=plan_schema([m.slug for m in colleagues]),
            stream=False,
        )
        try:
            plan = ExecutionPlan.model_validate_json(response.content)
            unknown = {step.agent for step in plan.steps} - {m.slug for m in colleagues}
            if unknown:
                raise ValueError(f"agentes desconhecidos: {sorted(unknown)}")
            expected = route_by_keywords(request.instruction, colleagues)
            scores = keyword_scores(request.instruction, colleagues)
            if expected and len(plan.steps) <= 1 and not any(scores[s.agent] for s in plan.steps):
                # O modelo ignorou um sinal claro do pedido. Comum em modelos pequenos.
                step = PlanStep(id=1, agent=expected, instruction=request.instruction)
                return ExecutionPlan(steps=[step]), "corrected"
            return plan, "model"
        except (ValidationError, ValueError) as exc:
            await session.event(
                "plan_rejected",
                "O plano do modelo era inválido; usando palavras-chave",
                {"reason": str(exc)[:500]},
            )
        chosen = route_by_keywords(request.instruction, colleagues)
        if chosen is not None:
            return ExecutionPlan(
                steps=[PlanStep(id=1, agent=chosen, instruction=request.instruction)]
            ), "keywords"
        return ExecutionPlan(direct_reply=await self._answer(request, session)), "direct"

    async def _answer(self, request: AgentRequest, session: AgentSession) -> str:
        system = f"Você é o assistente geral do AI Hub.\n\n{COMMON_RULES}"
        response = await session.chat(
            [
                ChatMessage(role="system", content=system),
                *request.history,
                ChatMessage(role="user", content=request.instruction),
            ],
            history_length=len(request.history),
        )
        return response.content.strip() or "Não consegui interpretar o pedido. Pode reformular?"

    # --- Execução ---

    async def _execute(
        self, plan: ExecutionPlan, request: AgentRequest, session: AgentSession
    ) -> dict[int, AgentResult]:
        results: dict[int, AgentResult] = {}
        instructions = {step.id: step.instruction for step in plan.steps}
        fatal = False
        for step in plan.steps:
            failed = [i for i in step.depends_on if i not in results or not results[i].output]
            if fatal or failed:
                await session.event(
                    "step_skipped",
                    f"Etapa {step.id} não executada",
                    {"step": step.id, "agent": step.agent, "failed_dependencies": failed},
                )
                continue
            if len(plan.steps) == 1:
                # Com um só especialista, o texto original evita perdas na reescrita do pedido.
                delegated = AgentRequest(instruction=request.instruction, history=request.history)
            else:
                delegated = AgentRequest(
                    instruction=(
                        f"Pedido original do usuário (só para contexto):\n{request.instruction}\n\n"
                        f"Sua parte, a única que você deve fazer:\n{step.instruction}"
                    ),
                    context=[
                        StepContext(
                            agent=results[i].agent, instruction=instructions[i], output=results[i].output
                        )
                        for i in step.depends_on
                    ],
                )
            # Sem nova tentativa automática: a etapa pode ter gravado dados antes de falhar.
            result = await session.delegate(step.agent, delegated)
            results[step.id] = result
            fatal = result.error is not None and result.error.code in FATAL_ERRORS
        return results

    # --- Consolidação ---

    async def _consolidate(
        self,
        plan: ExecutionPlan,
        results: dict[int, AgentResult],
        request: AgentRequest,
        session: AgentSession,
    ) -> AgentResult:
        names = {m.slug: m.name for m in session.colleagues()}
        useful = [
            (step, results[step.id]) for step in plan.steps if step.id in results and results[step.id].output
        ]
        tools = [outcome for result in results.values() for outcome in result.tools]
        warnings: list[str] = []
        for step in plan.steps:
            name = names.get(step.agent, step.agent)
            result = results.get(step.id)
            if result is None:
                warnings.append(f"{name}: etapa não executada por causa de uma falha anterior.")
            else:
                if result.error:
                    warnings.append(f"{name}: {result.error.message}")
                warnings += [f"{name}: {text}" for text in result.warnings]

        if not useful:
            error = next(result.error for result in results.values() if result.error)
            return AgentResult(
                agent=self.manifest.slug,
                status=ResultStatus.FAILED,
                error=error,
                tools=tools,
                warnings=warnings,
            )
        complete = len(useful) == len(plan.steps) and all(
            result.status is ResultStatus.SUCCEEDED for _, result in useful
        )
        if len(useful) == 1:
            output = useful[0][1].output
        else:
            sections = "\n\n".join(
                f"## {names.get(step.agent, step.agent)}\n\n{result.output}" for step, result in useful
            )
            output = await self._merge(request, sections, warnings, session)
        return AgentResult(
            agent=self.manifest.slug,
            status=ResultStatus.SUCCEEDED if complete else ResultStatus.PARTIAL,
            output=output,
            tools=tools,
            warnings=warnings,
        )

    async def _merge(
        self, request: AgentRequest, sections: str, warnings: list[str], session: AgentSession
    ) -> str:
        system = (
            "Reúna os resultados dos especialistas em uma única resposta ao pedido do usuário. "
            "Preserve números, código e conclusões exatamente como recebidos. Não acrescente fatos. "
            "Se os resultados se contradisserem, diga isso. Elimine repetições.\n\n" + COMMON_RULES
        )
        try:
            response = await session.chat(
                [
                    ChatMessage(role="system", content=system),
                    ChatMessage(
                        role="user", content=f"Pedido: {request.instruction}\n\nResultados:\n\n{sections}"
                    ),
                ]
            )
            if response.content.strip():
                return response.content.strip()
        except LLMError as exc:
            warnings.append(f"Orquestrador: resultados exibidos sem consolidação ({exc}).")
        return sections


def plan_schema(slugs: list[str]) -> dict[str, Any]:
    """Esquema que o Ollama usa para restringir a saída a planos bem formados."""
    agent: dict[str, Any] = {"type": "string"}
    if slugs:
        agent["enum"] = slugs
    return {
        "type": "object",
        "properties": {
            "steps": {
                "type": "array",
                "maxItems": 6 if slugs else 0,
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "agent": agent,
                        "instruction": {"type": "string"},
                        "depends_on": {"type": "array", "items": {"type": "integer"}},
                    },
                    "required": ["id", "agent", "instruction", "depends_on"],
                },
            },
            "direct_reply": {"type": "string"},
        },
        "required": ["steps", "direct_reply"],
    }


def keyword_scores(text: str, manifests: list[AgentManifest]) -> dict[str, int]:
    """Quantas palavras-chave de cada agente aparecem no pedido."""

    def plain(value: str) -> str:
        decomposed = unicodedata.normalize("NFD", value.casefold())
        letters = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
        return " " + " ".join("".join(c if c.isalnum() else " " for c in letters).split()) + " "

    haystack = plain(text)
    return {m.slug: sum(plain(k) in haystack for k in m.keywords) for m in manifests}


def route_by_keywords(text: str, manifests: list[AgentManifest]) -> str | None:
    """Escolha determinística que corrige ou substitui o plano do modelo."""
    scores = keyword_scores(text, manifests)
    best = max(scores, key=lambda slug: scores[slug], default=None)
    return best if best is not None and scores[best] > 0 else None


AGENT = OrchestratorAgent()
