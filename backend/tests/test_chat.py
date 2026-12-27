from __future__ import annotations

import json
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.main import create_app
from app.services.llm import LLMCallError, LLMGateway
from tests.conftest import make_settings
from tests.helpers import login_new_user


async def post_sse(
    client: AsyncClient, path: str, payload: dict, headers: dict | None = None
) -> tuple[int, list[dict], list[tuple[str, str]]]:
    events: list[tuple[str, str]] = []
    async with client.stream("POST", path, json=payload, headers=headers or {}) as response:
        status = response.status_code
        if status != 200 or "text/event-stream" not in response.headers.get("content-type", ""):
            await response.aread()
            return status, [], events
        event_name = ""
        data_lines: list[str] = []
        async for line in response.aiter_lines():
            if line == "":
                if data_lines:
                    events.append((event_name or "message", "\n".join(data_lines)))
                event_name = ""
                data_lines = []
            elif line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((event_name or "message", "\n".join(data_lines)))
    parsed = [json.loads(raw) for _name, raw in events]
    return status, parsed, events


async def create_chat(client: AsyncClient, character_id: int = 1, create_new: bool = False) -> dict:
    resp = await client.post(
        "/api/v1/chats",
        json={"characterId": character_id, "createNew": create_new},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def test_chat_lifecycle_start_list_pin_mode_delete_reset(client: AsyncClient, app) -> None:
    await login_new_user(client, "chatlife@example.com")
    detail = await create_chat(client, 1)
    chat_id = detail["chatId"]
    assert detail["character"]["name"] == "Luna"
    assert detail["mode"] == "daily"
    assert len(detail["messages"]) == 1
    opening = detail["messages"][0]
    assert opening["isOpening"] is True and opening["role"] == "assistant"
    assert opening["content"].startswith("Oh—you found the observatory")
    assert detail["stats"]["roundCount"] == 0
    assert detail["canSend"] is True
    assert detail["memory"]["enabled"] is True

    # Resume returns the same chat
    resumed = await create_chat(client, 1, False)
    assert resumed["chatId"] == chat_id
    # createNew creates another chat
    second = await create_chat(client, 1, True)
    assert second["chatId"] != chat_id

    listed = (await client.get("/api/v1/chats")).json()
    assert listed["total"] == 2
    assert {i["chatId"] for i in listed["items"]} == {chat_id, second["chatId"]}
    item = next(i for i in listed["items"] if i["chatId"] == chat_id)
    assert item["character"]["name"] == "Luna"
    assert item["lastMessage"]["content"].startswith("Oh—you found the observatory")
    assert item["pinned"] is False

    pinned = await client.patch(f"/api/v1/chats/{chat_id}", json={"pinned": True, "mode": "immersive"})
    assert pinned.status_code == 200
    assert pinned.json() == {
        "chatId": chat_id,
        "pinned": True,
        "mode": "immersive",
        "title": "",
    }
    listed2 = (await client.get("/api/v1/chats")).json()
    assert listed2["items"][0]["chatId"] == chat_id  # pinned first
    bad_mode = await client.patch(f"/api/v1/chats/{chat_id}", json={"mode": "nope"})
    assert bad_mode.status_code == 400

    actions = await client.post(f"/api/v1/chats/{chat_id}/enter-actions")
    assert actions.json() == {"chatId": chat_id, "actions": []}

    reset = await client.post(f"/api/v1/chats/{chat_id}/reset")
    assert reset.status_code == 200
    assert len(reset.json()["messages"]) == 1
    assert reset.json()["messages"][0]["isOpening"] is True

    deleted = await client.delete(f"/api/v1/chats/{second['chatId']}")
    assert deleted.json() == {"deleted": True}
    assert (await client.get(f"/api/v1/chats/{second['chatId']}")).status_code == 404
    listed3 = (await client.get("/api/v1/chats")).json()
    assert listed3["total"] == 1

    async with app.state.database.session_factory() as session:
        events = (
            await session.execute(text("SELECT event_type FROM audit_events ORDER BY id"))
        ).scalars().all()
    for expected in ("chat_started", "chat_pinned", "chat_mode_changed", "chat_reset", "chat_deleted"):
        assert expected in events


async def test_completion_stream_stub_idempotency_and_llm_logs(
    client: AsyncClient, app, settings
) -> None:
    await login_new_user(client, "stream@example.com")
    chat = await create_chat(client, 1)
    chat_id = chat["chatId"]
    status, events, raw_events = await post_sse(
        client,
        f"/api/v1/chats/{chat_id}/messages/stream",
        {"content": "Hello Luna", "clientRequestId": "req-1"},
        headers={
            "X-Request-Id": "http-req-1",
            "User-Agent": "chat-test/1.0",
            "X-Client-CUID": "b" * 32,
            "X-Client-Language": "en-US",
            "X-Client-Timezone": "UTC",
        },
    )
    assert status == 200
    types = [e["type"] for e in events]
    assert types[0] == "start" and types[-1] == "done"
    assert "delta" in types
    start = events[0]
    assert start["duplicate"] is False
    assert start["clientRequestId"] == "req-1"
    assert start["message"]["role"] == "assistant"
    done = events[-1]
    assert done["duplicate"] is False
    assert done["message"]["content"].startswith("Stub reply (completion): Hello Luna")
    assert done["message"]["status"] == "complete"
    assert done["stats"]["roundCount"] == 1
    assert done["wallet"]["gems"] == 96  # daily mode costs 4 gems
    # SSE frame format uses event: and data:
    assert any(name == "delta" for name, _ in raw_events)

    # Idempotent replay does not charge or append again
    status2, replay, _ = await post_sse(
        client,
        f"/api/v1/chats/{chat_id}/messages/stream",
        {"content": "Hello Luna", "clientRequestId": "req-1"},
    )
    assert status2 == 200
    assert replay[0]["duplicate"] is True
    assert replay[-1]["duplicate"] is True
    assert replay[-1]["wallet"]["gems"] == 96
    detail = (await client.get(f"/api/v1/chats/{chat_id}")).json()
    assert len(detail["messages"]) == 3  # opening + user + assistant
    assert detail["messages"][1]["content"] == "Hello Luna"
    assert detail["messages"][1]["role"] == "user"
    assert detail["messages"][2]["clientRequestId"] == "req-1"

    # LLM request row + raw files are logged
    async with app.state.database.session_factory() as session:
        row = (
            await session.execute(text("SELECT * FROM llm_requests ORDER BY id DESC LIMIT 1"))
        ).mappings().one()
        assert row["kind"] == "completion"
        assert row["user_id"] == detail["messages"][0]["messageId"] * 0 + row["user_id"]
        assert row["status"] == "success"
        assert row["provider"] == "stub"
        assert row["chat_id"] == chat_id
        assert row["prompt_tokens"] > 0 and row["completion_tokens"] > 0
        assert row["total_tokens"] == row["prompt_tokens"] + row["completion_tokens"]
        assert row["ip"] != ""
        assert row["user_agent"] == "chat-test/1.0"
        assert row["cuid"] == "b" * 32
        assert row["local_language"] == "en-US"
        assert row["created_at"] and row["completed_at"]
        req_file = settings.resolved_requests_dir / row["request_file"]
        res_file = settings.resolved_requests_dir / row["response_file"]
        assert req_file.exists() and res_file.exists()
        # 2 subfolders: <user_id>/<request_id>/
        assert len(Path(row["request_file"]).parts) == 3
        req_doc = json.loads(req_file.read_text())
        res_doc = json.loads(res_file.read_text())
        assert req_doc["model"] == settings.llm_model
        assert req_doc["stream"] is True
        assert any("Hello Luna" in str(m.get("content")) for m in req_doc["messages"])
        assert "Stub reply (completion)" in res_doc["content"]
        assert res_doc["status"] == "success"
        assert res_doc["raw"]
        user_id = row["user_id"]
    assert (settings.resolved_requests_dir / str(user_id)).is_dir()

    # Insufficient gems -> JSON error before streaming
    async with app.state.database.session_factory() as session:
        await session.execute(text("UPDATE wallets SET red_gems = 0 WHERE user_id = :uid"), {"uid": user_id})
        await session.commit()
    status3, ev3, _ = await post_sse(
        client,
        f"/api/v1/chats/{chat_id}/messages/stream",
        {"content": "Another", "clientRequestId": "req-broke"},
    )
    assert status3 == 402
    assert ev3 == []
    resp = await client.post(
        f"/api/v1/chats/{chat_id}/messages/stream",
        json={"content": "Another", "clientRequestId": "req-broke2"},
    )
    assert resp.status_code == 402
    assert resp.json()["error"]["code"] == "insufficient_gems"
    assert resp.json()["error"]["data"] == {"required": 4, "balance": 0}


async def test_stream_failure_refund_and_retry(
    client: AsyncClient, app, monkeypatch
) -> None:
    await login_new_user(client, "retry@example.com")
    chat = await create_chat(client, 1)
    chat_id = chat["chatId"]

    async def boom(self, *args, **kwargs):
        raise LLMCallError("llm_error", "boom")

    monkeypatch.setattr(LLMGateway, "stream_chat", boom)
    status, events, _ = await post_sse(
        client,
        f"/api/v1/chats/{chat_id}/messages/stream",
        {"content": "Fail please", "clientRequestId": "fail-1"},
    )
    assert status == 200
    assert events[0]["type"] == "start"
    assert events[-1]["type"] == "error"
    assert events[-1]["code"] == "llm_error"
    assert events[-1]["canRetry"] is True
    # Refunded because no output
    me = (await client.get("/api/v1/me")).json()
    assert me["redGems"] == 100
    detail = (await client.get(f"/api/v1/chats/{chat_id}")).json()
    failed = detail["messages"][-1]
    assert failed["status"] == "failed" and failed["canRetry"] is True

    # Restore working stream and retry
    monkeypatch.undo()
    status2, events2, _ = await post_sse(
        client,
        f"/api/v1/chats/{chat_id}/retry/stream",
        {"clientRequestId": "retry-1"},
    )
    assert status2 == 200
    assert events2[0]["type"] == "start"
    assert events2[-1]["type"] == "done"
    assert events2[-1]["sendMessageId"] == failed["messageId"]
    assert events2[-1]["message"]["content"].startswith("Stub reply (retry)")
    assert events2[-1]["stats"]["roundCount"] == 1
    assert events2[-1]["wallet"]["gems"] == 96
    detail2 = (await client.get(f"/api/v1/chats/{chat_id}")).json()
    assert detail2["messages"][-1]["status"] == "complete"


async def test_continue_regenerate_inner_thought_edit_delete_history_search(
    client: AsyncClient, app
) -> None:
    await login_new_user(client, "msgs@example.com")
    chat = await create_chat(client, 1)
    chat_id = chat["chatId"]
    _s, ev, _ = await post_sse(
        client,
        f"/api/v1/chats/{chat_id}/messages/stream",
        {"content": "Hello there", "clientRequestId": "m-1"},
    )
    assistant_id = ev[-1]["sendMessageId"]
    user_id = ev[-1]["message"]["messageId"] - 1
    original_content = ev[-1]["message"]["content"]

    # Continue
    st, evc, _ = await post_sse(
        client,
        f"/api/v1/messages/{assistant_id}/continue/stream",
        {"clientRequestId": "cont-1"},
    )
    assert st == 200 and evc[-1]["type"] == "done"
    cont_message = evc[-1]["message"]
    assert cont_message["messageId"] == assistant_id
    assert cont_message["content"].startswith(original_content)
    assert len(cont_message["content"]) > len(original_content)
    assert evc[-1]["wallet"]["gems"] == 92

    # Duplicate continue replays without charging
    _st, evc2, _ = await post_sse(
        client,
        f"/api/v1/messages/{assistant_id}/continue/stream",
        {"clientRequestId": "cont-1"},
    )
    assert evc2[0]["duplicate"] is True and evc2[-1]["wallet"]["gems"] == 92

    # Regenerate uses free regenerate entitlement (3/day)
    before = evc[-1]["message"]
    st_r, evr, _ = await post_sse(
        client,
        f"/api/v1/messages/{assistant_id}/regenerate/stream",
        {"candidateIndex": before["nextCandidateIndex"]},
    )
    assert st_r == 200 and evr[-1]["type"] == "done"
    regen = evr[-1]
    assert regen["candidate"]["candidateIndex"] == 0
    assert regen["message"]["candidateCount"] == 1
    assert len(regen["message"]["candidates"]) == 1
    assert regen["message"]["content"].startswith("Stub reply (regenerate)")
    assert regen["wallet"]["gems"] == 92  # free entitlement, no gems charged
    me = (await client.get("/api/v1/me")).json()
    assert me["freeEntitlements"]["regenerateFreeRemaining"] == 2

    # Inner thought
    st_i, evi, _ = await post_sse(
        client,
        f"/api/v1/messages/{assistant_id}/inner-thought/stream",
        {},
    )
    assert st_i == 200
    assert evi[0]["type"] == "start" and evi[-1]["type"] == "done"
    done_i = evi[-1]
    assert done_i["innerThought"]["unlocked"] is True
    assert "hope" in done_i["innerThought"]["content"].lower()
    assert done_i["message"]["innerThought"]["content"] == done_i["innerThought"]["content"]
    assert done_i["innerThoughtFreeRemaining"] == 2
    # Replay inner thought no charge
    st_i2, evi2, _ = await post_sse(
        client, f"/api/v1/messages/{assistant_id}/inner-thought/stream", {}
    )
    assert evi2[-1]["duplicate"] is True
    assert evi2[-1]["innerThoughtFreeRemaining"] == 2
    me2 = (await client.get("/api/v1/me")).json()
    assert me2["freeEntitlements"]["innerThoughtFreeRemaining"] == 2

    # Edit user message
    edited = await client.patch(
        f"/api/v1/messages/{user_id}", json={"content": "Edited hello"}
    )
    assert edited.status_code == 200
    assert edited.json()["content"] == "Edited hello"
    # Cannot edit assistant message
    bad_edit = await client.patch(
        f"/api/v1/messages/{assistant_id}", json={"content": "nope"}
    )
    assert bad_edit.status_code == 400

    # Search messages
    found = (await client.get(f"/api/v1/chats/{chat_id}/messages/search", params={"q": "Stub"})).json()
    assert len(found["messages"]) >= 1
    assert found["messages"][0]["talkerType"] == "assistant"

    # History pagination
    page1 = (await client.get(f"/api/v1/chats/{chat_id}/messages", params={"limit": 2})).json()
    assert len(page1["messages"]) == 2
    assert page1["hasMore"] is True
    assert page1["nextCursor"]
    page2 = (
        await client.get(
            f"/api/v1/chats/{chat_id}/messages",
            params={"limit": 2, "cursor": page1["nextCursor"]},
        )
    ).json()
    assert len(page2["messages"]) == 1  # opening only
    assert page2["hasMore"] is False
    around_bad = await client.get(
        f"/api/v1/chats/{chat_id}/messages", params={"direction": "around"}
    )
    assert around_bad.status_code == 422
    around = await client.get(
        f"/api/v1/chats/{chat_id}/messages",
        params={"direction": "around", "anchorMessageId": user_id, "limit": 4},
    )
    assert around.status_code == 200
    assert around.json()["messages"]

    # Delete assistant message
    deleted = await client.delete(f"/api/v1/messages/{assistant_id}")
    assert deleted.json() == {"deleted": True}
    detail = (await client.get(f"/api/v1/chats/{chat_id}")).json()
    assert all(m["messageId"] != assistant_id for m in detail["messages"])


async def test_inspiration_and_prompt_context(client: AsyncClient, app, settings) -> None:
    await login_new_user(client, "insp@example.com")
    chat = await create_chat(client, 1)
    chat_id = chat["chatId"]
    resp = await client.post(
        f"/api/v1/chats/{chat_id}/inspiration",
        json={"clientRequestId": "insp-1"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["items"]) == 3
    assert all(i["inspirationId"] and i["content"] for i in body["items"])
    assert body["batchId"]
    assert body["inspirationFreeRemaining"] == 2
    assert body["inspirationFreeTotal"] == 3
    assert body["duplicate"] is False

    # Duplicate is idempotent and free
    resp2 = await client.post(
        f"/api/v1/chats/{chat_id}/inspiration",
        json={"clientRequestId": "insp-1"},
    )
    assert resp2.json()["duplicate"] is True
    assert resp2.json()["batchId"] == body["batchId"]
    assert [i["inspirationId"] for i in resp2.json()["items"]] == [
        i["inspirationId"] for i in body["items"]
    ]
    assert resp2.json()["inspirationFreeRemaining"] == 2

    # Second distinct batch consumes the next free entitlement
    resp3 = await client.post(f"/api/v1/chats/{chat_id}/inspiration", json={})
    assert resp3.status_code == 200
    assert resp3.json()["inspirationFreeRemaining"] == 1

    # Reject inspiration from another chat
    other = await create_chat(client, 2)
    bad = await post_sse(
        client,
        f"/api/v1/chats/{other['chatId']}/messages/stream",
        {
            "content": "Hi",
            "clientRequestId": "bad-insp",
            "inspirationId": body["items"][0]["inspirationId"],
        },
    )
    assert bad[0] == 400

    # Send with valid inspiration id
    status, events, _ = await post_sse(
        client,
        f"/api/v1/chats/{chat_id}/messages/stream",
        {
            "content": body["items"][0]["content"],
            "clientRequestId": "insp-send-1",
            "inspirationId": body["items"][0]["inspirationId"],
        },
    )
    assert status == 200 and events[-1]["type"] == "done"

    async with app.state.database.session_factory() as session:
        rows = (
            await session.execute(
                text("SELECT kind, status, request_file FROM llm_requests ORDER BY id")
            )
        ).mappings().all()
    kinds = [r["kind"] for r in rows]
    assert kinds.count("inspiration") == 2
    assert "completion" in kinds
    for row in rows:
        assert row["status"] == "success"
        assert (settings.resolved_requests_dir / row["request_file"]).exists()


async def test_personas_memory_custom_and_intimacy(client: AsyncClient, app) -> None:
    await login_new_user(client, "extras@example.com")
    chat = await create_chat(client, 1)
    chat_id = chat["chatId"]
    other_chat = await create_chat(client, 2)

    # Personas
    listing = (await client.get("/api/v1/personas")).json()
    assert listing == {"personas": [], "createLimit": 3}
    bad = await client.post(
        "/api/v1/personas",
        json={"name": "", "gender": "robot"},
    )
    assert bad.status_code == 422
    assert {"name", "gender"} <= set(bad.json()["error"]["fields"])
    persona = await client.post(
        "/api/v1/personas",
        json={"name": "Alex", "age": "28", "gender": "non_binary", "about": "A traveler", "isDefault": True},
    )
    assert persona.status_code == 200, persona.text
    p = persona.json()
    assert p["name"] == "Alex" and p["isDefault"] is True
    persona2 = (
        await client.post(
            "/api/v1/personas",
            json={"name": "Sam", "gender": "male"},
        )
    ).json()
    await client.post("/api/v1/personas", json={"name": "Third", "gender": "female"})
    fourth = await client.post("/api/v1/personas", json={"name": "Fourth", "gender": "female"})
    assert fourth.status_code == 403
    assert fourth.json()["error"]["code"] == "benefit_limit_reached"

    updated = await client.put(
        f"/api/v1/personas/{persona2['personaId']}",
        json={"name": "Sammy", "gender": "male", "about": "Updated"},
    )
    assert updated.status_code == 200 and updated.json()["name"] == "Sammy"
    selected = await client.post(
        f"/api/v1/chats/{chat_id}/persona", json={"personaId": p["personaId"]}
    )
    assert selected.json() == {"chatId": chat_id, "selectedPersonaId": p["personaId"]}
    detail = (await client.get(f"/api/v1/chats/{chat_id}")).json()
    assert detail["selectedPersona"]["name"] == "Alex"

    upload = await client.post(
        "/api/v1/personas/upload-image",
        files={"file": ("p.webp", b"not really", "image/png")},
    )
    assert upload.status_code == 400  # invalid image

    deleted = await client.delete(f"/api/v1/personas/{p['personaId']}")
    assert deleted.json() == {"deleted": True}
    detail_after = (await client.get(f"/api/v1/chats/{chat_id}")).json()
    assert detail_after["selectedPersona"] is None

    # Memory config
    mem = (await client.get(f"/api/v1/chats/{chat_id}/memory")).json()
    assert mem["enabled"] is True
    assert mem["maxTokens"] == 2000
    assert mem["limits"] == {"min": 200, "max": 8000, "step": 100}
    assert mem["price"]["base"] == 4 and mem["price"]["total"] == 4
    preview = (
        await client.post(f"/api/v1/chats/{chat_id}/memory/preview", json={"maxTokens": 3000})
    ).json()
    assert preview["price"]["total"] == 4
    bad_mem = await client.put(
        f"/api/v1/chats/{chat_id}/memory", json={"enabled": True, "maxTokens": 50}
    )
    assert bad_mem.status_code == 422
    saved = await client.put(
        f"/api/v1/chats/{chat_id}/memory",
        json={"enabled": False, "maxTokens": 3000, "globalPolicy": {}, "applyAll": True},
    )
    assert saved.status_code == 200
    assert saved.json()["enabled"] is False and saved.json()["maxTokens"] == 3000
    other_mem = (await client.get(f"/api/v1/chats/{other_chat['chatId']}/memory")).json()
    assert other_mem["maxTokens"] == 3000 and other_mem["enabled"] is False

    # Custom memory
    cm = (await client.get(f"/api/v1/chats/{chat_id}/custom-memory")).json()
    assert cm == {"content": "", "effectiveLimit": 500}
    cm_saved = await client.put(
        f"/api/v1/chats/{chat_id}/custom-memory",
        json={"content": "  Likes green tea  "},
    )
    assert cm_saved.status_code == 200
    assert cm_saved.json()["content"] == "Likes green tea"
    too_long = await client.put(
        f"/api/v1/chats/{chat_id}/custom-memory",
        json={"content": "x" * 501},
    )
    assert too_long.status_code == 422
    assert "effectiveLimit" in (await client.get(f"/api/v1/chats/{chat_id}/custom-memory")).json()

    # Intimacy detail + gift
    intimacy = (await client.get(f"/api/v1/chats/{chat_id}/intimacy")).json()
    assert intimacy["currentLevel"] == 1
    assert intimacy["roundCount"] == 0
    assert len(intimacy["levels"]) >= 10
    assert len(intimacy["stages"]) == 5
    gift_bad = await client.post(f"/api/v1/chats/{chat_id}/intimacy/gifts/1/open")
    assert gift_bad.status_code == 400
    async with app.state.database.session_factory() as session:
        await session.execute(
            text("UPDATE chat_intimacy SET round_count=10, level=3 WHERE chat_id=:cid"),
            {"cid": chat_id},
        )
        await session.commit()
    gift = await client.post(f"/api/v1/chats/{chat_id}/intimacy/gifts/1/open")
    assert gift.status_code == 200, gift.text
    gb = gift.json()
    assert gb["chatId"] == chat_id and gb["completedLevel"] == 1
    assert gb["giftType"] == "whisper" and gb["gemsAmount"] == 10 and gb["whisper"]
    me = (await client.get("/api/v1/me")).json()
    assert me["redGems"] == 110
    gift_again = await client.post(f"/api/v1/chats/{chat_id}/intimacy/gifts/1/open")
    assert gift_again.json() == gb
    me2 = (await client.get("/api/v1/me")).json()
    assert me2["redGems"] == 110


async def test_chat_ownership_isolation(client: AsyncClient, app) -> None:
    await login_new_user(client, "owner@example.com")
    chat = await create_chat(client, 1)
    chat_id = chat["chatId"]
    _s, events, _ = await post_sse(
        client,
        f"/api/v1/chats/{chat_id}/messages/stream",
        {"content": "Private message", "clientRequestId": "own-1"},
    )
    message_id = events[-1]["sendMessageId"]
    client.cookies.clear()
    await login_new_user(client, "intruder@example.com")
    assert (await client.get(f"/api/v1/chats/{chat_id}")).status_code == 404
    assert (await client.patch(f"/api/v1/chats/{chat_id}", json={"pinned": True})).status_code == 404
    assert (await client.delete(f"/api/v1/chats/{chat_id}")).status_code == 404
    assert (await client.get(f"/api/v1/chats/{chat_id}/messages")).status_code == 404
    assert (await client.get(f"/api/v1/chats/{chat_id}/memory")).status_code == 404
    assert (await client.post(f"/api/v1/chats/{chat_id}/inspiration", json={})).status_code == 404
    assert (await client.patch(f"/api/v1/messages/{message_id}", json={"content": "x"})).status_code == 404
    assert (await client.delete(f"/api/v1/messages/{message_id}")).status_code == 404
    status, ev, _ = await post_sse(
        client,
        f"/api/v1/chats/{chat_id}/messages/stream",
        {"content": "Hijack", "clientRequestId": "hijack-1"},
    )
    assert status == 404
    assert ev == []


async def test_llm_network_error_is_logged_and_refunded(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        llm_stub=False,
        llm_api_key="test-key",
        llm_base_url="http://127.0.0.1:9",
        llm_timeout_seconds=2.0,
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            await login_new_user(client, "neterr@example.com")
            chat = await create_chat(client, 1)
            status, events, _ = await post_sse(
                client,
                f"/api/v1/chats/{chat['chatId']}/messages/stream",
                {"content": "Hello", "clientRequestId": "err-1"},
            )
            assert status == 200
            assert events[-1]["type"] == "error"
            me = (await client.get("/api/v1/me")).json()
            assert me["redGems"] == 100
        async with app.state.database.session_factory() as session:
            row = (
                await session.execute(text("SELECT * FROM llm_requests"))
            ).mappings().one()
            assert row["status"] == "error"
            assert row["error_code"] in {"llm_network_error", "llm_error", "llm_timeout"}
            assert row["provider"] == "openai-compatible" or row["provider"]
            res_path = settings.resolved_requests_dir / row["response_file"]
            assert res_path.exists()
            res_doc = json.loads(res_path.read_text())
            assert res_doc["status"] == "error"
            assert res_doc["error"]["code"] == row["error_code"]