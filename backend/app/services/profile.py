from __future__ import annotations

import re
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.request_info import RequestInfo
from app.core.timeutil import today_utc, utcnow_iso
from app.db.database import Database
from app.repositories import sessions as sessions_repo
from app.repositories import users as users_repo
from app.services import daily as daily_service
from app.services.audit import record_audit_event
from app.services.images import save_image_upload

NAME_RE = re.compile(r"^[\w '\-]+$", re.UNICODE)
ALLOWED_GENDERS = {"male", "female", "non_binary", "other"}
SUPPORTED_LANGUAGES = ["en"]


def _validation_error(fields: dict[str, str]) -> AppError:
    return AppError(422, "validation_error", "Invalid request", fields=fields)


async def _ensure_entitlements_reset(
    session: AsyncSession, user_id: int, row: dict[str, Any]
) -> dict[str, Any]:
    today = today_utc()
    if row["reset_day"] == today:
        return row
    await session.execute(
        text(
            "UPDATE user_free_entitlements SET "
            "inspiration_free_remaining = inspiration_free_total, "
            "inner_thought_free_remaining = inner_thought_free_total, "
            "memory_reel_free_remaining = memory_reel_free_total, "
            "regenerate_free_remaining = regenerate_free_total, "
            "reset_day = :day, updated_at = :now WHERE user_id = :user_id"
        ),
        {"day": today, "now": utcnow_iso(), "user_id": user_id},
    )
    await session.commit()
    updated = (
        await session.execute(
            text("SELECT * FROM user_free_entitlements WHERE user_id = :user_id"),
            {"user_id": user_id},
        )
    ).mappings().one()
    return dict(updated)


async def build_user_snapshot(
    session: AsyncSession, settings: Settings, user_id: int
) -> dict[str, Any]:
    user = await users_repo.get_user_by_id(session, user_id)
    if not user:
        raise AppError(404, "user_not_found", "User not found")

    wallet = (
        await session.execute(
            text("SELECT * FROM wallets WHERE user_id = :uid"), {"uid": user_id}
        )
    ).mappings().one()
    membership = (
        await session.execute(
            text("SELECT * FROM memberships WHERE user_id = :uid"), {"uid": user_id}
        )
    ).mappings().first()
    prefs = (
        await session.execute(
            text("SELECT category, enabled FROM notification_preferences WHERE user_id = :uid"),
            {"uid": user_id},
        )
    ).mappings().all()
    pref_map = {row["category"]: bool(row["enabled"]) for row in prefs}
    ent = (
        await session.execute(
            text("SELECT * FROM user_free_entitlements WHERE user_id = :uid"),
            {"uid": user_id},
        )
    ).mappings().one()
    ent = await _ensure_entitlements_reset(session, user_id, dict(ent))

    membership_snapshot = {
        "tier": membership["tier"] if membership else "none",
        "provider": membership["provider"] if membership else "",
        "billingCycle": membership["billing_cycle"] if membership else "",
        "lastTier": membership["last_tier"] if membership else "",
        "lastBillingCycle": membership["last_billing_cycle"] if membership else "",
        "expireTime": int(membership["expire_time"] or 0) if membership else 0,
        "autoRenew": bool(membership["auto_renew"]) if membership else False,
        "pendingChange": None,
    }

    red_gems = int(wallet["red_gems"])
    daily_checkin = await daily_service.build_daily_checkin(session, settings, user_id)
    daily_task = await daily_service.build_daily_tasks(session, user_id)
    await session.commit()
    return {
        "uid": user["id"],
        "name": user["name"],
        "avatar": user["avatar"],
        "gender": user["gender"],
        "age": user["age"],
        "introduction": user["introduction"],
        "language": user["language"],
        "loginProvider": user["login_provider"],
        "email": user["email"],
        "profileSetupRequired": bool(user["profile_setup_required"]),
        "gems": red_gems,
        "redGems": red_gems,
        "blueGems": int(wallet["blue_gems"]),
        "dailyCheckin": daily_checkin,
        "dailyTask": daily_task,
        "freeAsset": 0,
        "freeEntitlements": {
            "inspirationFreeRemaining": int(ent["inspiration_free_remaining"]),
            "inspirationFreeTotal": int(ent["inspiration_free_total"]),
            "innerThoughtFreeRemaining": int(ent["inner_thought_free_remaining"]),
            "innerThoughtFreeTotal": int(ent["inner_thought_free_total"]),
            "memoryReelFreeRemaining": int(ent["memory_reel_free_remaining"]),
            "memoryReelFreeTotal": int(ent["memory_reel_free_total"]),
            "regenerateFreeRemaining": int(ent["regenerate_free_remaining"]),
            "regenerateFreeTotal": int(ent["regenerate_free_total"]),
        },
        "firstPurchaseOfferCountdownSeconds": 0,
        "membership": membership_snapshot,
        "pushPreferences": {
            "productUpdates": pref_map.get("product_update", False),
            "eventsPromotions": pref_map.get("event_promotion", False),
            "announcements": pref_map.get("announcements", False),
        },
        "deleted": False,
        "role": user["role"],
        "hasPassword": bool(user["password_hash"]),
        "createdAt": user["created_at"],
    }


async def update_profile(
    session: AsyncSession,
    settings: Settings,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    values: dict[str, Any],
    provided: set[str],
) -> dict[str, Any]:
    user = await users_repo.get_user_by_id(session, user_id)
    if not user:
        raise AppError(404, "user_not_found", "User not found")

    updates: dict[str, Any] = {}
    errors: dict[str, str] = {}
    metadata_fields: list[str] = []

    if "name" in provided and values.get("name") is not None:
        name = str(values["name"]).strip()
        if not name:
            errors["name"] = "Name is required"
        elif len(name) > 30:
            errors["name"] = "Name must be 30 characters or fewer"
        elif not NAME_RE.match(name):
            errors["name"] = "Name contains invalid characters"
        else:
            updates["name"] = name
            metadata_fields.append("name")

    if "gender" in provided and values.get("gender") is not None:
        gender = str(values["gender"]).strip()
        if gender and gender not in ALLOWED_GENDERS:
            errors["gender"] = "Invalid gender"
        else:
            updates["gender"] = gender
            metadata_fields.append("gender")

    if "age" in provided and values.get("age") is not None:
        age = str(values["age"]).strip()
        if age:
            if not age.isdigit() or not (18 <= int(age) <= 120) or len(age) > 3:
                errors["age"] = "Age must be a number between 18 and 120"
            else:
                updates["age"] = str(int(age))
                metadata_fields.append("age")
        else:
            updates["age"] = ""
            metadata_fields.append("age")

    if "introduction" in provided and values.get("introduction") is not None:
        intro = str(values["introduction"]).strip()
        if len(intro) > 500:
            errors["introduction"] = "Introduction must be 500 characters or fewer"
        else:
            updates["introduction"] = intro
            metadata_fields.append("introduction")

    if "avatarUrl" in provided and values.get("avatarUrl") is not None:
        avatar = str(values["avatarUrl"]).strip()
        if avatar and not (
            avatar.startswith("https://")
            or avatar.startswith("http://")
            or avatar.startswith("/uploads/")
        ):
            errors["avatarUrl"] = "Invalid avatar URL"
        elif len(avatar) > 500:
            errors["avatarUrl"] = "Avatar URL is too long"
        else:
            updates["avatar"] = avatar
            metadata_fields.append("avatar")

    if "language" in provided and values.get("language") is not None:
        language = str(values["language"]).strip()
        if language not in SUPPORTED_LANGUAGES:
            errors["language"] = "Unsupported language"
        else:
            updates["language"] = language
            metadata_fields.append("language")

    if "invitationCode" in provided and values.get("invitationCode"):
        code = str(values["invitationCode"]).strip().upper()
        if not re.match(r"^[A-Z0-9]{6}$", code):
            errors["invitationCode"] = "Invitation code must be 6 letters or digits"
        # Redemption is implemented in Phase 5; valid format is accepted silently.

    complete_setup = "completeProfileSetup" in provided and bool(
        values.get("completeProfileSetup")
    )
    if complete_setup:
        final_name = updates.get("name", user["name"])
        final_gender = updates.get("gender", user["gender"])
        final_age = updates.get("age", user["age"])
        if not final_name:
            errors["name"] = "Name is required"
        if not final_gender or final_gender not in ALLOWED_GENDERS:
            errors["gender"] = "Gender is required"
        if not final_age or not final_age.isdigit() or not (18 <= int(final_age) <= 120):
            errors["age"] = "Age must be a number between 18 and 120"
        if not errors or all(k in {"name", "gender", "age"} for k in errors):
            updates["profile_setup_required"] = 0 if not errors else user["profile_setup_required"]

    if errors:
        await record_audit_event(
            database,
            info=info,
            event_type="profile_update_rejected",
            user_id=user_id,
            status_code=422,
            metadata={"fields": sorted(errors.keys())},
        )
        raise _validation_error(errors)

    if complete_setup:
        updates["profile_setup_required"] = 0
        metadata_fields.append("completeProfileSetup")

    if updates:
        await users_repo.update_user_fields(session, user_id, updates)
        await session.commit()
        await record_audit_event(
            database,
            info=info,
            event_type="profile_updated",
            user_id=user_id,
            metadata={"fields": metadata_fields},
        )

    return await build_user_snapshot(session, settings, user_id)


async def upload_avatar(
    session: AsyncSession,
    settings: Settings,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    data: bytes,
    content_type: str | None,
) -> dict[str, str]:
    relative, url = await save_image_upload(
        settings,
        subdir=f"avatars/{user_id}",
        data=data,
        content_type=content_type,
        max_dimension=1024,
    )
    await record_audit_event(
        database,
        info=info,
        event_type="avatar_uploaded",
        user_id=user_id,
        metadata={"path": relative, "bytes": len(data)},
    )
    return {"imageUrl": url}


async def delete_account(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user: dict[str, Any],
) -> None:
    email = user["email"]
    provider = user["login_provider"]
    await sessions_repo.revoke_all_user_sessions(session, user["id"])
    await users_repo.anonymize_user(session, user["id"], previous_email=email)
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="account_deleted",
        user_id=user["id"],
        metadata={"email": email, "previousProvider": provider},
    )
