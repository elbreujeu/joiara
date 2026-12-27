from __future__ import annotations

import sqlite3
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.main import create_app
from app.services.auth import AuthResult
from app.services.oauth import OAuthIdentity, complete_oauth_login
from app.core.request_info import RequestInfo
from tests.conftest import make_settings
from tests.helpers import email_login, login_new_user, register_password_user, request_code


async def _audit_rows(app, event_type: str | None = None) -> list[dict]:
    async with app.state.database.session_factory() as session:
        if event_type:
            rows = (
                await session.execute(
                    text("SELECT * FROM audit_events WHERE event_type = :t ORDER BY id"),
                    {"t": event_type},
                )
            ).mappings().all()
        else:
            rows = (
                await session.execute(text("SELECT * FROM audit_events ORDER BY id"))
            ).mappings().all()
        return [dict(r) for r in rows]


async def test_email_otp_signup_login_and_session(client: AsyncClient, app) -> None:
    email = "Ava@Example.com"
    resp = await client.post(
        "/api/v1/auth/email/request-code",
        json={"email": email, "purpose": "login"},
        headers={"User-Agent": "joiara-test/2.0", "X-Request-Id": "req-otp-1"},
    )
    assert resp.status_code == 200
    code = resp.json()["devCode"]
    assert len(code) == 6

    bad = await client.post(
        "/api/v1/auth/email/login",
        json={"email": email, "code": "000000" if code != "000000" else "111111"},
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "invalid_code"

    resp = await client.post(
        "/api/v1/auth/email/login",
        json={"email": email, "code": code},
        headers={"X-Client-CUID": "a" * 32, "X-Client-Language": "en-US", "X-Client-Timezone": "UTC"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["isNewUser"] is True
    user = body["user"]
    assert user["email"] == "ava@example.com"
    assert user["profileSetupRequired"] is True
    assert user["gems"] == 100 and user["redGems"] == 100
    assert user["hasPassword"] is False
    assert user["membership"]["tier"] == "none"
    assert user["freeEntitlements"]["inspirationFreeTotal"] == 3
    assert user["pushPreferences"]["announcements"] is True

    cookies = resp.headers.get_list("set-cookie")
    session_cookie = next(c for c in cookies if c.startswith("session="))
    hint_cookie = next(c for c in cookies if c.startswith("joiara_session_hint="))
    assert "HttpOnly" in session_cookie
    assert "httponly" not in hint_cookie.lower()
    assert "SameSite=lax" in session_cookie

    me = await client.get("/api/v1/me")
    assert me.status_code == 200
    assert me.json()["email"] == "ava@example.com"
    assert me.json()["uid"] == user["uid"]

    # Second email login is not a signup
    code2 = await request_code(client, "ava@example.com", "login")
    second = await email_login(client, "ava@example.com", code2)
    assert second["isNewUser"] is False
    assert second["user"]["uid"] == user["uid"]

    otp_rows = await _audit_rows(app, "otp_requested")
    assert {"email": "ava@example.com", "purpose": "login", "delivery": "dev"} == {
        k: otp_rows[0]["metadata_json"] and __import__("json").loads(otp_rows[0]["metadata_json"])[k]
        for k in ("email", "purpose", "delivery")
    }
    created = await _audit_rows(app, "account_created")
    assert len(created) == 1
    assert created[0]["user_id"] == user["uid"]
    assert created[0]["ip"] != ""
    assert created[0]["cuid"] == "a" * 32
    assert created[0]["local_language"] == "en-US"
    assert created[0]["local_timezone"] == "UTC"
    assert created[0]["request_id"]
    login_rows = await _audit_rows(app, "login_success")
    assert len(login_rows) == 2
    assert login_rows[0]["user_agent"].startswith("python-httpx") or login_rows[0]["user_agent"] != ""
    otp_req = await _audit_rows(app, "otp_requested")
    assert otp_req[0]["user_agent"] == "joiara-test/2.0"


async def test_otp_attempt_limit(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, otp_max_attempts=2)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            code = await request_code(client, "limit@example.com", "login")
            wrong = "000000" if code != "000000" else "111111"
            for _ in range(2):
                resp = await client.post(
                    "/api/v1/auth/email/login",
                    json={"email": "limit@example.com", "code": wrong},
                )
                assert resp.status_code == 400
            resp = await client.post(
                "/api/v1/auth/email/login",
                json={"email": "limit@example.com", "code": code},
            )
            assert resp.status_code == 400
            assert resp.json()["error"]["code"] == "invalid_code"


async def test_otp_cooldown(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, otp_resend_cooldown_seconds=60)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            first = await client.post(
                "/api/v1/auth/email/request-code",
                json={"email": "cool@example.com", "purpose": "login"},
            )
            assert first.status_code == 200
            second = await client.post(
                "/api/v1/auth/email/request-code",
                json={"email": "cool@example.com", "purpose": "login"},
            )
            assert second.status_code == 429
            assert second.json()["error"]["code"] == "otp_cooldown"
            assert int(second.headers["retry-after"]) >= 1


async def test_otp_rate_limit_audited(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, otp_rate_limit_per_hour=1)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            await request_code(client, "rl@example.com", "login")
            second = await client.post(
                "/api/v1/auth/email/request-code",
                json={"email": "rl@example.com", "purpose": "login"},
            )
            assert second.status_code == 429
            assert second.json()["error"]["code"] == "rate_limited"
    rows = await _audit_rows(app, "otp_rate_limited")
    assert len(rows) == 1


async def test_password_register_login_change_and_reset(client: AsyncClient, app) -> None:
    email = "pwd@example.com"
    body = await register_password_user(client, email, "password123")
    assert body["isNewUser"] is True
    assert body["user"]["hasPassword"] is True
    assert (await client.get("/api/v1/me")).status_code == 200

    # Logout and verify session revoked
    out = await client.post("/api/v1/auth/logout")
    assert out.status_code == 200
    assert (await client.get("/api/v1/me")).status_code == 401
    logout_rows = await _audit_rows(app, "logout")
    assert len(logout_rows) == 1
    async with app.state.database.session_factory() as session:
        revoked = (
            await session.execute(
                text("SELECT COUNT(*) FROM sessions WHERE revoked_at IS NOT NULL")
            )
        ).scalar_one()
        assert revoked == 1
        del session

    # Wrong password
    bad = await client.post(
        "/api/v1/auth/password/login",
        json={"email": email, "password": "wrongpassword"},
    )
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "invalid_credentials"
    assert len(await _audit_rows(app, "password_login_failed")) == 1

    ok = await client.post(
        "/api/v1/auth/password/login",
        json={"email": email, "password": "password123"},
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["email"] == email

    change_bad = await client.post(
        "/api/v1/auth/password/change",
        json={"currentPassword": "wrong", "newPassword": "newpassword123"},
    )
    assert change_bad.status_code == 400
    change_ok = await client.post(
        "/api/v1/auth/password/change",
        json={"currentPassword": "password123", "newPassword": "newpassword123"},
    )
    assert change_ok.status_code == 200

    # Forgot + reset
    forgot = await client.post(
        "/api/v1/auth/password/forgot", json={"email": email}
    )
    assert forgot.status_code == 200
    reset_code = forgot.json()["devCode"]
    reset = await client.post(
        "/api/v1/auth/password/reset",
        json={"email": email, "code": reset_code, "newPassword": "thirdpassword123"},
    )
    assert reset.status_code == 200
    # Reset revoked all sessions
    assert (await client.get("/api/v1/me")).status_code == 401

    old = await client.post(
        "/api/v1/auth/password/login",
        json={"email": email, "password": "newpassword123"},
    )
    assert old.status_code == 401
    new = await client.post(
        "/api/v1/auth/password/login",
        json={"email": email, "password": "thirdpassword123"},
    )
    assert new.status_code == 200
    assert len(await _audit_rows(app, "password_reset_success")) == 1
    assert len(await _audit_rows(app, "password_changed")) == 1


async def test_signup_existing_email_error(client: AsyncClient) -> None:
    await register_password_user(client, "dup@example.com", "password123")
    resp = await client.post(
        "/api/v1/auth/email/request-code",
        json={"email": "dup@example.com", "purpose": "signup"},
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "email_already_registered"


async def test_login_method_conflict_email_vs_oauth(client: AsyncClient, app) -> None:
    # Create a Google-provider account directly through the shared login routine.
    async with app.state.database.session_factory() as session:
        info = RequestInfo(
            request_id="r-oauth",
            method="GET",
            path="/api/v1/auth/oauth/google/callback",
            ip="203.0.113.5",
            user_agent="oauth-test",
            cuid="",
            local_language="",
            local_timezone="",
        )
        result = await complete_oauth_login(
            session,
            app.state.database,
            app.state.settings,
            info,
            provider="google",
            identity=OAuthIdentity(
                provider="google",
                provider_user_id="google-sub-1",
                email="guser@example.com",
                name="G User",
            ),
        )
    assert isinstance(result, AuthResult)
    assert result.is_new_user is True

    resp = await client.post(
        "/api/v1/auth/email/request-code",
        json={"email": "guser@example.com", "purpose": "login"},
    )
    assert resp.status_code == 409
    err = resp.json()["error"]
    assert err["code"] == "login_method_conflict"
    assert err["data"] == {"email": "guser@example.com", "lastLoginMethod": "google"}

    resp = await client.post(
        "/api/v1/auth/password/login",
        json={"email": "guser@example.com", "password": "whatever123"},
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "login_method_conflict"

    # Existing email/password account trying Google login conflicts too.
    await register_password_user(client, "euser@example.com", "password123")
    async with app.state.database.session_factory() as session:
        info = RequestInfo("r2", "GET", "/cb", "127.0.0.1", "ua", "", "", "")
        try:
            await complete_oauth_login(
                session,
                app.state.database,
                app.state.settings,
                info,
                provider="google",
                identity=OAuthIdentity(
                    provider="google",
                    provider_user_id="google-sub-2",
                    email="euser@example.com",
                ),
            )
            raise AssertionError("expected conflict")
        except Exception as exc:
            assert getattr(exc, "code", None) == "login_method_conflict"
            assert exc.data["lastLoginMethod"] == "email"
    conflicts = await _audit_rows(app, "login_conflict")
    assert len(conflicts) >= 2


async def test_profile_update_and_validation(client: AsyncClient, app) -> None:
    await login_new_user(client, "prof@example.com")
    resp = await client.patch(
        "/api/v1/me",
        json={
            "name": "Ava",
            "gender": "female",
            "age": "25",
            "introduction": "Hello there",
            "completeProfileSetup": True,
        },
    )
    assert resp.status_code == 200, resp.text
    user = resp.json()
    assert user["name"] == "Ava"
    assert user["gender"] == "female"
    assert user["age"] == "25"
    assert user["profileSetupRequired"] is False
    rows = await _audit_rows(app, "profile_updated")
    assert len(rows) == 1
    import json

    meta = json.loads(rows[0]["metadata_json"])
    assert "name" in meta["fields"] and "completeProfileSetup" in meta["fields"]

    bad = await client.patch(
        "/api/v1/me",
        json={"name": "Bad@Name", "gender": "robot", "age": "17", "language": "fr"},
    )
    assert bad.status_code == 422
    fields = bad.json()["error"]["fields"]
    assert set(fields) == {"name", "gender", "age", "language"}

    partial = await client.patch("/api/v1/me", json={"introduction": "Updated bio"})
    assert partial.status_code == 200
    assert partial.json()["introduction"] == "Updated bio"
    assert partial.json()["name"] == "Ava"

    rejected = await client.patch(
        "/api/v1/me", json={"name": "x" * 31}
    )
    assert rejected.status_code == 422
    assert "name" in rejected.json()["error"]["fields"]


async def test_avatar_upload_and_static_serving(client: AsyncClient, app) -> None:
    from io import BytesIO

    from PIL import Image

    await login_new_user(client, "avatar@example.com")
    buf = BytesIO()
    Image.new("RGB", (400, 400), (255, 100, 80)).save(buf, format="PNG")
    resp = await client.post(
        "/api/v1/me/avatar",
        files={"file": ("avatar.png", buf.getvalue(), "image/png")},
    )
    assert resp.status_code == 200, resp.text
    url = resp.json()["imageUrl"]
    assert "/uploads/avatars/" in url and url.endswith(".webp")
    path = "/uploads/" + url.split("/uploads/", 1)[1]
    static = await client.get(path)
    assert static.status_code == 200
    assert static.headers["content-type"].startswith("image/webp")

    bad = await client.post(
        "/api/v1/me/avatar",
        files={"file": ("evil.txt", b"not an image", "text/plain")},
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "invalid_image"

    rows = await _audit_rows(app, "avatar_uploaded")
    assert len(rows) == 1
    assert '"path"' in rows[0]["metadata_json"]


async def test_account_delete_anonymizes(client: AsyncClient, app) -> None:
    login = await login_new_user(client, "bye@example.com")
    uid = login["user"]["uid"]
    resp = await client.post("/api/v1/me/delete", json={"confirm": False})
    assert resp.status_code == 422

    deleted = await client.post("/api/v1/me/delete", json={"confirm": True})
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True}
    assert (await client.get("/api/v1/me")).status_code == 401

    async with app.state.database.session_factory() as session:
        row = (
            await session.execute(text("SELECT * FROM users WHERE id = :id"), {"id": uid})
        ).mappings().one()
        assert row["email"] == f"deleted-{uid}@joiara.invalid"
        assert row["name"] == ""
        assert row["deleted_at"] is not None
        count = (
            await session.execute(
                text("SELECT COUNT(*) FROM user_identities WHERE user_id = :id"), {"id": uid}
            )
        ).scalar_one()
        assert count == 0
        active_sessions = (
            await session.execute(
                text(
                    "SELECT COUNT(*) FROM sessions WHERE user_id = :id AND revoked_at IS NULL"
                ),
                {"id": uid},
            )
        ).scalar_one()
        assert active_sessions == 0

    rows = await _audit_rows(app, "account_deleted")
    assert len(rows) == 1
    assert rows[0]["user_id"] == uid
    import json

    assert json.loads(rows[0]["metadata_json"])["email"] == "bye@example.com"


async def test_session_touch_and_expiry(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, session_ttl_days=30)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            await login_new_user(client, "touch@example.com")
            # Force expiry in DB
            async with app.state.database.session_factory() as session:
                await session.execute(
                    text("UPDATE sessions SET expires_at = '2000-01-01T00:00:00.000Z'")
                )
                await session.commit()
            resp = await client.get("/api/v1/me")
            assert resp.status_code == 401


async def test_oauth_start_requires_config(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/auth/oauth/google/start", follow_redirects=False)
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "oauth_not_configured"
    resp = await client.get("/api/v1/auth/oauth/apple/start", follow_redirects=False)
    assert resp.status_code == 503


async def test_oauth_start_configured_builds_url(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        google_client_id="google-client",
        google_client_secret="google-secret",
        apple_client_id="apple-service",
        apple_team_id="TEAM123",
        apple_key_id="KEY123",
        apple_private_key="-----BEGIN PRIVATE KEY-----\nfake\n-----END PRIVATE KEY-----",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            resp = await client.get(
                "/api/v1/auth/oauth/google/start", follow_redirects=False
            )
            assert resp.status_code == 302
            loc = resp.headers["location"]
            assert loc.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
            assert "client_id=google-client" in loc
            assert "code_challenge_method=S256" in loc
            assert "state=" in loc and "nonce=" in loc
            cfg = await client.get("/api/v1/config")
            assert cfg.json()["auth"]["oauthProviders"] == ["google", "apple"]
            apple = await client.get(
                "/api/v1/auth/oauth/apple/start", follow_redirects=False
            )
            assert apple.status_code == 302
            assert apple.headers["location"].startswith(
                "https://appleid.apple.com/auth/authorize?"
            )
            assert "response_mode=form_post" in apple.headers["location"]

            # Invalid state redirects to frontend login with error param
            bad = await client.get(
                "/api/v1/auth/oauth/google/callback?code=x&state=nope",
                follow_redirects=False,
            )
            assert bad.status_code == 302
            assert "/login?oauth_error=invalid_oauth_state" in bad.headers["location"]


async def test_get_me_audit_and_cookies(client: AsyncClient, app) -> None:
    await register_password_user(client, "cookie@example.com", "password123")
    # Me request should record structured request log user_id
    resp = await client.get("/api/v1/me")
    assert resp.status_code == 200
    # password change without session fails
    client.cookies.clear()
    resp = await client.post(
        "/api/v1/auth/password/change",
        json={"currentPassword": "password123", "newPassword": "newpassword123"},
    )
    assert resp.status_code == 401
