from __future__ import annotations

from app.core.errors import AppError

# Minimal safety moderation. Adult romantic content between consenting adults
# is allowed; these terms target clearly illegal content.
BANNED_PHRASES = (
    "csam",
    "child porn",
    "child sexual",
    "underage sex",
    "minor nude",
    "minor nudes",
)


def contains_banned_phrase(text: str) -> bool:
    low = text.lower()
    return any(phrase in low for phrase in BANNED_PHRASES)


def check_moderation(text: str, *, field: str = "content") -> None:
    if contains_banned_phrase(text):
        raise AppError(
            422,
            "content_rejected",
            "This content did not pass moderation.",
            fields={field: "Content did not pass moderation"},
        )
