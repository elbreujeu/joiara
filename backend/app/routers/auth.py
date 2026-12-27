from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.deps import (
    AuthContext,
    get_app_settings,
    get_db,
    get_database,
    get_optional_auth,
    get_request_info,
)
from app.db.database import Database
from app.schemas.auth import (
    EmailLoginIn,
    PasswordChangeIn,
    PasswordForgotIn,
    PasswordLoginIn,
    PasswordRegisterIn,
    PasswordResetIn,
    RequestCodeIn,
)
from app.services import auth as auth_service
from app.services.profile import build_user_snapshot

router = APIRouter(prefix="/auth", tags=["auth"])


def _rate_limiter(request: Request):
    return request.app.state.rate_limiter


@router.post("/email/request-code")
async def request_code(
    request: Request,
    body: RequestCodeIn,
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await auth_service.request_email_code(
        session,
        database,
        settings,
        _rate_limiter(request),
        get_request_info(request),
        email=str(body.email),
        purpose=body.purpose,
    )


async def _login_response(
    session: AsyncSession,
    settings: Settings,
    result: auth_service.AuthResult,
) -> JSONResponse:
    user = await build_user_snapshot(session, settings, result.user_id)
    response = JSONResponse({"user": user, "isNewUser": result.is_new_user})
    auth_service.set_auth_cookies(
        response, settings, token=result.token, max_age=result.max_age
    )
    return response


@router.post("/email/login")
async def email_login(
    request: Request,
    body: EmailLoginIn,
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    result = await auth_service.email_login(
        session,
        database,
        settings,
        _rate_limiter(request),
        get_request_info(request),
        email=str(body.email),
        code=body.code,
        invitation_code=body.invitationCode,
    )
    return await _login_response(session, settings, result)


@router.post("/password/register")
async def password_register(
    request: Request,
    body: PasswordRegisterIn,
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    result = await auth_service.password_register(
        session,
        database,
        settings,
        _rate_limiter(request),
        get_request_info(request),
        email=str(body.email),
        code=body.code,
        password=body.password,
        invitation_code=body.invitationCode,
    )
    return await _login_response(session, settings, result)


@router.post("/password/login")
async def password_login(
    request: Request,
    body: PasswordLoginIn,
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    result = await auth_service.password_login(
        session,
        database,
        settings,
        _rate_limiter(request),
        get_request_info(request),
        email=str(body.email),
        password=body.password,
    )
    return await _login_response(session, settings, result)


@router.post("/password/forgot")
async def password_forgot(
    request: Request,
    body: PasswordForgotIn,
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await auth_service.password_forgot(
        session,
        database,
        settings,
        _rate_limiter(request),
        get_request_info(request),
        email=str(body.email),
    )


@router.post("/password/reset")
async def password_reset(
    request: Request,
    body: PasswordResetIn,
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    await auth_service.password_reset(
        session,
        database,
        settings,
        get_request_info(request),
        email=str(body.email),
        code=body.code,
        new_password=body.newPassword,
    )
    return {"success": True}


@router.post("/password/change")
async def password_change(
    request: Request,
    body: PasswordChangeIn,
    auth: AuthContext = Depends(get_optional_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    from app.core.errors import AppError

    if auth is None:
        raise AppError(401, "unauthorized", "Authentication required")
    await auth_service.password_change(
        session,
        database,
        get_request_info(request),
        user=auth.user,
        current_password=body.currentPassword,
        new_password=body.newPassword,
    )
    return {"success": True}


@router.post("/logout")
async def logout(
    request: Request,
    auth: AuthContext | None = Depends(get_optional_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    await auth_service.logout_session(
        session,
        database,
        get_request_info(request),
        session_row=auth.session if auth else None,
    )
    response = JSONResponse({"success": True})
    auth_service.clear_auth_cookies(response, settings)
    return response
