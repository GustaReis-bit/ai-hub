"""Endpoints e fluxos completos, com PostgreSQL real e Ollama falso."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from tests.conftest import ADMIN, ORIGIN, Hub, HubFactory, configure
from tests.fake_ollama import call, plan, say

PUBLIC = {"/api/health", "/api/auth/status", "/api/auth/setup", "/api/auth/login", "/api/auth/logout"}


async def new_user(hub: Hub, email: str = "bia@example.com") -> httpx.AsyncClient:
    data = {"name": "Bia", "email": email, "password": "outra-senha-boa"}
    assert (await hub.client.post("/api/users", json=data)).status_code == 201
    client = hub.another_client()
    logged = await client.post("/api/auth/login", json={"email": email, "password": data["password"]})
    assert logged.status_code == 200
    return client


# --- Acesso ---


async def test_every_private_endpoint_requires_login(hub: Hub) -> None:
    anonymous = hub.another_client()
    checked = 0
    for path, operations in hub.app.openapi()["paths"].items():
        if path in PUBLIC:
            continue
        for method in operations:
            url = path.replace("{slug}", "finance").replace("{user_id}", "1")
            for name in ("task_id", "conversation_id", "approval_id"):
                url = url.replace("{" + name + "}", "00000000-0000-0000-0000-000000000000")
            response = await anonymous.request(method, url, json={})
            assert response.status_code == 401, f"{method} {path} devolveu {response.status_code}"
            checked += 1
    assert checked >= 20


async def test_setup_happens_once(fresh_hub: Hub) -> None:
    assert (await fresh_hub.client.get("/api/auth/status")).json() == {"setup_required": True}
    attempts = await asyncio.gather(
        *(
            fresh_hub.another_client().post("/api/auth/setup", json=ADMIN | {"email": f"a{i}@example.com"})
            for i in range(4)
        )
    )
    assert sorted(r.status_code for r in attempts) == [201, 409, 409, 409]
    assert (await fresh_hub.client.get("/api/auth/status")).json() == {"setup_required": False}


async def test_session_cookie_is_protected(fresh_hub: Hub) -> None:
    response = await fresh_hub.client.post("/api/auth/setup", json=ADMIN)
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "password" not in response.text


async def test_login_is_limited(hub: Hub) -> None:
    client = hub.another_client()
    wrong = {"email": ADMIN["email"], "password": "errada"}
    codes = [(await client.post("/api/auth/login", json=wrong)).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]


async def test_password_change_closes_other_sessions(hub: Hub) -> None:
    other = hub.another_client()
    await other.post("/api/auth/login", json={k: ADMIN[k] for k in ("email", "password")})
    assert (await other.get("/api/me")).status_code == 200
    change = {"current_password": ADMIN["password"], "new_password": "nova-senha-segura"}
    assert (await hub.client.post("/api/auth/password", json=change)).status_code == 200
    assert (await hub.client.get("/api/me")).status_code == 200
    assert (await other.get("/api/me")).status_code == 401


async def test_deactivated_user_loses_access(hub: Hub) -> None:
    bia = await new_user(hub)
    assert (await hub.client.patch("/api/users/2", json={"is_active": False})).status_code == 200
    assert (await bia.get("/api/me")).status_code == 401


async def test_common_user_cannot_administer(hub: Hub) -> None:
    bia = await new_user(hub)
    attempts = [
        bia.get("/api/users"),
        bia.patch("/api/agents/finance", json={"enabled": False}),
        bia.patch("/api/settings", json={"num_ctx": 4096}),
        bia.get("/api/settings/database"),
    ]
    assert [r.status_code for r in await asyncio.gather(*attempts)] == [403] * 4


async def test_users_do_not_see_each_other(hub: Hub) -> None:
    task = await hub.run("olá")
    bia = await new_user(hub)
    for url in (
        f"/api/tasks/{task['id']}",
        f"/api/tasks/{task['id']}/logs",
        f"/api/conversations/{task['conversation_id']}",
    ):
        assert (await bia.get(url)).status_code == 404
    assert (await bia.get("/api/tasks")).json()["total"] == 0
    stolen = {"message": "oi", "conversation_id": task["conversation_id"]}
    assert (await bia.post("/api/chat", json=stolen)).status_code == 404


async def test_foreign_origin_is_refused(hub: Hub) -> None:
    response = await hub.client.post(
        "/api/chat", json={"message": "oi"}, headers={"Origin": "http://localhost:9999"}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "origin_denied"


async def test_large_body_is_refused(hub: Hub) -> None:
    response = await hub.client.post("/api/files", content=b"x" * (11 * 1024 * 1024))
    assert response.status_code == 413


async def test_validation_error_does_not_echo_the_password(fresh_hub: Hub) -> None:
    response = await fresh_hub.client.post("/api/auth/setup", json=ADMIN | {"password": "curta"})
    assert response.status_code == 422
    assert "curta" not in response.text


# --- Agentes e configurações ---


async def test_agents_are_listed_with_the_orchestrator_first(hub: Hub) -> None:
    agents = (await hub.client.get("/api/agents")).json()
    assert len(agents) == 6
    assert agents[0]["slug"] == "orchestrator"
    assert {a["effective_model"] for a in agents} == {"fake:1b"}


async def test_disabled_agent_survives_restart_and_refuses_work(hub: Hub, make_hub: HubFactory) -> None:
    assert (await hub.client.patch("/api/agents/finance", json={"enabled": False})).status_code == 200
    again = await make_hub()
    again.client.cookies = hub.client.cookies
    finance = next(a for a in (await again.client.get("/api/agents")).json() if a["slug"] == "finance")
    assert finance["enabled"] is False
    refused = await again.client.post("/api/chat", json={"message": "oi", "agent": "finance"})
    assert refused.json()["error"]["code"] == "agent_disabled"


async def test_orchestrator_cannot_be_disabled(hub: Hub) -> None:
    response = await hub.client.patch("/api/agents/orchestrator", json={"enabled": False})
    assert response.status_code == 409


async def test_agent_model_can_be_set_and_cleared(hub: Hub) -> None:
    set_model = await hub.client.patch("/api/agents/developer", json={"model": "qwen3:4b"})
    assert set_model.json()["effective_model"] == "qwen3:4b"
    untouched = await hub.client.patch("/api/agents/developer", json={"enabled": True})
    assert untouched.json()["model"] == "qwen3:4b"
    cleared = await hub.client.patch("/api/agents/developer", json={"model": None})
    assert cleared.json()["effective_model"] == "fake:1b"


async def test_chat_without_a_model_explains_what_to_do(fresh_hub: Hub) -> None:
    await fresh_hub.client.post("/api/auth/setup", json=ADMIN)
    response = await fresh_hub.client.post("/api/chat", json={"message": "oi"})
    assert response.json()["error"]["code"] == "model_not_selected"


async def test_settings_are_validated_and_saved(hub: Hub) -> None:
    for bad in ({"num_ctx": 1}, {"ollama_base_url": "file:///etc"}, {"default_model": "a b"}, {"x": 1}):
        assert (await hub.client.patch("/api/settings", json=bad)).status_code == 422
    saved = await hub.client.patch("/api/settings", json={"ollama_base_url": "http://10.0.0.5:11434/"})
    assert saved.json()["ollama_base_url"] == "http://10.0.0.5:11434"
    assert saved.json()["default_model"] == "fake:1b"


async def test_database_info_hides_the_password(hub: Hub) -> None:
    response = await hub.client.get("/api/settings/database")
    assert response.json()["connected"] is True
    assert response.json()["migration"]
    assert hub.app.state.config.postgres_password.get_secret_value() not in response.text


async def test_profile(hub: Hub) -> None:
    wanted = {"theme": "dark", "default_agent": "finance"}
    await hub.client.patch("/api/me", json={"name": "Ana Lima", "preferences": wanted})
    me = (await hub.client.get("/api/me")).json()
    assert (me["name"], me["preferences"]) == ("Ana Lima", wanted)


# --- Fluxos principais ---


async def test_orchestrated_flow_is_fully_recorded(hub: Hub) -> None:
    hub.ollama.replies += [
        plan(("finance", "registrar", [])),
        call("add_transaction", kind="despesa", amount="49.90", description="mercado"),
        say("Registrado."),
    ]
    task = await hub.run("gastei 49,90 no mercado")
    assert (task["status"], task["output"], task["live"]) == ("succeeded", "Registrado.", None)
    parent, child = task["executions"]
    assert (parent["agent_slug"], child["agent_slug"]) == ("orchestrator", "finance")
    assert child["parent_id"] == parent["id"]
    assert "R$ 49,90 [Alimentação]" in child["tools"][0]["output"]

    detail = (await hub.client.get(f"/api/conversations/{task['conversation_id']}")).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    logs = (await hub.client.get(f"/api/tasks/{task['id']}/logs")).json()
    assert {"plan", "llm_call", "tool_call"} <= {log["kind"] for log in logs}
    board = (await hub.client.get("/api/dashboard")).json()
    assert (board["tasks_total"], board["tasks_active"], board["agents_enabled"]) == (1, 0, 6)
    by_participant = (await hub.client.get("/api/tasks", params={"agent": "finance"})).json()
    assert by_participant["total"] == 1


async def test_conversation_remembers_previous_messages(hub: Hub) -> None:
    hub.ollama.replies += [say("primeira resposta"), say("segunda resposta")]
    first = await hub.run("primeira pergunta", "educator")
    await hub.run("segunda pergunta", "educator", conversation_id=first["conversation_id"])
    sent = [m["content"] for m in hub.ollama.requests[-1]["messages"][1:]]
    assert sent == ["primeira pergunta", "primeira resposta", "segunda pergunta"]


async def test_finance_data_belongs_to_one_user(hub: Hub) -> None:
    hub.ollama.replies += [
        call("add_transaction", kind="receita", amount="10", description="venda"),
        say("ok"),
        call("list_transactions"),
        say("nada"),
        call("delete_transaction", transaction_id=1),
        say("não deu"),
    ]
    await hub.run("recebi 10", "finance")
    other = Hub(await new_user(hub), hub.app, hub.ollama, hub.workspace)
    listed = await other.run("liste", "finance")
    assert listed["executions"][0]["tools"][0]["output"] == "Nenhuma movimentação encontrada."
    deleted = await other.run("apague a 1", "finance")
    assert "não existe" in deleted["executions"][0]["tools"][0]["output"]
    assert deleted["approvals"] == []


async def ask_to_write(hub: Hub) -> dict:
    hub.ollama.replies += [call("write_file", path="a.txt", content="novo"), say("fim")]
    sent = await hub.ask("crie a.txt", "developer")
    return await hub.until(sent["task_id"], lambda t: t["status"] == "waiting_approval")


@pytest.mark.parametrize("approve", [True, False])
async def test_approval_flow(hub: Hub, approve: bool) -> None:
    task = await ask_to_write(hub)
    pending = (await hub.client.get("/api/approvals")).json()
    assert pending[0]["summary"] == "Criar o arquivo a.txt"
    assert "+novo" in pending[0]["detail"]
    url = f"/api/approvals/{pending[0]['id']}"

    stranger = await new_user(hub)
    assert (await stranger.post(url, json={"approve": True})).status_code == 404
    assert not (hub.workspace / "a.txt").exists()

    answers = await asyncio.gather(*(hub.client.post(url, json={"approve": approve}) for _ in range(3)))
    assert sorted(r.status_code for r in answers) == [204, 409, 409]
    done = await hub.finish(task["id"])
    assert (hub.workspace / "a.txt").exists() is approve
    assert done["approvals"][0]["status"] == ("approved" if approve else "rejected")


async def test_approval_expires_as_a_refusal(make_hub: HubFactory) -> None:
    hub = await configure(await make_hub(approval_timeout_seconds=0.2))
    done = await hub.finish((await ask_to_write(hub))["id"])
    assert done["approvals"][0]["status"] == "expired"
    assert not (hub.workspace / "a.txt").exists()


async def test_cancel_while_waiting_for_approval(hub: Hub) -> None:
    task = await ask_to_write(hub)
    assert (await hub.client.post(f"/api/tasks/{task['id']}/cancel")).status_code == 204
    done = await hub.task(task["id"])
    assert (done["status"], done["approvals"][0]["status"]) == ("cancelled", "expired")
    assert done["executions"][0]["status"] == "failed"
    late = await hub.client.post(f"/api/approvals/{done['approvals'][0]['id']}", json={"approve": True})
    assert late.status_code == 409
    assert not (hub.workspace / "a.txt").exists()
    assert (await hub.client.post(f"/api/tasks/{task['id']}/cancel")).status_code == 409


async def test_limits_while_busy(make_hub: HubFactory) -> None:
    hub = await configure(await make_hub(max_active_tasks_per_user=2))
    hub.ollama.hold = asyncio.Event()
    first = await hub.ask("um")
    same = {"message": "dois", "conversation_id": first["conversation_id"]}
    assert (await hub.client.post("/api/chat", json=same)).json()["error"]["code"] == "conversation_busy"
    busy = await hub.client.delete(f"/api/conversations/{first['conversation_id']}")
    assert busy.status_code == 409
    sent = await asyncio.gather(*(hub.client.post("/api/chat", json={"message": "x"}) for _ in range(3)))
    assert sorted(r.status_code for r in sent) == [202, 429, 429]
    hub.ollama.hold.set()
    await hub.finish(first["task_id"])


async def test_model_failure_reaches_the_user(hub: Hub) -> None:
    hub.ollama.replies.append({"http_status": 500, "error": "model requires more system memory"})
    task = await hub.run("oi", "educator")
    assert task["status"] == "failed"
    assert "Memória insuficiente" in task["error_message"]


async def test_restart_closes_interrupted_work(hub: Hub, make_hub: HubFactory) -> None:
    hub.ollama.hold = asyncio.Event()
    sent = await hub.ask("oi")
    await hub.until(sent["task_id"], lambda t: bool(t["executions"]))
    again = await make_hub()  # outra instância parte com a tarefa ainda aberta no banco
    again.client.cookies = hub.client.cookies
    task = await again.task(sent["task_id"])
    assert (task["status"], task["error_code"]) == ("failed", "interrupted")
    assert task["executions"][0]["status"] == "failed"


async def test_deleted_conversation_keeps_the_history(hub: Hub) -> None:
    task = await hub.run("olá")
    url = f"/api/conversations/{task['conversation_id']}"
    assert (await hub.client.delete(url)).status_code == 204
    assert (await hub.client.get(url)).status_code == 404
    kept = await hub.task(task["id"])
    assert kept["conversation_id"] is None
    assert kept["output"]


async def test_upload_and_read(hub: Hub) -> None:
    files = {"file": ("../../relatório final.txt", b"conteudo")}
    sent = await hub.client.post("/api/files", files=files)
    assert sent.json() == {"path": "uploads/relatório final.txt", "size_bytes": 8}
    assert (hub.workspace / "uploads" / "relatório final.txt").read_bytes() == b"conteudo"
    assert (await hub.client.post("/api/files", files=files)).status_code == 409
    assert (await hub.client.post("/api/files", files={"file": (".env", b"x")})).status_code == 422
    assert [f["path"] for f in (await hub.client.get("/api/files")).json()["files"]] == [sent.json()["path"]]


async def test_openapi_and_health(hub: Hub) -> None:
    anonymous = httpx.AsyncClient(transport=httpx.ASGITransport(app=hub.app), base_url=ORIGIN)
    assert (await anonymous.get("/api/health")).json() == {"status": "ok"}
    assert (await anonymous.get("/api/openapi.json")).status_code == 200
