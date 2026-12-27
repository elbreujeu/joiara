from __future__ import annotations

import json
import logging
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.deps import (
    get_app_settings,
    get_db,
    get_database,
    get_request_info,
)
from app.core.errors import AppError
from app.db.database import Database
from app.services import auth as auth_service
from app.services import oauth as oauth_service
from app.services.audit import record_audit_event
from app.services.oauth import OAuthIdentity

logger = logging.getLogger("joiara.oauth")
router = APIRouter(prefix="/auth/oauth", tags=["auth"])


def _frontend_redirect(settings: Settings, path: str, params: dict) -> RedirectResponse:
    clean = {k: v for k, v in params.items() if v is not None and v != ""}
    query = urlencode(clean)
    url = f"{settings.frontend_url_clean}{path}" + (f"?{query}" if query else "")
    return RedirectResponse(url, status_code=302)


@router.get("/{provider}/start")
async def oauth_start(
    provider: str,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> RedirectResponse:
    url = await oauth_service.start_oauth(session, settings, provider)
    return RedirectResponse(url, status_code=302)


@router.api_route("/{provider}/callback", methods=["GET", "POST"])
async def oauth_callback(
    request: Request,
    provider: str,
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> RedirectResponse:
    info = get_request_info(request)
    params: dict[str, str] = dict(request.query_params)
    form_user: str = ""
    if request.method == "POST":
        try:
            form = await request.form()
            for key in ("code", "state", "error", "error_description", "user"):
                value = form.get(key)
                if isinstance(value, str):
                    params[key] = value
            form_user = params.get("user", "")
        except Exception:
            pass

    async def fail(code: str, message: str, data: dict | None = None) -> RedirectResponse:
        await record_audit_event(
            database,
            info=info,
            event_type="oauth_failed",
            status_code=400,
            metadata={"provider": provider, "code": code},
        )
        redirect_params = {"oauth_error": code, "message": message}
        if data:
            redirect_params.update(data)
        return _frontend_redirect(settings, "/login", redirect_params)

    if params.get("error"):
        return await fail("access_denied", "Sign-in was cancelled")

    code = params.get("code", "")
    state = params.get("state", "")
    if not code or not state:
        return await fail("invalid_oauth_state", "Invalid sign-in response")

    try:
        state_row = await oauth_service.consume_oauth_state(session, provider, state)
        identity = await oauth_service.exchange_and_verify(
            settings, provider, state_row, code
        )
        if provider == "apple" and form_user and not identity.name:
            try:
                parsed = json.loads(form_user)
                name_obj = parsed.get("name") if isinstance(parsed, dict) else None
                if isinstance(name_obj, dict):
                    full = " ".join(
                        part
                        for part in [name_obj.get("firstName"), name_obj.get("lastName")]
                        if isinstance(part, str) and part
                    ).strip()
                    if full:
                        identity = OAuthIdentity(
                            provider=identity.provider,
                            provider_user_id=identity.provider_user_id,
                            email=identity.email,
                            name=full[:80],
                            avatar=identity.avatar,
                            email_verified=identity.email_verified,
                        )
            except (ValueError, TypeError):
                pass
        result = await oauth_service.complete_oauth_login(
            session,
            database,
            settings,
            info,
            provider=provider,
            identity=identity,
        )
    except AppError as exc:
        return await fail(exc.code, exc.message, exc.data)
    except Exception:
        logger.exception("oauth_callback_failed provider=%s", provider)
        return await fail("oauth_failed", "Could not complete sign-in")

    response = _frontend_redirect(
        settings,
        "/auth/callback",
        {
            "status": "success",
            "isNewUser": "true" if result.is_new_user else "false",
        },
    )
    auth_service.set_auth_cookies(
        response, settings, token=result.token, max_age=result.max_age
    )
    return response
