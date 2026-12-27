from __future__ import annotations

import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import utcnow_iso

DEFAULT_SURVEY_KEY = "welcome_survey"

DEFAULT_SURVEY_CONFIG = {
    "title": "Welcome survey",
    "invite": {
        "title": "Help shape joiara",
        "description": "Answer 3 quick questions so we can make joiara better for you.",
        "acceptText": "Start survey",
        "declineText": "Maybe later",
    },
    "survey": {
        "questions": [
            {
                "id": "q1",
                "type": "single_choice",
                "style": "radio",
                "title": "What do you want to use joiara for?",
                "subtitle": "Pick the closest option.",
                "options": [
                    {"id": "a1", "text": "Stories and roleplay"},
                    {"id": "a2", "text": "Companion chats"},
                    {"id": "a3", "text": "Creating characters"},
                ],
            },
            {
                "id": "q2",
                "type": "single_choice",
                "style": "radio",
                "title": "How did you hear about joiara?",
                "subtitle": "",
                "options": [
                    {"id": "a1", "text": "Friend or invitation"},
                    {"id": "a2", "text": "Search"},
                    {"id": "a3", "text": "Social media"},
                    {"id": "a4", "text": "Other"},
                ],
            },
            {
                "id": "q3",
                "type": "single_choice",
                "style": "radio",
                "title": "How often do you read stories?",
                "subtitle": "",
                "options": [
                    {"id": "a1", "text": "Every day"},
                    {"id": "a2", "text": "A few times a week"},
                    {"id": "a3", "text": "Rarely"},
                ],
            },
        ],
        "navigation": {"nextText": "Next", "submitText": "Submit"},
    },
    "tail": {
        "title": "Thank you!",
        "description": "Your feedback helps us improve joiara.",
        "primary": {"text": "Done", "action": "complete"},
        "secondary": {"text": "Share with a friend", "action": "share"},
    },
}


async def seed_engagement(session: AsyncSession) -> None:
    await session.execute(
        text(
            "INSERT OR IGNORE INTO surveys (key, config_json, active, created_at) "
            "VALUES (:key, :cfg, 1, :now)"
        ),
        {
            "key": DEFAULT_SURVEY_KEY,
            "cfg": json.dumps(DEFAULT_SURVEY_CONFIG, ensure_ascii=False),
            "now": utcnow_iso(),
        },
    )
    await session.commit()
