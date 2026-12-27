from __future__ import annotations

from pathlib import Path

from fastapi import Request
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from starlette.requests import Request as StarletteRequest

from app.config import Settings
from app.core.request_info import RequestInfo, extract_client_ip, is_origin_allowed
from app.db.migrate import run_migrations_sqlite
from app.main import create_app
from app.services.audit import record_audit_event
from app.services.config import seed_default_config, set_config_value
from app.core.request_info import utcnow_iso
from tests.conftest import make_settings


async def test_health(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["app"] == "joiara"


async def test_startup_and_config_shapes(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/startup")
    assert resp.status_code == 200
    data = resp.json()
    assert data["blocked"] is False
    assert data["forceUpgrade"] is False
    assert data["supportedLanguages"] == ["en"]
    assert "languageResources" not in data

    resp = await client.get("/api/v1/config")
    assert resp.status_code == 200
    cfg = resp.json()
    assert isinstance(cfg["tags"], list) and len(cfg["tags"]) == 12
    assert [m["key"] for m in cfg["chatModes"]] == [
        "immersive",
        "story",
        "companion",
        "daily",
    ]
    assert [m["price"]["gems"] for m in cfg["chatModes"]] == [12, 8, 8, 4]
    assert cfg["innerThoughtCostGems"] == 2
    assert cfg["inspirationGenerateCostGems"] == 4
    assert cfg["memoryReelGenerateCostGems"] == 100
    assert cfg["membershipBenefits"]["plus"]["monthlyGemAmount"] == "500"
    assert cfg["auth"] == {"password": True, "oauthProviders": []}


async def test_request_id_echo_and_generation(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/health", headers={"X-Request-Id": "req-abc-123"})
    assert resp.headers["x-request-id"] == "req-abc-123"

    resp = await client.get("/api/v1/health")
    generated = resp.headers["x-request-id"]
    assert len(generated) == 32
    int(generated, 16)  # hex


async def test_error_shapes(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/does-not-exist")
    assert resp.status_code == 404
    assert resp.json() == {"error": {"code": "not_found", "message": "Not found"}}

    resp = await client.get("/api/v1/me")
    assert resp.status_code == 401
    assert resp.json() == {
        "error": {"code": "unauthorized", "message": "Authentication required"}
    }


async def test_origin_check_blocks_cross_origin_mutations(client: AsyncClient) -> None:
    resp = await client.post(
        "/api/v1/health",
        headers={"Origin": "https://evil.example"},
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "invalid_origin"

    resp = await client.post(
        "/api/v1/health",
        headers={"Origin": "http://localhost:5173"},
    )
    assert resp.status_code == 405
    assert resp.json()["error"]["code"] == "method_not_allowed"


async def test_cors_headers(client: AsyncClient) -> None:
    resp = await client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert resp.headers["access-control-allow-credentials"] == "true"


def test_localhost_any_port_allowed_in_dev(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, env="development")

    def req(host: str) -> StarletteRequest:
        return StarletteRequest(
            {
                "type": "http",
                "method": "POST",
                "path": "/api/v1/auth/email/request-code",
                "headers": [(b"host", host.encode())],
                "client": ("127.0.0.1", 1234),
                "scheme": "http",
                "query_string": b"",
                "server": (host, 80),
                "root_path": "",
            }
        )

    assert is_origin_allowed("http://localhost:5174", req("localhost:8000"), settings)
    assert is_origin_allowed("http://127.0.0.1:9999", req("localhost:8000"), settings)
    assert is_origin_allowed("http://localhost:5173", req("localhost:8000"), settings)
    # Same host as the request (reverse proxy / tunnel) is allowed.
    assert is_origin_allowed("https://abc.trycloudflare.com", req("abc.trycloudflare.com"), settings)
    assert not is_origin_allowed("https://evil.example", req("localhost:8000"), settings)

    prod = make_settings(tmp_path, env="production")
    assert not is_origin_allowed("http://localhost:9999", req("api.example.com"), prod)
    assert is_origin_allowed("http://localhost:5173", req("api.example.com"), prod)


async def test_origin_middleware_allows_localhost_any_port(client: AsyncClient) -> None:
    # POST /health is not a route -> 405 means origin check passed.
    resp = await client.post(
        "/api/v1/health",
        headers={"Origin": "http://localhost:9999", "Host": "localhost:8000"},
    )
    assert resp.status_code == 405
    assert resp.json()["error"]["code"] == "method_not_allowed"


def test_extract_client_ip_modes(tmp_path: Path) -> None:
    def make_request(headers: dict[str, str]) -> StarletteRequest:
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
            "client": ("10.0.0.5", 12345),
            "scheme": "http",
            "query_string": b"",
            "server": ("testserver", 80),
            "root_path": "",
        }
        return StarletteRequest(scope)

    req = make_request(
        {
            "cf-connecting-ip": "203.0.113.9",
            "x-forwarded-for": "198.51.100.1, 10.0.0.1",
        }
    )

    none_mode = make_settings(tmp_path, trust_proxy_mode="none")
    assert extract_client_ip(req, none_mode) == "10.0.0.5"

    cf_mode = make_settings(tmp_path, trust_proxy_mode="cloudflare")
    assert extract_client_ip(req, cf_mode) == "203.0.113.9"

    any_mode = make_settings(tmp_path, trust_proxy_mode="any")
    assert extract_client_ip(req, any_mode) == "198.51.100.1"

    forwarded_only = make_request({"x-forwarded-for": "198.51.100.2, 10.0.0.1"})
    assert extract_client_ip(forwarded_only, cf_mode) == "198.51.100.2"


def test_migrations_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "db.sqlite"
    first = run_migrations_sqlite(db_path)
    assert first[0] == "0001_schema.sql"
    assert "0002_auth_account.sql" in first
    second = run_migrations_sqlite(db_path)
    assert second == []

    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {
            "schema_migrations",
            "app_config",
            "audit_events",
            "users",
            "sessions",
            "email_otps",
        } <= tables
        names = [
            row[0] for row in conn.execute("SELECT name FROM schema_migrations").fetchall()
        ]
        assert names[0] == "0001_schema.sql"
        assert "0002_auth_account.sql" in names
    finally:
        conn.close()


async def test_seed_is_idempotent_and_does_not_overwrite(settings: Settings) -> None:
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        database = application.state.database
        async with database.session_factory() as session:
            result = await session.execute(text("SELECT key FROM app_config"))
            keys = {row[0] for row in result.fetchall()}
            assert {"startup", "common_config"} <= keys
            await set_config_value(
                session,
                "startup",
                {
                    "blocked": True,
                    "blockReason": "maintenance",
                    "forceUpgrade": False,
                    "forceUpgradeReason": "",
                    "supportedLanguages": ["en"],
                },
            )
            await session.commit()

            await seed_default_config(session)
            await session.commit()

            result = await session.execute(
                text("SELECT value_json FROM app_config WHERE key='startup'")
            )
            assert "maintenance" in result.scalar_one()


async def test_audit_service_records_request_context(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, trust_proxy_mode="cloudflare")
    application = create_app(settings)

    @application.post("/api/v1/_test/audit")
    async def _audit_test(request: Request):
        info: RequestInfo = request.state.request_info
        await record_audit_event(
            application.state.database,
            info=info,
            event_type="sample_action",
            user_id=42,
            status_code=200,
            metadata={"hello": "world"},
        )
        return {"ok": True}

    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://testserver") as c:
            resp = await c.post(
                "/api/v1/_test/audit",
                headers={
                    "CF-Connecting-IP": "203.0.113.77",
                    "User-Agent": "joiara-test/1.0",
                    "X-Request-Id": "audit-req-1",
                    "X-Client-CUID": "0123456789abcdef0123456789abcdef",
                    "X-Client-Language": "en-US",
                    "X-Client-Timezone": "Europe/Paris",
                },
            )
            assert resp.status_code == 200
            assert resp.headers["x-request-id"] == "audit-req-1"

        async with application.state.database.session_factory() as session:
            row = (
                await session.execute(
                    text("SELECT * FROM audit_events WHERE event_type='sample_action'")
                )
            ).mappings().one()
            assert row["user_id"] == 42
            assert row["ip"] == "203.0.113.77"
            assert row["user_agent"] == "joiara-test/1.0"
            assert row["request_id"] == "audit-req-1"
            assert row["method"] == "POST"
            assert row["path"] == "/api/v1/_test/audit"
            assert row["status_code"] == 200
            assert row["cuid"] == "0123456789abcdef0123456789abcdef"
            assert row["local_language"] == "en-US"
            assert row["local_timezone"] == "Europe/Paris"
            assert '"hello": "world"' in row["metadata_json"]
            assert row["created_at"]


async def test_structured_request_log(client: AsyncClient, caplog) -> None:
    with caplog.at_level("INFO", logger="joiara.request"):
        await client.get("/api/v1/health", headers={"X-Request-Id": "log-1"})
    messages = [r.message for r in caplog.records if r.name == "joiara.request"]
    assert any('"request_id": "log-1"' in m and '"event": "http_request"' in m for m in messages)


def test_utcnow_iso_format() -> None:
    value = utcnow_iso()
    assert value.endswith("Z")
    assert "T" in value
    assert len(value) == 24
