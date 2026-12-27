from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.timeutil import today_utc, utcnow_iso

ENTITLEMENT_COLUMNS = {
    "inspiration": ("inspiration_free_remaining", "inspiration_free_total"),
    "inner_thought": ("inner_thought_free_remaining", "inner_thought_free_total"),
    "regenerate": ("regenerate_free_remaining", "regenerate_free_total"),
    "memory_reel": ("memory_reel_free_remaining", "memory_reel_free_total"),
}


@dataclass
class BillingResult:
    billing_mode: str  # free|gems
    charged_gems: int
    entitlement_kind: str | None
    free_remaining: int
    free_total: int
    balance: int
    idempotency_key: str


async def ensure_entitlements_current(
    session: AsyncSession, user_id: int
) -> dict[str, Any]:
    row = (
        await session.execute(
            text("SELECT * FROM user_free_entitlements WHERE user_id=:uid"),
            {"uid": user_id},
        )
    ).mappings().one()
    row = dict(row)
    today = today_utc()
    if row["reset_day"] != today:
        await session.execute(
            text(
                "UPDATE user_free_entitlements SET "
                "inspiration_free_remaining = inspiration_free_total, "
                "inner_thought_free_remaining = inner_thought_free_total, "
                "memory_reel_free_remaining = memory_reel_free_total, "
                "regenerate_free_remaining = regenerate_free_total, "
                "reset_day = :day, updated_at = :now WHERE user_id = :uid"
            ),
            {"day": today, "now": utcnow_iso(), "uid": user_id},
        )
        row = {
            **row,
            "inspiration_free_remaining": row["inspiration_free_total"],
            "inner_thought_free_remaining": row["inner_thought_free_total"],
            "memory_reel_free_remaining": row["memory_reel_free_total"],
            "regenerate_free_remaining": row["regenerate_free_total"],
            "reset_day": today,
        }
    return row


async def get_wallet(session: AsyncSession, user_id: int) -> dict[str, int]:
    row = (
        await session.execute(
            text("SELECT red_gems, blue_gems FROM wallets WHERE user_id=:uid"),
            {"uid": user_id},
        )
    ).mappings().one()
    red = int(row["red_gems"])
    return {"gems": red, "redGems": red, "blueGems": int(row["blue_gems"])}


async def charge_gems(
    session: AsyncSession,
    *,
    user_id: int,
    amount: int,
    reason: str,
    idempotency_key: str,
    ref_type: str | None = None,
    ref_id: str | None = None,
) -> int:
    if amount <= 0:
        return (await get_wallet(session, user_id))["gems"]
    existing = (
        await session.execute(
            text("SELECT id FROM gem_ledger WHERE idempotency_key=:key"),
            {"key": idempotency_key},
        )
    ).first()
    if existing:
        return (await get_wallet(session, user_id))["gems"]

    row = (
        await session.execute(
            text("SELECT red_gems FROM wallets WHERE user_id=:uid"), {"uid": user_id}
        )
    ).mappings().one()
    balance = int(row["red_gems"])
    if balance < amount:
        raise AppError(
            402,
            "insufficient_gems",
            "Not enough gems",
            data={"required": amount, "balance": balance},
        )
    new_balance = balance - amount
    await session.execute(
        text(
            "UPDATE wallets SET red_gems = :balance, updated_at = :now WHERE user_id=:uid"
        ),
        {"balance": new_balance, "now": utcnow_iso(), "uid": user_id},
    )
    await session.execute(
        text(
            "INSERT INTO gem_ledger ("
            "user_id, currency, delta, reason, ref_type, ref_id, idempotency_key, created_at"
            ") VALUES (:uid, 'red', :delta, :reason, :ref_type, :ref_id, :key, :now)"
        ),
        {
            "uid": user_id,
            "delta": -amount,
            "reason": reason,
            "ref_type": ref_type,
            "ref_id": ref_id,
            "key": idempotency_key,
            "now": utcnow_iso(),
        },
    )
    return new_balance


async def refund_gems(
    session: AsyncSession,
    *,
    user_id: int,
    amount: int,
    reason: str,
    idempotency_key: str,
    ref_type: str | None = None,
    ref_id: str | None = None,
) -> int:
    if amount <= 0:
        return (await get_wallet(session, user_id))["gems"]
    existing = (
        await session.execute(
            text("SELECT id FROM gem_ledger WHERE idempotency_key=:key"),
            {"key": idempotency_key},
        )
    ).first()
    if existing:
        return (await get_wallet(session, user_id))["gems"]
    await session.execute(
        text(
            "UPDATE wallets SET red_gems = red_gems + :amount, updated_at = :now "
            "WHERE user_id=:uid"
        ),
        {"amount": amount, "now": utcnow_iso(), "uid": user_id},
    )
    await session.execute(
        text(
            "INSERT INTO gem_ledger ("
            "user_id, currency, delta, reason, ref_type, ref_id, idempotency_key, created_at"
            ") VALUES (:uid, 'red', :delta, :reason, :ref_type, :ref_id, :key, :now)"
        ),
        {
            "uid": user_id,
            "delta": amount,
            "reason": reason,
            "ref_type": ref_type,
            "ref_id": ref_id,
            "key": idempotency_key,
            "now": utcnow_iso(),
        },
    )
    return (await get_wallet(session, user_id))["gems"]


async def consume_entitlement_or_charge(
    session: AsyncSession,
    *,
    user_id: int,
    entitlement_kind: str,
    cost_gems: int,
    reason: str,
    idempotency_key: str,
    ref_type: str | None = None,
    ref_id: str | None = None,
) -> BillingResult:
    remaining_col, total_col = ENTITLEMENT_COLUMNS[entitlement_kind]
    ent = await ensure_entitlements_current(session, user_id)
    remaining = int(ent[remaining_col])
    total = int(ent[total_col])
    if remaining > 0:
        new_remaining = remaining - 1
        await session.execute(
            text(
                f"UPDATE user_free_entitlements SET {remaining_col}=:rem, updated_at=:now "
                "WHERE user_id=:uid"
            ),
            {"rem": new_remaining, "now": utcnow_iso(), "uid": user_id},
        )
        balance = (await get_wallet(session, user_id))["gems"]
        return BillingResult(
            billing_mode="free",
            charged_gems=0,
            entitlement_kind=entitlement_kind,
            free_remaining=new_remaining,
            free_total=total,
            balance=balance,
            idempotency_key=idempotency_key,
        )
    balance = await charge_gems(
        session,
        user_id=user_id,
        amount=cost_gems,
        reason=reason,
        idempotency_key=idempotency_key,
        ref_type=ref_type,
        ref_id=ref_id,
    )
    return BillingResult(
        billing_mode="gems",
        charged_gems=cost_gems,
        entitlement_kind=entitlement_kind,
        free_remaining=0,
        free_total=total,
        balance=balance,
        idempotency_key=idempotency_key,
    )


async def refund_billing(
    session: AsyncSession, user_id: int, billing: BillingResult
) -> BillingResult:
    if billing.billing_mode == "gems" and billing.charged_gems > 0:
        balance = await refund_gems(
            session,
            user_id=user_id,
            amount=billing.charged_gems,
            reason="refund",
            idempotency_key=f"{billing.idempotency_key}:refund",
        )
        return BillingResult(
            **{**billing.__dict__, "billing_mode": "gems", "charged_gems": 0, "balance": balance}
        )
    if billing.billing_mode == "free" and billing.entitlement_kind:
        remaining_col, total_col = ENTITLEMENT_COLUMNS[billing.entitlement_kind]
        ent = await ensure_entitlements_current(session, user_id)
        current = int(ent[remaining_col])
        total = int(ent[total_col])
        restored = min(total, current + 1)
        await session.execute(
            text(
                f"UPDATE user_free_entitlements SET {remaining_col}=:rem, updated_at=:now "
                "WHERE user_id=:uid"
            ),
            {"rem": restored, "now": utcnow_iso(), "uid": user_id},
        )
        balance = (await get_wallet(session, user_id))["gems"]
        return BillingResult(
            **{
                **billing.__dict__,
                "free_remaining": restored,
                "free_total": total,
                "balance": balance,
            }
        )
    return billing
