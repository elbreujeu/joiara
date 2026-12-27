from __future__ import annotations

import json
import re
import secrets
import string
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.request_info import RequestInfo
from app.core.timeutil import is_past, today_utc, utcnow_iso
from app.db.database import Database
from app.services import economy
from app.services.audit import record_audit_event
from app.services.characters import decode_cursor, encode_cursor

INVITE_ALPHABET = string.ascii_uppercase + string.digits
INVITE_CODE_RE = re.compile(r"^[A-Z0-9]{6}$")
INVITER_REWARD_GEMS = 20
INVITEE_REWARD_GEMS = 20
INVITER_DAILY_LIMIT = 5

NOTIFICATION_CATEGORIES = {"product_update", "event_promotion", "announcements"}
PREF_CATEGORY_ALIASES = {
    "productUpdates": "product_update",
    "productUpdate": "product_update",
    "eventsPromotions": "event_promotion",
    "eventPromotion": "event_promotion",
    "announcements": "announcements",
    "announcement": "announcements",
}


def _validation(fields: dict[str, str]) -> AppError:
    return AppError(422, "validation_error", "Invalid request", fields=fields)


# --- Invitations -------------------------------------------------------
async def _get_or_create_invite_code(
    session: AsyncSession, user_id: int
) -> dict[str, Any]:
    row = (
        await session.execute(
            text(
                "SELECT * FROM invitation_codes WHERE owner_id=:uid AND active=1 "
                "ORDER BY created_at ASC LIMIT 1"
            ),
            {"uid": user_id},
        )
    ).mappings().first()
    if row:
        return dict(row)
    now = utcnow_iso()
    for _ in range(20):
        code = "".join(secrets.choice(INVITE_ALPHABET) for _ in range(6))
        exists = (
            await session.execute(
                text("SELECT code FROM invitation_codes WHERE code=:code"), {"code": code}
            )
        ).first()
        if exists:
            continue
        await session.execute(
            text(
                "INSERT INTO invitation_codes (code, owner_id, max_uses, uses, active, created_at) "
                "VALUES (:code, :uid, NULL, 0, 1, :now)"
            ),
            {"code": code, "uid": user_id, "now": now},
        )
        await session.commit()
        return {
            "code": code,
            "owner_id": user_id,
            "max_uses": None,
            "uses": 0,
            "expires_at": None,
            "active": 1,
            "created_at": now,
        }
    raise AppError(500, "invite_code_failed", "Could not create invitation code")


async def invitation_detail(session: AsyncSession, user_id: int) -> dict[str, Any]:
    code_row = await _get_or_create_invite_code(session, user_id)
    today = today_utc()
    count = int(
        (
            await session.execute(
                text(
                    "SELECT COUNT(*) FROM invitation_redemptions "
                    "WHERE inviter_id=:uid AND substr(created_at, 1, 10) = :today"
                ),
                {"uid": user_id, "today": today},
            )
        ).scalar_one()
    )
    redeemed = (
        await session.execute(
            text(
                "SELECT code FROM invitation_redemptions WHERE invitee_id=:uid LIMIT 1"
            ),
            {"uid": user_id},
        )
    ).first()
    redeemed_code = redeemed[0] if redeemed else None
    return {
        "status": "active",
        "countdownSeconds": 0,
        "inviteCard": {
            "invitationCode": code_row["code"],
            "inviterRewardGems": INVITER_REWARD_GEMS,
            "todayRewardedCount": count,
            "todayRewardLimit": INVITER_DAILY_LIMIT,
        },
        "redeemCard": {
            "status": "alreadyUsed" if redeemed_code else "canRedeem",
            "rewardGems": INVITEE_REWARD_GEMS,
        },
        "redeemedInvitationCode": redeemed_code,
    }


async def redeem_invitation(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    invitation_code: str,
) -> dict[str, Any]:
    code = invitation_code.strip().upper()
    if not INVITE_CODE_RE.match(code):
        raise AppError(400, "invitation_invalid", "Invalid invitation code")
    row = (
        await session.execute(
            text("SELECT * FROM invitation_codes WHERE code=:code"), {"code": code}
        )
    ).mappings().first()
    if not row or not int(row["active"]):
        raise AppError(400, "invitation_invalid", "Invalid invitation code")
    if row["expires_at"] and is_past(row["expires_at"]):
        raise AppError(400, "invitation_expired", "This invitation code has expired")
    inviter_id = int(row["owner_id"])
    if inviter_id == user_id:
        raise AppError(400, "invitation_self", "You cannot redeem your own invitation code")
    if row["max_uses"] is not None and int(row["uses"]) >= int(row["max_uses"]):
        raise AppError(400, "invitation_ineligible", "This invitation code is no longer available")
    existing = (
        await session.execute(
            text("SELECT id FROM invitation_redemptions WHERE invitee_id=:uid"),
            {"uid": user_id},
        )
    ).first()
    if existing:
        raise AppError(400, "invitation_already_used", "You have already redeemed an invitation code")
    today = today_utc()
    today_count = int(
        (
            await session.execute(
                text(
                    "SELECT COUNT(*) FROM invitation_redemptions "
                    "WHERE inviter_id=:iid AND substr(created_at, 1, 10)=:today"
                ),
                {"iid": inviter_id, "today": today},
            )
        ).scalar_one()
    )
    if today_count >= INVITER_DAILY_LIMIT:
        raise AppError(
            400,
            "invitation_ineligible",
            "This inviter has reached today's reward limit",
        )

    now = utcnow_iso()
    result = await session.execute(
        text(
            "INSERT INTO invitation_redemptions (code, inviter_id, invitee_id, created_at) "
            "VALUES (:code, :inviter, :invitee, :now)"
        ),
        {"code": code, "inviter": inviter_id, "invitee": user_id, "now": now},
    )
    redemption_id = int(result.lastrowid or 0)
    await session.execute(
        text("UPDATE invitation_codes SET uses = uses + 1 WHERE code=:code"),
        {"code": code},
    )
    await economy.refund_gems(
        session,
        user_id=user_id,
        amount=INVITEE_REWARD_GEMS,
        reason="invitation_redeem",
        idempotency_key=f"invite:{user_id}:redeem",
        ref_type="invitation",
        ref_id=code,
    )
    await economy.refund_gems(
        session,
        user_id=inviter_id,
        amount=INVITER_REWARD_GEMS,
        reason="invitation_reward",
        idempotency_key=f"invite:{redemption_id}:inviter",
        ref_type="invitation",
        ref_id=code,
    )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="invitation_redeemed",
        user_id=user_id,
        metadata={
            "code": code,
            "inviterId": inviter_id,
            "inviteeId": user_id,
            "inviteeReward": INVITEE_REWARD_GEMS,
            "inviterReward": INVITER_REWARD_GEMS,
        },
    )
    wallet = await economy.get_wallet(session, user_id)
    return {
        "receivedGems": INVITEE_REWARD_GEMS,
        "redGemsBalanceAfter": wallet["redGems"],
        "inviterRewarded": True,
    }


# --- Notifications -----------------------------------------------------
def _serialize_notification_type(category: str) -> str:
    return category if category in NOTIFICATION_CATEGORIES else "announcements"


async def create_notification(
    session: AsyncSession,
    database: Database,
    info: RequestInfo | None,
    *,
    title: str,
    body: str,
    image_url: str = "",
    cta: Any = None,
    category: str = "announcements",
    broadcast: bool = True,
    user_ids: list[int] | None = None,
) -> dict[str, Any]:
    title = title.strip()
    body = body.strip()
    if not title:
        raise _validation({"title": "Title is required"})
    if len(title) > 120:
        raise _validation({"title": "Title must be 120 characters or fewer"})
    if len(body) > 5000:
        raise _validation({"body": "Body must be 5000 characters or fewer"})
    if category not in NOTIFICATION_CATEGORIES:
        raise _validation({"category": "Invalid notification category"})
    now = utcnow_iso()
    result = await session.execute(
        text(
            "INSERT INTO notifications "
            "(title, body, image_url, action_json, category, published_at, created_at) "
            "VALUES (:title, :body, :image, :action, :category, :now, :now)"
        ),
        {
            "title": title,
            "body": body,
            "image": image_url,
            "action": json.dumps(cta if cta is not None else {}),
            "category": category,
            "now": now,
        },
    )
    notification_id = int(result.lastrowid or 0)

    if user_ids is not None:
        recipient_ids = [int(u) for u in user_ids if int(u) > 0]
    elif broadcast:
        recipient_ids = [
            int(r[0])
            for r in (
                await session.execute(
                    text("SELECT id FROM users WHERE deleted_at IS NULL")
                )
            ).fetchall()
        ]
    else:
        recipient_ids = []
    for uid in dict.fromkeys(recipient_ids):
        await session.execute(
            text(
                "INSERT INTO notification_recipients (notification_id, user_id, created_at) "
                "VALUES (:nid, :uid, :now)"
            ),
            {"nid": notification_id, "uid": uid, "now": now},
        )
    await session.commit()
    if info is not None:
        await record_audit_event(
            database,
            info=info,
            event_type="admin_action",
            metadata={
                "action": "notification_sent",
                "notificationId": notification_id,
                "recipients": len(recipient_ids),
            },
        )
    return {"notificationId": notification_id, "recipientCount": len(recipient_ids)}


async def notification_summary(session: AsyncSession, user_id: int) -> dict[str, Any]:
    unread = int(
        (
            await session.execute(
                text(
                    "SELECT COUNT(*) FROM notification_recipients "
                    "WHERE user_id=:uid AND read_at IS NULL"
                ),
                {"uid": user_id},
            )
        ).scalar_one()
    )
    latest = (
        await session.execute(
            text(
                "SELECT n.title, n.body, n.published_at, n.created_at, n.category "
                "FROM notification_recipients r JOIN notifications n ON n.id=r.notification_id "
                "WHERE r.user_id=:uid ORDER BY r.created_at DESC, r.id DESC LIMIT 1"
            ),
            {"uid": user_id},
        )
    ).mappings().first()
    latest_payload = None
    if latest:
        latest_payload = {
            "title": latest["title"],
            "summary": latest["body"][:140],
            "publishTime": latest["published_at"] or latest["created_at"],
            "notificationType": _serialize_notification_type(latest["category"]),
        }
    return {"unreadCount": unread, "latest": latest_payload}


async def list_notifications(
    session: AsyncSession,
    *,
    user_id: int,
    cursor: str | None,
    limit: int,
) -> dict[str, Any]:
    limit = max(1, min(limit, 50))
    offset = decode_cursor(cursor)
    rows = (
        await session.execute(
            text(
                "SELECT r.id AS recipient_id, r.read_at, r.created_at AS recipient_created_at, "
                "n.title, n.body, n.published_at, n.created_at, n.category "
                "FROM notification_recipients r JOIN notifications n ON n.id=r.notification_id "
                "WHERE r.user_id=:uid ORDER BY r.created_at DESC, r.id DESC "
                "LIMIT :limit OFFSET :offset"
            ),
            {"uid": user_id, "limit": limit + 1, "offset": offset},
        )
    ).mappings().all()
    total = int(
        (
            await session.execute(
                text("SELECT COUNT(*) FROM notification_recipients WHERE user_id=:uid"),
                {"uid": user_id},
            )
        ).scalar_one()
    )
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [
        {
            "recipientId": r["recipient_id"],
            "notificationType": _serialize_notification_type(r["category"]),
            "title": r["title"],
            "summary": r["body"][:160],
            "publishTime": r["published_at"] or r["created_at"],
            "isRead": r["read_at"] is not None,
        }
        for r in rows
    ]
    return {
        "items": items,
        "total": total,
        "nextCursor": encode_cursor(offset + limit) if has_more else "",
        "hasMore": has_more,
    }


async def get_notification_detail(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    recipient_id: int,
) -> dict[str, Any]:
    row = (
        await session.execute(
            text(
                "SELECT r.id AS recipient_id, r.read_at, n.* FROM notification_recipients r "
                "JOIN notifications n ON n.id=r.notification_id "
                "WHERE r.id=:rid AND r.user_id=:uid"
            ),
            {"rid": recipient_id, "uid": user_id},
        )
    ).mappings().first()
    if not row:
        raise AppError(404, "notification_not_found", "Notification not found")
    if row["read_at"] is None:
        await session.execute(
            text(
                "UPDATE notification_recipients SET read_at=:now "
                "WHERE id=:rid AND user_id=:uid"
            ),
            {"now": utcnow_iso(), "rid": recipient_id, "uid": user_id},
        )
        await session.commit()
        await record_audit_event(
            database,
            info=info,
            event_type="notification_read",
            user_id=user_id,
            metadata={"recipientId": recipient_id},
        )
    try:
        cta = json.loads(row["action_json"] or "{}")
    except (ValueError, TypeError):
        cta = None
    if isinstance(cta, dict) and not cta:
        cta = None
    return {
        "recipientId": row["recipient_id"],
        "notificationType": _serialize_notification_type(row["category"]),
        "title": row["title"],
        "contentMarkdown": row["body"],
        "imageUrl": row["image_url"],
        "publishTime": row["published_at"] or row["created_at"],
        "isRead": True,
        "cta": cta,
    }


async def update_notification_preference(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    category: str,
    enabled: bool,
) -> dict[str, Any]:
    wire = PREF_CATEGORY_ALIASES.get(category, category)
    if wire not in NOTIFICATION_CATEGORIES:
        raise _validation({"category": "Invalid notification category"})
    await session.execute(
        text(
            "INSERT INTO notification_preferences (user_id, category, enabled) "
            "VALUES (:uid, :cat, :enabled) "
            "ON CONFLICT(user_id, category) DO UPDATE SET enabled=excluded.enabled"
        ),
        {"uid": user_id, "cat": wire, "enabled": 1 if enabled else 0},
    )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="notification_preferences_updated",
        user_id=user_id,
        metadata={"category": wire, "enabled": enabled},
    )
    return {"category": wire, "enabled": enabled}


async def subscribe_push(
    session: AsyncSession,
    *,
    user_id: int,
    endpoint: str,
    p256dh: str,
    auth: str,
    user_agent: str,
) -> dict[str, bool]:
    endpoint = endpoint.strip()
    if not endpoint.startswith("https://") or len(endpoint) > 1000:
        raise _validation({"endpoint": "A valid HTTPS push endpoint is required"})
    now = utcnow_iso()
    await session.execute(
        text(
            "INSERT INTO push_subscriptions "
            "(user_id, endpoint, p256dh, auth, user_agent, active, created_at, updated_at) "
            "VALUES (:uid, :endpoint, :p256dh, :auth, :ua, 1, :now, :now) "
            "ON CONFLICT(endpoint) DO UPDATE SET user_id=excluded.user_id, "
            "p256dh=excluded.p256dh, auth=excluded.auth, user_agent=excluded.user_agent, "
            "active=1, updated_at=excluded.updated_at"
        ),
        {
            "uid": user_id,
            "endpoint": endpoint,
            "p256dh": p256dh[:500],
            "auth": auth[:500],
            "ua": user_agent[:300],
            "now": now,
        },
    )
    await session.commit()
    return {"subscribed": True}


async def unsubscribe_push(
    session: AsyncSession, *, user_id: int, endpoint: str
) -> dict[str, bool]:
    await session.execute(
        text(
            "UPDATE push_subscriptions SET active=0, updated_at=:now "
            "WHERE user_id=:uid AND endpoint=:endpoint"
        ),
        {"uid": user_id, "endpoint": endpoint.strip(), "now": utcnow_iso()},
    )
    await session.commit()
    return {"unsubscribed": True}


# --- Surveys -----------------------------------------------------------
async def survey_check(
    session: AsyncSession, *, user_id: int
) -> dict[str, Any]:
    survey = (
        await session.execute(
            text("SELECT * FROM surveys WHERE active=1 ORDER BY id ASC LIMIT 1")
        )
    ).mappings().first()
    if not survey:
        return {"show": False}
    survey_id = int(survey["id"])
    submitted = (
        await session.execute(
            text(
                "SELECT id FROM survey_responses WHERE survey_id=:sid AND user_id=:uid LIMIT 1"
            ),
            {"sid": survey_id, "uid": user_id},
        )
    ).first()
    if submitted:
        return {"show": False}
    dismissed = (
        await session.execute(
            text(
                "SELECT id FROM survey_actions WHERE survey_id=:sid AND user_id=:uid "
                "AND action IN ('dismiss', 'decline') LIMIT 1"
            ),
            {"sid": survey_id, "uid": user_id},
        )
    ).first()
    if dismissed:
        return {"show": False}
    try:
        cfg = json.loads(survey["config_json"])
    except (ValueError, TypeError):
        return {"show": False}
    return {
        "show": True,
        "surveyId": survey_id,
        "surveyKey": survey["key"],
        "invite": cfg.get("invite"),
        "survey": cfg.get("survey"),
    }


async def _get_survey(session: AsyncSession, survey_id: int) -> dict[str, Any]:
    row = (
        await session.execute(
            text("SELECT * FROM surveys WHERE id=:id AND active=1"), {"id": survey_id}
        )
    ).mappings().first()
    if not row:
        raise AppError(404, "survey_not_found", "Survey not found")
    return dict(row)


async def survey_submit(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    survey_id: int,
    answers: list[dict[str, Any]],
) -> dict[str, Any]:
    survey = await _get_survey(session, survey_id)
    cfg = json.loads(survey["config_json"])
    questions = (cfg.get("survey") or {}).get("questions") or []
    valid_questions: dict[str, set[str]] = {}
    for question in questions:
        if not isinstance(question, dict):
            continue
        qid = str(question.get("id") or "")
        options = question.get("options") or []
        valid_questions[qid] = {
            str(option.get("id"))
            for option in options
            if isinstance(option, dict) and option.get("id") is not None
        }
    if not isinstance(answers, list) or not answers:
        raise _validation({"answers": "Please answer the survey questions"})
    cleaned: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in answers:
        if not isinstance(item, dict):
            raise _validation({"answers": "Invalid answer format"})
        qid = str(item.get("questionId") or "")
        aid = str(item.get("answerId") or "")
        if qid not in valid_questions or aid not in valid_questions[qid]:
            raise _validation({"answers": "Answer does not belong to the current question"})
        seen.add(qid)
        cleaned.append({"questionId": qid, "answerId": aid})
    if set(valid_questions.keys()) - seen:
        raise _validation({"answers": "Please answer every question"})
    await session.execute(
        text(
            "INSERT INTO survey_responses (survey_id, user_id, answers_json, created_at) "
            "VALUES (:sid, :uid, :answers, :now)"
        ),
        {
            "sid": survey_id,
            "uid": user_id,
            "answers": json.dumps(cleaned, ensure_ascii=False),
            "now": utcnow_iso(),
        },
    )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="survey_submitted",
        user_id=user_id,
        metadata={"surveyId": survey_id, "answers": len(cleaned)},
    )
    return {"submitted": True, "tail": cfg.get("tail")}


async def survey_action(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    survey_id: int,
    action: str,
) -> dict[str, bool]:
    await _get_survey(session, survey_id)
    clean = action.strip().lower()
    if not clean or len(clean) > 32:
        raise _validation({"action": "Invalid survey action"})
    await session.execute(
        text(
            "INSERT INTO survey_actions (user_id, survey_id, action, created_at) "
            "VALUES (:uid, :sid, :action, :now)"
        ),
        {"uid": user_id, "sid": survey_id, "action": clean, "now": utcnow_iso()},
    )
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="survey_action",
        user_id=user_id,
        metadata={"surveyId": survey_id, "action": clean},
    )
    return {"recorded": True}


# --- Feedback ----------------------------------------------------------
async def submit_feedback(
    session: AsyncSession,
    database: Database,
    info: RequestInfo,
    *,
    user_id: int,
    description: str,
    screenshot_urls: list[str],
) -> dict[str, str]:
    clean = description.strip()
    if not clean:
        raise _validation({"description": "Please tell us what you think"})
    if len(clean) > 2000:
        raise _validation({"description": "Description must be 2000 characters or fewer"})
    urls = [str(u).strip() for u in (screenshot_urls or []) if str(u).strip()]
    if len(urls) > 5:
        raise _validation({"screenshotUrls": "You can attach up to 5 screenshots"})
    for url in urls:
        if not (
            url.startswith("https://")
            or url.startswith("http://")
            or url.startswith("/uploads/")
        ) or len(url) > 500:
            raise _validation({"screenshotUrls": "Invalid screenshot URL"})
    result = await session.execute(
        text(
            "INSERT INTO feedback (user_id, description, screenshot_urls_json, created_at) "
            "VALUES (:uid, :desc, :urls, :now)"
        ),
        {
            "uid": user_id,
            "desc": clean,
            "urls": json.dumps(urls, ensure_ascii=False),
            "now": utcnow_iso(),
        },
    )
    feedback_id = int(result.lastrowid or 0)
    await session.commit()
    await record_audit_event(
        database,
        info=info,
        event_type="feedback_submitted",
        user_id=user_id,
        metadata={"feedbackId": feedback_id, "screenshots": len(urls)},
    )
    return {"feedbackId": str(feedback_id)}
