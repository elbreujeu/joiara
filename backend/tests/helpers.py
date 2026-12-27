from __future__ import annotations

from httpx import AsyncClient


async def request_code(
    client: AsyncClient,
    email: str,
    purpose: str = "login",
) -> str:
    resp = await client.post(
        "/api/v1/auth/email/request-code",
        json={"email": email, "purpose": purpose},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["success"] is True
    code = body.get("devCode")
    assert isinstance(code, str) and len(code) == 6 and code.isdigit()
    return code


async def email_login(client: AsyncClient, email: str, code: str) -> dict:
    resp = await client.post(
        "/api/v1/auth/email/login",
        json={"email": email, "code": code},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def login_new_user(client: AsyncClient, email: str) -> dict:
    code = await request_code(client, email, "login")
    return await email_login(client, email, code)


async def register_password_user(
    client: AsyncClient, email: str, password: str
) -> dict:
    code = await request_code(client, email, "signup")
    resp = await client.post(
        "/api/v1/auth/password/register",
        json={"email": email, "code": code, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()
