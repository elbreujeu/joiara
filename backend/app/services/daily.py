from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.request_info import RequestInfo
from app.core.timeutil import iso_after, today_utc, utcnow_iso
from app.db.database import Database
from app.repositories.config import get_config_value
from app.services.audit import record_audit_event
from app.services.config_defaults import COMMON_CONFIG_DEFAULTS

CHECKIN_REWARDS = [10, 10, 15, 15, 20, 25, 50]
BLUE_EXPIRE_DAYS = 30

DEFAULT_TASKS = [
    {
        "task_id": "daily_rounds",
        "metric": "round",
        "target": 5,
        "reward_sapphire": 10,
        "jump_target": "home",
    },
    {
        "task_id": "daily_gift_open",
        "metric": "gift_open",
        "target": 1,
        "reward_sapphire": 5,
        "jump_target": "home",
    },
    {
        "task_id": "daily_level_up",
        "metric": "level_up",
        "target": 1,
        "reward_sapphire": 10,
        "jump_target": "home",
    },
    {
        "task_id": "daily_purchase",
        "metric": "purchase",
        "target": 1,
        "reward_sapphire": 20,
        "jump_target": "store",
    },
]


async def _common_config(session: AsyncSession) -> dict[str, Any]:
    cfg = await get_config_value(session, "common_config")
    merged = dict(COMMON_CONFIG_DEFAULTS)
    if cfg:
        merged.update(cfg)
    return merged


async def _membership_tier(session: AsyncSession, user_id: int) -> str:
    row = (
        await session.execute(
            text("SELECT tier FROM memberships WHERE user_id=:uid"), {"uid": user_id}
        )
    ).first()
    return str(row[0]) if row and row[0] else "none"


async def _checkin_multiplier(
    session: AsyncSession, settings: Settings, user_id: int
) -> float:
    tier = await _membership_tier(session, user_id)
    cfg = await _common_config(session)
    benefits = cfg.get("membershipBenefits") or {}
    if tier in {"plus", "ultra"} and isinstance(benefits.get(tier), dict):
        try:
            return max(1.0, float(str(benefits[tier].get("checkinRewardMultiplier", 1))))
        except (TypeError, ValueError):
            pass
    return 1.0


def _wallet_balances(wallet_row: dict[str, Any]) -> dict[str, int]:
    red = int(wallet_row["red_gems"])
    return {"gems": red, "redGems": red, "blueGems": int(wallet_row["blue_gems"])}


async def _get_wallet_row(session: AsyncSession, user_id: int) -> dict[str, Any]:
    row = (
        await session.execute(
            text("SELECT * FROM wallets WHERE user_id=:uid"), {"uid": user_id}
        )
    ).mappings().one()
    return dict(row)


async def _get_state_row(session: AsyncSession, user_id: int) -> dict[str, Any]:
    row = (
        await session.execute(
            text("SELECT * FROM daily_checkin_state WHERE user_id=:uid"), {"uid": user_id}
        )
    ).mappings().first()
    if row:
        return dict(row)
    now = utcnow_iso()
    await session.execute(
        text(
            "INSERT OR IGNORE INTO daily_checkin_state "
            "(user_id, current_day, cycle_start, updated_at) VALUES (:uid, 0, :day, :now)"
        ),
        {"uid": user_id, "day": today_utc(), "now": now},
    )
    row = (
        await session.execute(
            text("SELECT * FROM daily_checkin_state WHERE user_id=:uid"), {"uid": user_id}
        )
    ).mappings().one()
    return dict(row)


async def build_daily_checkin(
    session: AsyncSession, settings: Settings, user_id: int
) -> dict[str, Any]:
    row = await _get_state_row(session, user_id)
    today = today_utc()
    current_day = int(row.get("current_day") or 0)
    if current_day > 7:
        current_day = 7
    today_claimed = row.get("last_claim_day") == today
    multiplier = await _checkin_multiplier(session, settings, user_id)
    rewards = [
        {
            "day": day,
            "amount": round(amount * multiplier),
            "claimed": day <= current_day,
        }
        for day, amount in enumerate(CHECKIN_REWARDS, start=1)
    ]
    next_day = current_day + 1 if current_day < 7 else 1
    next_base = CHECKIN_REWARDS[next_day - 1]
    return {
        "todayClaimed": today_claimed,
        "canClaim": not today_claimed,
        "currentDay": current_day,
        "nextClaimDay": next_day,
        "autoShow": True,
        "nextReward": round(next_base * multiplier),
        "rewardMultiplier": multiplier,
        "blueExpireDays": BLUE_EXPIRE_DAYS,
        "serverUtcDay": today,
        "rewards": rewards,
    }


async def claim_daily_checkin(
    session: AsyncSession,
    database: Database,
    settings: Settings,
    info: RequestInfo,
    *,
    user_id: int,
) -> dict[str, Any]:
    row = await _get_state_row(session, user_id)
    today = today_utc()
    if row.get("last_claim_day") == today:
        raise AppError(409, "already_claimed", "You already checked in today")
    current_day = int(row.get("current_day") or 0)
    cycle_start = row.get("cycle_start")
    if current_day >= 7:
        current_day = 0
        cycle_start = today
    day = current_day + 1
    multiplier = await _checkin_multiplier(session, settings, user_id)
    reward = round(CHECKIN_REWARDS[day - 1] * multiplier)
    now = utcnow_iso()
    await session.execute(
        text(
            "UPDATE daily_checkin_state SET current_day=:day, last_claim_day=:today, "
            "cycle_start=:cycle, updated_at=:now WHERE user_id=:uid"
        ),
        {
            "day": day,
            "today": today,
            "cycle": cycle_start or today,
            "now": now,
            "uid": user_id,
        },
    )
    if reward > 0:
        await session.execute(
            text(
                "UPDATE wallets SET blue_gems = blue_gems + :reward, updated_at=:now "
                "WHERE user_id=:uid"
            ),
            {"reward": reward, "now": now, "uid": user_id},
        )
        await session.execute(
            text(
                "INSERT OR IGNORE INTO gem_ledger ("
                "user_id, currency, delta, reason, ref_type, ref_id, idempotency_key, expires_at, created_at"
                ") VALUES (:uid, 'blue', :delta, 'daily_checkin', 'checkin', :ref, :key, :expires, :now)"
            ),
            {
                "uid": user_id,
                "delta": reward,
                "ref": str(day),
                "key": f"checkin:{user_id}:{today}",
                "expires": iso_after(days=BLUE_EXPIRE_DAYS),
                "now": now,
            },
        )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="checkin_claimed",
        user_id=user_id,
        metadata={"day": day, "reward": reward, "serverUtcDay": today},
    )
    wallet = await _get_wallet_row(session, user_id)
    snapshot = await build_daily_checkin(session, settings, user_id)
    return {
        "success": True,
        "dailyCheckin": snapshot,
        **_wallet_balances(wallet),
    }


# --- Daily tasks -------------------------------------------------------
def _insert_task_sql() -> str:
    return (
        "INSERT OR IGNORE INTO daily_tasks ("
        "user_id, task_id, day, metric, progress, target, reward_sapphire, status, jump_target"
        ") VALUES ("
        ":uid, :task_id, :day, :metric, 0, :target, :reward, 'to_finish', :jump)"
    )


async def ensure_daily_tasks(
    session: AsyncSession, user_id: int, day: str | None = None
) -> list[dict[str, Any]]:
    day = day or today_utc()
    for task in DEFAULT_TASKS:
        await session.execute(
            text(_insert_task_sql()),
            {
                "uid": user_id,
                "task_id": task["task_id"],
                "day": day,
                "metric": task["metric"],
                "target": task["target"],
                "reward": task["reward_sapphire"],
                "jump": task["jump_target"],
            },
        )
    rows = (
        await session.execute(
            text(
                "SELECT * FROM daily_tasks WHERE user_id=:uid AND day=:day ORDER BY task_id"
            ),
            {"uid": user_id, "day": day},
        )
    ).mappings().all()
    return [dict(r) for r in rows]


def _serialize_tasks(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tasks = [
        {
            "taskId": r["task_id"],
            "metric": r["metric"],
            "progress": int(r["progress"]),
            "target": int(r["target"]),
            "rewardSapphire": int(r["reward_sapphire"]),
            "status": r["status"],
            "jumpTarget": r["jump_target"],
        }
        for r in rows
    ]
    return {"redDot": any(t["status"] == "claim" for t in tasks), "tasks": tasks}


async def build_daily_tasks(session: AsyncSession, user_id: int) -> dict[str, Any]:
    rows = await ensure_daily_tasks(session, user_id)
    return _serialize_tasks(rows)


async def bump_task_progress(
    session: AsyncSession, user_id: int, metric: str, amount: int = 1
) -> None:
    if amount <= 0:
        return
    day = today_utc()
    rows = await ensure_daily_tasks(session, user_id, day)
    for row in rows:
        if row["metric"] != metric or row["status"] == "finished":
            continue
        target = int(row["target"])
        new_progress = min(target, int(row["progress"]) + amount)
        new_status = "claim" if new_progress >= target else row["status"]
        if new_progress == int(row["progress"]) and new_status == row["status"]:
            continue
        await session.execute(
            text(
                "UPDATE daily_tasks SET progress=:p, status=:s "
                "WHERE user_id=:uid AND task_id=:tid AND day=:day"
            ),
            {
                "p": new_progress,
                "s": new_status,
                "uid": user_id,
                "tid": row["task_id"],
                "day": day,
            },
        )


async def claim_daily_task(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    task_id: str,
) -> dict[str, Any]:
    day = today_utc()
    rows = await ensure_daily_tasks(session, user_id, day)
    row = next((r for r in rows if r["task_id"] == task_id), None)
    if not row:
        raise AppError(404, "task_not_found", "Task not found")
    if row["status"] == "finished":
        raise AppError(409, "already_claimed", "This task reward was already claimed")
    if int(row["progress"]) < int(row["target"]):
        raise AppError(400, "task_not_complete", "This task is not complete yet")
    now = utcnow_iso()
    reward = int(row["reward_sapphire"])
    await session.execute(
        text(
            "UPDATE daily_tasks SET status='finished' "
            "WHERE user_id=:uid AND task_id=:tid AND day=:day"
        ),
        {"uid": user_id, "tid": task_id, "day": day},
    )
    if reward > 0:
        await session.execute(
            text(
                "UPDATE wallets SET blue_gems = blue_gems + :reward, updated_at=:now "
                "WHERE user_id=:uid"
            ),
            {"reward": reward, "now": now, "uid": user_id},
        )
        await session.execute(
            text(
                "INSERT OR IGNORE INTO gem_ledger ("
                "user_id, currency, delta, reason, ref_type, ref_id, idempotency_key, expires_at, created_at"
                ") VALUES (:uid, 'blue', :delta, 'daily_task', 'task', :ref, :key, :expires, :now)"
            ),
            {
                "uid": user_id,
                "delta": reward,
                "ref": task_id,
                "key": f"task:{user_id}:{day}:{task_id}:blue",
                "expires": iso_after(days=BLUE_EXPIRE_DAYS),
                "now": now,
            },
        )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="task_claimed",
        user_id=user_id,
        metadata={"taskId": task_id, "rewardSapphire": reward},
    )
    return {
        "taskId": task_id,
        "status": "finished",
        "granted": True,
        "rewardSapphire": reward,
        "blueExpireDays": BLUE_EXPIRE_DAYS,
    }


async def build_user_config(session: AsyncSession) -> dict[str, Any]:
    del session
    return {"dailyCheckin": {"enabled": True}}
