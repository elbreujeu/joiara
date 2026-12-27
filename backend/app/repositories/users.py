from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.timeutil import today_utc, utcnow_iso

UPDATABLE_USER_FIELDS = {
    "email",
    "password_hash",
    "name",
    "avatar",
    "gender",
    "age",
    "introduction",
    "language",
    "login_provider",
    "profile_setup_required",
    "role",
    "email_verified",
    "deleted_at",
    "invited_by",
}


async def get_user_by_email(session: AsyncSession, email: str) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM users WHERE email = :email AND deleted_at IS NULL"),
            {"email": email},
        )
    ).mappings().first()
    return dict(row) if row else None


async def get_user_by_id(session: AsyncSession, user_id: int) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM users WHERE id = :id AND deleted_at IS NULL"),
            {"id": user_id},
        )
    ).mappings().first()
    return dict(row) if row else None


async def add_identity(
    session: AsyncSession,
    *,
    user_id: int,
    provider: str,
    provider_user_id: str,
    email: str | None = None,
) -> None:
    await session.execute(
        text(
            "INSERT OR IGNORE INTO user_identities "
            "(user_id, provider, provider_user_id, email, created_at) "
            "VALUES (:user_id, :provider, :provider_user_id, :email, :created_at)"
        ),
        {
            "user_id": user_id,
            "provider": provider,
            "provider_user_id": provider_user_id,
            "email": email,
            "created_at": utcnow_iso(),
        },
    )


async def get_identity(
    session: AsyncSession, provider: str, provider_user_id: str
) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text(
                "SELECT * FROM user_identities "
                "WHERE provider = :provider AND provider_user_id = :pid"
            ),
            {"provider": provider, "pid": provider_user_id},
        )
    ).mappings().first()
    return dict(row) if row else None


async def create_user(
    session: AsyncSession,
    settings: Settings,
    *,
    email: str,
    login_provider: str = "email",
    password_hash: str | None = None,
    name: str = "",
    avatar: str = "",
    gender: str = "",
    age: str = "",
    introduction: str = "",
    language: str = "en",
    email_verified: bool = False,
    profile_setup_required: bool = True,
) -> dict[str, Any]:
    now = utcnow_iso()
    result = await session.execute(
        text(
            "INSERT INTO users ("
            "email, password_hash, name, avatar, gender, age, introduction, language, "
            "login_provider, profile_setup_required, role, email_verified, created_at, updated_at"
            ") VALUES ("
            ":email, :password_hash, :name, :avatar, :gender, :age, :introduction, :language, "
            ":login_provider, :profile_setup_required, 'user', :email_verified, :created_at, :updated_at"
            ")"
        ),
        {
            "email": email,
            "password_hash": password_hash,
            "name": name,
            "avatar": avatar,
            "gender": gender,
            "age": age,
            "introduction": introduction,
            "language": language,
            "login_provider": login_provider,
            "profile_setup_required": 1 if profile_setup_required else 0,
            "email_verified": 1 if email_verified else 0,
            "created_at": now,
            "updated_at": now,
        },
    )
    user_id = int(result.lastrowid or 0)

    if login_provider == "email":
        await add_identity(
            session,
            user_id=user_id,
            provider="email",
            provider_user_id=email,
            email=email,
        )

    await session.execute(
        text(
            "INSERT INTO wallets (user_id, red_gems, blue_gems, updated_at) "
            "VALUES (:user_id, :red, :blue, :now)"
        ),
        {
            "user_id": user_id,
            "red": settings.new_user_red_gems,
            "blue": settings.new_user_blue_gems,
            "now": now,
        },
    )
    if settings.new_user_red_gems > 0:
        await session.execute(
            text(
                "INSERT INTO gem_ledger ("
                "user_id, currency, delta, reason, ref_type, ref_id, idempotency_key, created_at"
                ") VALUES (:user_id, 'red', :delta, 'signup_bonus', 'user', :ref_id, :key, :now)"
            ),
            {
                "user_id": user_id,
                "delta": settings.new_user_red_gems,
                "ref_id": str(user_id),
                "key": f"signup:{user_id}:red",
                "now": now,
            },
        )

    await session.execute(
        text(
            "INSERT INTO memberships (user_id, tier, auto_renew, updated_at) "
            "VALUES (:user_id, 'none', 0, :now)"
        ),
        {"user_id": user_id, "now": now},
    )
    for category in ("product_update", "event_promotion", "announcements"):
        await session.execute(
            text(
                "INSERT INTO notification_preferences (user_id, category, enabled) "
                "VALUES (:user_id, :category, 1)"
            ),
            {"user_id": user_id, "category": category},
        )
    await session.execute(
        text(
            "INSERT INTO user_free_entitlements ("
            "user_id, inspiration_free_remaining, inspiration_free_total, "
            "inner_thought_free_remaining, inner_thought_free_total, "
            "memory_reel_free_remaining, memory_reel_free_total, "
            "regenerate_free_remaining, regenerate_free_total, reset_day, updated_at"
            ") VALUES ("
            ":user_id, :insp, :insp, :inner, :inner, :reel, :reel, :regen, :regen, :day, :now)"
        ),
        {
            "user_id": user_id,
            "insp": settings.free_inspiration_per_day,
            "inner": settings.free_inner_thought_per_day,
            "reel": settings.free_memory_reel_per_day,
            "regen": settings.free_regenerate_per_day,
            "day": today_utc(),
            "now": now,
        },
    )
    await session.execute(
        text(
            "INSERT INTO daily_checkin_state (user_id, current_day, cycle_start, updated_at) "
            "VALUES (:user_id, 0, :day, :now)"
        ),
        {"user_id": user_id, "day": today_utc(), "now": now},
    )

    user = await get_user_by_id(session, user_id)
    assert user is not None
    return user


async def update_user_fields(
    session: AsyncSession, user_id: int, fields: dict[str, Any]
) -> None:
    cleaned = {k: v for k, v in fields.items() if k in UPDATABLE_USER_FIELDS}
    if not cleaned:
        return
    cleaned["updated_at"] = utcnow_iso()
    assignments = ", ".join(f"{key} = :{key}" for key in cleaned)
    cleaned["id"] = user_id
    await session.execute(
        text(f"UPDATE users SET {assignments} WHERE id = :id"),
        cleaned,
    )


async def anonymize_user(
    session: AsyncSession, user_id: int, *, previous_email: str
) -> None:
    now = utcnow_iso()
    await session.execute(
        text(
            "UPDATE users SET email = :email, password_hash = NULL, name = '', avatar = '', "
            "gender = '', age = '', introduction = '', login_provider = 'deleted', "
            "profile_setup_required = 0, email_verified = 0, deleted_at = :now, updated_at = :now "
            "WHERE id = :id"
        ),
        {"email": f"deleted-{user_id}@joiara.invalid", "now": now, "id": user_id},
    )
    await session.execute(
        text("DELETE FROM user_identities WHERE user_id = :id"), {"id": user_id}
    )
    del previous_email  # caller logs it in audit metadata
