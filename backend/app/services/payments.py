from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.request_info import RequestInfo
from app.core.timeutil import iso_after, utcnow_iso
from app.db.database import Database
from app.services import daily
from app.services.audit import record_audit_event

STRIPE_API = "https://api.stripe.com/v1/checkout/sessions"
CURRENCY_SYMBOLS = {"usd": "$", "eur": "€", "gbp": "£"}


def _validation(fields: dict[str, str]) -> AppError:
    return AppError(422, "validation_error", "Invalid request", fields=fields)


def _price_display(cents: int, currency: str) -> str:
    symbol = CURRENCY_SYMBOLS.get(currency.lower(), "$")
    return f"{symbol}{cents / 100:.2f}"


def _product_row(row: dict[str, Any]) -> dict[str, Any]:
    try:
        meta = json.loads(row.get("metadata_json") or "{}")
    except (ValueError, TypeError):
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    return {**row, "_meta": meta}


def serialize_gem_product(row: dict[str, Any]) -> dict[str, Any]:
    row = _product_row(row)
    base = int(row["base_gems"])
    bonus = int(row["bonus_gems"])
    total = base + bonus
    price = int(row["price_cents"])
    original = row.get("original_price_cents")
    discount = 0
    if original and int(original) > price:
        discount = round((int(original) - price) / int(original) * 100)
    currency = row["currency"]
    return {
        "productId": row["id"],
        "kind": "gems",
        "name": row["name"],
        "title": row["title"] or row["name"],
        "description": row["description"],
        "imageUrl": row["image_url"],
        "baseGems": base,
        "bonusGems": bonus,
        "totalGems": total,
        "gemsAmount": base,
        "priceCents": price,
        "priceUsd": f"{price / 100:.2f}",
        "priceDisplay": _price_display(price, currency),
        "originalPriceCents": int(original) if original else price,
        "originalPriceMicro": (int(original) if original else price) * 10000,
        "priceMicro": price * 10000,
        "currency": currency,
        "currencySymbol": CURRENCY_SYMBOLS.get(currency.lower(), "$"),
        "discountPercent": discount,
        "isFirstPurchaseOffer": False,
        "isBestValue": bool(row["_meta"].get("isBestValue", False)),
        "sort": int(row["sort"]),
        "platformProductId": row["platform_product_id"],
    }


def serialize_subscription_product(row: dict[str, Any]) -> dict[str, Any]:
    row = _product_row(row)
    price = int(row["price_cents"])
    original = row.get("original_price_cents")
    discount = 0
    if original and int(original) > price:
        discount = round((int(original) - price) / int(original) * 100)
    currency = row["currency"]
    return {
        "productId": row["id"],
        "kind": "subscription",
        "name": row["name"],
        "title": row["title"] or row["name"],
        "description": row["description"],
        "tier": row["tier"],
        "billingCycle": row["billing_cycle"],
        "monthlyGemAmount": int(row["monthly_gem_amount"]),
        "priceCents": price,
        "priceUsd": f"{price / 100:.2f}",
        "priceDisplay": _price_display(price, currency),
        "originalPriceCents": int(original) if original else price,
        "discountPercent": discount,
        "currency": currency,
        "currencySymbol": CURRENCY_SYMBOLS.get(currency.lower(), "$"),
        "platformProductId": row["platform_product_id"],
        "sort": int(row["sort"]),
    }


async def list_gem_products(session: AsyncSession) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM products WHERE kind='gems' AND active=1 ORDER BY sort ASC, id ASC"
            )
        )
    ).mappings().all()
    items = [serialize_gem_product(dict(r)) for r in rows]
    discount = max([i["discountPercent"] for i in items], default=0)
    return {"items": items, "discountPercent": discount}


async def list_subscription_products(session: AsyncSession) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM products WHERE kind='subscription' AND active=1 "
                "ORDER BY sort ASC, id ASC"
            )
        )
    ).mappings().all()
    return {"items": [serialize_subscription_product(dict(r)) for r in rows]}


async def _get_product(session: AsyncSession, product_id: str) -> dict[str, Any]:
    row = (
        await session.execute(
            text("SELECT * FROM products WHERE id=:id AND active=1"), {"id": product_id}
        )
    ).mappings().first()
    if not row:
        raise AppError(404, "product_not_found", "Product not found")
    return dict(row)


async def _get_order_row(session: AsyncSession, order_id: str) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM payment_orders WHERE id=:id"), {"id": order_id}
        )
    ).mappings().first()
    return dict(row) if row else None


def serialize_order(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "orderId": row["id"],
        "productId": row["product_id"],
        "kind": row["kind"],
        "status": row["status"],
        "orderStatus": row["order_status"],
        "payChannel": row["pay_channel"],
        "amountCents": int(row["amount_cents"]),
        "currency": row["currency"],
        "priceDisplay": _price_display(int(row["amount_cents"]), row["currency"]),
        "checkoutUrl": row["checkout_url"],
        "isMock": row["pay_channel"] == "mock",
        "createdAt": row["created_at"],
        "paidAt": row["paid_at"],
        "clientRequestId": row["client_request_id"],
    }


def _normalize_return_url(settings: Settings, url: str | None, order_id: str, kind: str, status: str) -> str:
    default_path = "/my/paywall" if kind == "gems" else "/my/membership"
    raw = (url or "").strip()
    if not raw:
        raw = f"{settings.frontend_url_clean}{default_path}"
    if raw.startswith("/"):
        raw = f"{settings.frontend_url_clean}{raw}"
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise _validation({"returnUrl": "Invalid return URL"})
    if settings.is_production and parsed.hostname not in {
        urlparse(settings.frontend_url_clean).hostname,
        urlparse(settings.public_base_url_clean).hostname,
    }:
        raise _validation({"returnUrl": "Return URL origin is not allowed"})
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    params["orderId"] = order_id
    params["status"] = status
    return urlunparse(parsed._replace(query=urlencode(params)))


async def _create_stripe_session(
    settings: Settings,
    *,
    order_id: str,
    user_id: int,
    product: dict[str, Any],
    success_url: str,
    cancel_url: str,
) -> tuple[str, str]:
    kind = product["kind"]
    mode = "payment" if kind == "gems" else "subscription"
    data: dict[str, str] = {
        "mode": mode,
        "success_url": success_url,
        "cancel_url": cancel_url,
        "client_reference_id": order_id,
        "metadata[orderId]": order_id,
        "metadata[userId]": str(user_id),
        "metadata[productId]": product["id"],
        "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": product["currency"],
        "line_items[0][price_data][product_data][name]": product["title"] or product["name"],
        "line_items[0][price_data][unit_amount]": str(product["price_cents"]),
    }
    if kind == "subscription":
        interval = "year" if product["billing_cycle"] == "yearly" else "month"
        data["line_items[0][price_data][recurring][interval]"] = interval
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.post(
                STRIPE_API,
                headers={
                    "Authorization": f"Bearer {settings.stripe_secret_key}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data=data,
            )
    except httpx.HTTPError:
        raise AppError(502, "payment_provider_error", "Could not reach payment provider")
    if resp.status_code != 200:
        raise AppError(502, "payment_provider_error", "Could not create checkout session")
    body = resp.json()
    session_id = str(body.get("id") or "")
    checkout_url = str(body.get("url") or "")
    if not session_id or not checkout_url:
        raise AppError(502, "payment_provider_error", "Payment provider returned an invalid session")
    return session_id, checkout_url


async def create_order(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    user_id: int,
    product_id: str,
    client_request_id: str,
    return_url: str | None,
    fail_url: str | None,
    country_code: str | None,
) -> dict[str, Any]:
    req_id = client_request_id.strip()
    if not req_id or len(req_id) > 128:
        raise _validation({"clientRequestId": "clientRequestId is required"})
    product = await _get_product(session, product_id.strip())
    existing = (
        await session.execute(
            text(
                "SELECT * FROM payment_orders WHERE user_id=:uid AND client_request_id=:req"
            ),
            {"uid": user_id, "req": req_id},
        )
    ).mappings().first()
    if existing:
        return serialize_order(dict(existing))

    order_id = f"ord_{uuid.uuid4().hex[:20]}"
    now = utcnow_iso()
    kind = product["kind"]
    stripe_enabled = bool(settings.stripe_secret_key)
    pay_channel = "stripe" if stripe_enabled else "mock"
    success_url = _normalize_return_url(settings, return_url, order_id, kind, "success")
    cancel_url = _normalize_return_url(settings, fail_url or return_url, order_id, kind, "fail")
    checkout_url = ""
    external_id = None

    await session.execute(
        text(
            "INSERT INTO payment_orders ("
            "id, user_id, product_id, kind, client_request_id, country_code, amount_cents, "
            "currency, status, order_status, pay_channel, checkout_url, return_url, fail_url, "
            "created_at, updated_at"
            ") VALUES ("
            ":id, :uid, :pid, :kind, :req, :country, :amount, :currency, 'pending', 'pending', "
            ":channel, '', :return_url, :fail_url, :now, :now)"
        ),
        {
            "id": order_id,
            "uid": user_id,
            "pid": product["id"],
            "kind": kind,
            "req": req_id,
            "country": (country_code or "").strip()[:8],
            "amount": int(product["price_cents"]),
            "currency": product["currency"],
            "channel": pay_channel,
            "return_url": success_url,
            "fail_url": cancel_url,
            "now": now,
        },
    )
    if stripe_enabled:
        try:
            external_id, checkout_url = await _create_stripe_session(
                settings,
                order_id=order_id,
                user_id=user_id,
                product=product,
                success_url=success_url,
                cancel_url=cancel_url,
            )
        except AppError:
            await session.execute(
                text(
                    "UPDATE payment_orders SET status='failed', order_status='failed', "
                    "updated_at=:now WHERE id=:id"
                ),
                {"now": utcnow_iso(), "id": order_id},
            )
            await session.commit()
            await record_audit_event(
                database,
                info=info,
                event_type="payment_failed",
                user_id=user_id,
                status_code=502,
                metadata={"orderId": order_id, "productId": product["id"], "reason": "provider_error"},
            )
            raise
        await session.execute(
            text(
                "UPDATE payment_orders SET external_order_id=:ext, checkout_url=:url, "
                "updated_at=:now WHERE id=:id"
            ),
            {"ext": external_id, "url": checkout_url, "now": utcnow_iso(), "id": order_id},
        )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="payment_order_created",
        user_id=user_id,
        metadata={
            "orderId": order_id,
            "productId": product["id"],
            "kind": kind,
            "payChannel": pay_channel,
            "amountCents": int(product["price_cents"]),
        },
    )
    row = await _get_order_row(session, order_id)
    assert row is not None
    return serialize_order(row)


async def get_order(
    session: AsyncSession, *, user_id: int, order_id: str
) -> dict[str, Any]:
    row = await _get_order_row(session, order_id)
    if not row or int(row["user_id"]) != user_id:
        raise AppError(404, "order_not_found", "Order not found")
    return serialize_order(row)


async def deliver_order(
    session: AsyncSession,
    database: Database,
    info: RequestInfo | None,
    *,
    order: dict[str, Any],
    event_note: str = "",
) -> dict[str, Any]:
    if order["status"] == "delivered":
        return order
    product = await _get_product(session, order["product_id"])
    user_id = int(order["user_id"])
    now = utcnow_iso()
    order_id = order["id"]
    if order["kind"] == "gems":
        total = int(product["base_gems"]) + int(product["bonus_gems"])
        if total > 0:
            already = (
                await session.execute(
                    text("SELECT id FROM gem_ledger WHERE idempotency_key=:key"),
                    {"key": f"order:{order_id}:gems"},
                )
            ).first()
            if not already:
                await session.execute(
                    text(
                        "UPDATE wallets SET red_gems = red_gems + :amount, updated_at=:now "
                        "WHERE user_id=:uid"
                    ),
                    {"amount": total, "now": now, "uid": user_id},
                )
                await session.execute(
                    text(
                        "INSERT INTO gem_ledger ("
                        "user_id, currency, delta, reason, ref_type, ref_id, idempotency_key, created_at"
                        ") VALUES (:uid, 'red', :delta, 'payment_purchase', 'payment_order', :ref, :key, :now)"
                    ),
                    {
                        "uid": user_id,
                        "delta": total,
                        "ref": order_id,
                        "key": f"order:{order_id}:gems",
                        "now": now,
                    },
                )
    elif order["kind"] == "subscription":
        tier = product["tier"] or "plus"
        cycle = product["billing_cycle"] or "monthly"
        period_seconds = 365 * 24 * 3600 if cycle == "yearly" else 30 * 24 * 3600
        expire_time = int(time.time()) + period_seconds
        current = (
            await session.execute(
                text("SELECT tier, billing_cycle FROM memberships WHERE user_id=:uid"),
                {"uid": user_id},
            )
        ).mappings().first()
        await session.execute(
            text(
                "UPDATE memberships SET tier=:tier, provider=:provider, billing_cycle=:cycle, "
                "expire_time=:expire, auto_renew=1, last_tier=:last_tier, "
                "last_billing_cycle=:last_cycle, updated_at=:now WHERE user_id=:uid"
            ),
            {
                "tier": tier,
                "provider": order["pay_channel"],
                "cycle": cycle,
                "expire": expire_time,
                "last_tier": current["tier"] if current else "none",
                "last_cycle": current["billing_cycle"] if current else None,
                "now": now,
                "uid": user_id,
            },
        )
        monthly = int(product["monthly_gem_amount"] or 0)
        if monthly > 0:
            already = (
                await session.execute(
                    text("SELECT id FROM gem_ledger WHERE idempotency_key=:key"),
                    {"key": f"order:{order_id}:membership_gems"},
                )
            ).first()
            if not already:
                await session.execute(
                    text(
                        "UPDATE wallets SET red_gems = red_gems + :amount, updated_at=:now "
                        "WHERE user_id=:uid"
                    ),
                    {"amount": monthly, "now": now, "uid": user_id},
                )
                await session.execute(
                    text(
                        "INSERT INTO gem_ledger ("
                        "user_id, currency, delta, reason, ref_type, ref_id, idempotency_key, created_at"
                        ") VALUES (:uid, 'red', :delta, 'membership_grant', 'payment_order', :ref, :key, :now)"
                    ),
                    {
                        "uid": user_id,
                        "delta": monthly,
                        "ref": order_id,
                        "key": f"order:{order_id}:membership_gems",
                        "now": now,
                    },
                )
    await daily.bump_task_progress(session, user_id, "purchase", 1)
    await session.execute(
        text(
            "UPDATE payment_orders SET status='delivered', order_status='delivered', "
            "paid_at=COALESCE(paid_at, :now), updated_at=:now WHERE id=:id"
        ),
        {"now": now, "id": order_id},
    )
    await session.commit()
    if info is not None:
        await record_audit_event(
            database,
            info=info,
            event_type="payment_completed",
            user_id=user_id,
            metadata={
                "orderId": order_id,
                "productId": product["id"],
                "kind": order["kind"],
                "amountCents": int(order["amount_cents"]),
                "payChannel": order["pay_channel"],
                **({"note": event_note} if event_note else {}),
            },
        )
    updated = await _get_order_row(session, order_id)
    assert updated is not None
    if updated["status"] == "delivered" and updated["paid_at"]:
        pass
    return updated


async def mock_complete_order(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    user_id: int,
    order_id: str,
) -> dict[str, Any]:
    if settings.stripe_secret_key:
        raise AppError(
            400,
            "mock_payment_unavailable",
            "Mock payments are disabled when Stripe is configured.",
        )
    row = await _get_order_row(session, order_id)
    if not row or int(row["user_id"]) != user_id:
        raise AppError(404, "order_not_found", "Order not found")
    if row["status"] in {"failed", "closed", "refunded"}:
        raise AppError(400, "order_closed", "This order can no longer be paid")
    if row["status"] != "delivered":
        row = await deliver_order(session, database, info, order=row, event_note="mock")
    return serialize_order(row)


# --- Stripe webhook ----------------------------------------------------
def verify_stripe_signature(payload: bytes, header: str, secret: str) -> bool:
    if not header or not secret:
        return False
    timestamp = ""
    signatures: list[str] = []
    for part in header.split(","):
        key, _, value = part.strip().partition("=")
        if key == "t":
            timestamp = value
        elif key == "v1":
            signatures.append(value)
    if not timestamp or not signatures:
        return False
    signed = timestamp.encode("ascii") + b"." + payload
    expected = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, sig) for sig in signatures)


async def handle_stripe_webhook(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    *,
    payload: bytes,
    signature_header: str,
) -> dict[str, Any]:
    if not settings.stripe_webhook_secret:
        raise AppError(400, "webhook_not_configured", "Stripe webhook secret is not configured")
    if not verify_stripe_signature(payload, signature_header, settings.stripe_webhook_secret):
        raise AppError(400, "invalid_signature", "Invalid webhook signature")
    try:
        event = json.loads(payload.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise AppError(400, "invalid_payload", "Invalid webhook payload")
    if not isinstance(event, dict):
        raise AppError(400, "invalid_payload", "Invalid webhook payload")
    event_id = str(event.get("id") or f"evt_{uuid.uuid4().hex}")
    now = utcnow_iso()

    existing_event = (
        await session.execute(
            text("SELECT * FROM payment_events WHERE event_id=:eid"), {"eid": event_id}
        )
    ).mappings().first()
    if existing_event:
        return {"received": True, "duplicate": True}
    await session.execute(
        text(
            "INSERT INTO payment_events (provider, event_id, payload_json, created_at) "
            "VALUES ('stripe', :eid, :payload, :now)"
        ),
        {
            "eid": event_id,
            "payload": json.dumps(event, ensure_ascii=False),
            "now": now,
        },
    )
    await session.commit()

    event_type = str(event.get("type") or "")
    obj = (event.get("data") or {}).get("object") or {}
    session_id = obj.get("id")
    metadata = obj.get("metadata") or {}
    order_id = metadata.get("orderId") if isinstance(metadata, dict) else None
    order_row = None
    if session_id:
        found = (
            await session.execute(
                text("SELECT * FROM payment_orders WHERE external_order_id=:ext"),
                {"ext": session_id},
            )
        ).mappings().first()
        if found:
            order_row = dict(found)
    if not order_row and order_id:
        order_row = await _get_order_row(session, str(order_id))
    if not order_row:
        await session.execute(
            text("UPDATE payment_events SET processed_at=:now WHERE event_id=:eid"),
            {"now": now, "eid": event_id},
        )
        await session.commit()
        return {"received": True, "processed": False, "reason": "order_not_found"}

    if event_type in {
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
    }:
        payment_status = str(obj.get("payment_status") or "paid")
        if payment_status in {"paid", "no_payment_required", "unpaid"} and (
            payment_status != "unpaid" or event_type == "checkout.session.async_payment_succeeded"
        ):
            await deliver_order(
                session,
                database,
                None,
                order=order_row,
                event_note=f"stripe:{event_type}",
            )
        else:
            await session.execute(
                text(
                    "UPDATE payment_orders SET status='paid_pending_delivery', "
                    "order_status='paid_pending_delivery', updated_at=:now WHERE id=:id"
                ),
                {"now": now, "id": order_row["id"]},
            )
            await session.commit()
    elif event_type in {"checkout.session.expired", "checkout.session.failed"}:
        await session.execute(
            text(
                "UPDATE payment_orders SET status='closed', order_status='closed', "
                "updated_at=:now WHERE id=:id AND status NOT IN ('delivered')"
            ),
            {"now": now, "id": order_row["id"]},
        )
        await session.commit()

    await session.execute(
        text("UPDATE payment_events SET processed_at=:now WHERE event_id=:eid"),
        {"now": now, "eid": event_id},
    )
    await session.commit()
    return {"received": True, "processed": True}


async def list_ledger(
    session: AsyncSession, *, user_id: int, limit: int = 50
) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM gem_ledger WHERE user_id=:uid ORDER BY id DESC LIMIT :limit"
            ),
            {"uid": user_id, "limit": max(1, min(limit, 100))},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "id": r["id"],
                "currency": r["currency"],
                "delta": int(r["delta"]),
                "reason": r["reason"],
                "createdAt": r["created_at"],
                "expiresAt": r["expires_at"],
            }
            for r in rows
        ]
    }
