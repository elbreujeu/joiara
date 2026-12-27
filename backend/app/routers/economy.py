from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.deps import (
    AuthContext,
    get_app_settings,
    get_current_auth,
    get_db,
    get_database,
    get_request_info,
)
from app.db.database import Database
from app.schemas.economy import OrderCreateIn
from app.services import daily as daily_service
from app.services import payments as payments_service

router = APIRouter(tags=["economy"])
webhook_router = APIRouter(tags=["webhooks"])


# --- Daily / wallet ----------------------------------------------------
@router.get("/me/config")
async def user_config(
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await daily_service.build_user_config(session)


@router.post("/me/checkin/claim")
async def claim_checkin(
    request: Request,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await daily_service.claim_daily_checkin(
        session,
        database,
        settings,
        get_request_info(request),
        user_id=auth.user_id,
    )


@router.post("/me/tasks/{task_id}/claim")
async def claim_task(
    request: Request,
    task_id: str,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
) -> dict:
    return await daily_service.claim_daily_task(
        session,
        database,
        get_request_info(request),
        user_id=auth.user_id,
        task_id=task_id,
    )


@router.get("/wallet/ledger")
async def wallet_ledger(
    limit: int = Query(default=50, ge=1, le=100),
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await payments_service.list_ledger(session, user_id=auth.user_id, limit=limit)


# --- Catalog / orders --------------------------------------------------
@router.get("/payment/products")
async def payment_products(
    countryCode: str | None = None,
    _auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    del countryCode
    return await payments_service.list_gem_products(session)


@router.get("/payment/subscription/products")
async def subscription_products(
    countryCode: str | None = None,
    bundleId: str | None = None,
    _auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    del countryCode, bundleId
    return await payments_service.list_subscription_products(session)


@router.post("/payment/orders")
async def create_payment_order(
    request: Request,
    body: OrderCreateIn,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await payments_service.create_order(
        session,
        database,
        settings,
        get_request_info(request),
        user_id=auth.user_id,
        product_id=body.productId,
        client_request_id=body.clientRequestId,
        return_url=body.returnUrl,
        fail_url=body.failUrl,
        country_code=body.countryCode,
    )


@router.get("/payment/orders/{order_id}")
async def get_payment_order(
    order_id: str,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
) -> dict:
    return await payments_service.get_order(
        session, user_id=auth.user_id, order_id=order_id
    )


@router.post("/payment/orders/{order_id}/mock-complete")
async def mock_complete_order(
    request: Request,
    order_id: str,
    auth: AuthContext = Depends(get_current_auth),
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await payments_service.mock_complete_order(
        session,
        database,
        settings,
        get_request_info(request),
        user_id=auth.user_id,
        order_id=order_id,
    )


@webhook_router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    session: AsyncSession = Depends(get_db),
    database: Database = Depends(get_database),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    payload = await request.body()
    signature = request.headers.get("stripe-signature", "")
    return await payments_service.handle_stripe_webhook(
        session,
        database,
        settings,
        payload=payload,
        signature_header=signature,
    )
