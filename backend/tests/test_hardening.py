from __future__ import annotations

from pathlib import Path

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.cli import prune_llm_logs
from app.main import create_app
from tests.conftest import make_settings
from tests.helpers import login_new_user
from tests.test_chat import create_chat, post_sse


async def test_security_headers_present(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "permissions-policy" in resp.headers
    assert "cross-origin-opener-policy" in resp.headers


async def test_request_body_size_limit(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, max_request_body_bytes=20)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            resp = await client.post(
                "/api/v1/auth/email/request-code",
                json={"email": "toolarge@example.com", "purpose": "login"},
            )
            assert resp.status_code == 413
            assert resp.json()["error"]["code"] == "payload_too_large"


async def test_llm_rate_limit(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, llm_rate_limit_per_5min=1)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            await login_new_user(client, "ratelimit@example.com")
            chat = await create_chat(client, 1)
            status, events, _ = await post_sse(
                client,
                f"/api/v1/chats/{chat['chatId']}/messages/stream",
                {"content": "First", "clientRequestId": "rl-1"},
            )
            assert status == 200 and events[-1]["type"] == "done"
            status2, events2, _ = await post_sse(
                client,
                f"/api/v1/chats/{chat['chatId']}/messages/stream",
                {"content": "Second", "clientRequestId": "rl-2"},
            )
            assert status2 == 429
            assert events2 == []
            again = await client.post(
                f"/api/v1/chats/{chat['chatId']}/inspiration", json={}
            )
            assert again.status_code == 429
            assert again.json()["error"]["code"] == "rate_limited"
            assert "retry-after" in again.headers


async def test_chat_moderation_blocks_illegal_content(client: AsyncClient, app) -> None:
    await login_new_user(client, "mod@example.com")
    chat = await create_chat(client, 1)
    resp = await client.post(
        f"/api/v1/chats/{chat['chatId']}/messages/stream",
        json={"content": "csam content", "clientRequestId": "mod-1"},
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["error"]["code"] == "content_rejected"
    assert "content" in body["error"]["fields"]
    detail = (await client.get(f"/api/v1/chats/{chat['chatId']}")).json()
    assert len(detail["messages"]) == 1  # only opening message
    me = (await client.get("/api/v1/me")).json()
    assert me["redGems"] == 100
    custom = await client.put(
        f"/api/v1/chats/{chat['chatId']}/custom-memory",
        json={"content": "child porn"},
    )
    assert custom.status_code == 422
    assert custom.json()["error"]["code"] == "content_rejected"


async def test_feedback_rate_limit(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, feedback_rate_limit_per_hour=1)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            await login_new_user(client, "feedbackrl@example.com")
            first = await client.post(
                "/api/v1/feedback", json={"description": "Nice app", "screenshotUrls": []}
            )
            assert first.status_code == 200
            second = await client.post(
                "/api/v1/feedback", json={"description": "Again", "screenshotUrls": []}
            )
            assert second.status_code == 429
            assert second.json()["error"]["code"] == "rate_limited"


async def test_prune_llm_logs(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            await login_new_user(client, "prune@example.com")
            chat = await create_chat(client, 1)
            status, events, _ = await post_sse(
                client,
                f"/api/v1/chats/{chat['chatId']}/messages/stream",
                {"content": "Hello", "clientRequestId": "prune-1"},
            )
            assert status == 200 and events[-1]["type"] == "done"
        async with app.state.database.session_factory() as session:
            row = (
                await session.execute(text("SELECT * FROM llm_requests"))
            ).mappings().one()
            req_dir = (settings.resolved_requests_dir / row["request_file"]).parent
            assert req_dir.exists()
            await session.execute(
                text(
                    "UPDATE llm_requests SET created_at='2020-01-01T00:00:00.000Z'"
                )
            )
            await session.commit()
        removed = await prune_llm_logs(30, settings)
        assert removed == 1
        assert not req_dir.exists()
        async with app.state.database.session_factory() as session:
            count = (
                await session.execute(text("SELECT COUNT(*) FROM llm_requests"))
            ).scalar_one()
            assert count == 0
