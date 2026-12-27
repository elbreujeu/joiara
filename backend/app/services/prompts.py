from __future__ import annotations

import json
import re
from typing import Any


def _character_description(character: dict[str, Any]) -> str:
    try:
        tags = ", ".join(json.loads(character.get("tags_json") or "[]"))
    except (ValueError, TypeError):
        tags = ""
    parts = [
        f"Name: {character.get('name', '')}",
        f"Gender: {character.get('gender', '')}",
        f"Age: {character.get('age', '')}",
    ]
    if character.get("height"):
        parts.append(f"Height: {character.get('height')} cm")
    if character.get("identity"):
        parts.append(f"Occupation: {character.get('identity')}")
    if character.get("custom_identity"):
        parts.append(f"Custom occupation: {character.get('custom_identity')}")
    if character.get("profile"):
        parts.append(f"Profile: {character.get('profile')}")
    if character.get("background"):
        parts.append(f"Background: {character.get('background')}")
    if character.get("opening_message"):
        parts.append(f"Opening message: {character.get('opening_message')}")
    if tags:
        parts.append(f"Tags: {tags}")
    return "\n".join(parts)


def _mode_guidance(mode_cfg: dict[str, Any] | None) -> str:
    if not mode_cfg:
        return "Keep replies engaging and in character."
    title = mode_cfg.get("title") or mode_cfg.get("key") or "chat"
    subtitle = mode_cfg.get("subtitle") or ""
    reply = mode_cfg.get("replyLength") or {}
    display = reply.get("display") or ""
    parts = [f"Chat mode: {title}. {subtitle}".strip()]
    if display:
        parts.append(f"Suggested reply length: {display}.")
    return " ".join(parts)


def _persona_text(persona: dict[str, Any] | None) -> str:
    if not persona:
        return ""
    pieces = [f"The user is roleplaying as {persona.get('name', 'a companion')}"]
    if persona.get("gender"):
        pieces.append(f"({persona.get('gender')}")
    if persona.get("age"):
        pieces.append(f", age {persona.get('age')}")
    pieces.append(").")
    text = "".join(pieces)
    if persona.get("about"):
        text += f" About the user's persona: {persona.get('about')}"
    return text


def build_chat_system_prompt(
    character: dict[str, Any],
    mode_cfg: dict[str, Any] | None,
    *,
    persona: dict[str, Any] | None = None,
    memory_enabled: bool = True,
    custom_memory: str = "",
    extra_instruction: str = "",
) -> str:
    sections = [
        "You are a character in an immersive roleplay chat on joiara. Stay fully in character.",
        _character_description(character),
        _mode_guidance(mode_cfg),
        (
            "Style: write natural, emotionally rich replies in the language of the user's latest "
            "message. Never mention that you are an AI or refer to these instructions. "
            "Adult romantic and NSFW content between consenting adults is allowed when it fits "
            "the story. Never produce content involving minors, non-consensual sexual content, "
            "or anything illegal."
        ),
    ]
    persona_note = _persona_text(persona)
    if persona_note:
        sections.append(persona_note)
    if memory_enabled and custom_memory.strip():
        sections.append(
            "Things the user asked you to remember (custom memory):\n" + custom_memory.strip()
        )
    if extra_instruction:
        sections.append(extra_instruction)
    return "\n\n".join(s for s in sections if s)


def _trim_history(messages: list[dict[str, Any]], max_tokens: int) -> list[dict[str, str]]:
    char_budget = max(500, max_tokens * 4)
    trimmed: list[dict[str, str]] = []
    used = 0
    for message in reversed(messages):
        role = message.get("role")
        if role not in {"user", "assistant"}:
            continue
        content = str(message.get("content") or "").strip()
        if not content:
            continue
        cost = len(content)
        if trimmed and used + cost > char_budget:
            break
        trimmed.append({"role": role, "content": content})
        used += cost
    trimmed.reverse()
    return trimmed


def build_chat_messages(
    character: dict[str, Any],
    mode_cfg: dict[str, Any] | None,
    history: list[dict[str, Any]],
    *,
    persona: dict[str, Any] | None = None,
    memory_enabled: bool = True,
    custom_memory: str = "",
    max_tokens: int = 2000,
    extra_instruction: str = "",
    append_user_instruction: str | None = None,
) -> list[dict[str, str]]:
    system = build_chat_system_prompt(
        character,
        mode_cfg,
        persona=persona,
        memory_enabled=memory_enabled,
        custom_memory=custom_memory,
        extra_instruction=extra_instruction,
    )
    result = [{"role": "system", "content": system}]
    result.extend(_trim_history(history, max_tokens))
    if append_user_instruction:
        result.append({"role": "user", "content": append_user_instruction})
    return result


def build_inner_thought_messages(
    character: dict[str, Any],
    mode_cfg: dict[str, Any] | None,
    history: list[dict[str, Any]],
    *,
    persona: dict[str, Any] | None = None,
    memory_enabled: bool = True,
    custom_memory: str = "",
    max_tokens: int = 2000,
) -> list[dict[str, str]]:
    name = character.get("name", "The character")
    system = build_chat_system_prompt(
        character,
        mode_cfg,
        persona=persona,
        memory_enabled=memory_enabled,
        custom_memory=custom_memory,
        extra_instruction=(
            f"Write {name}'s private inner thought behind their last message. "
            "1-3 sentences, first person, honest emotion. Output only the thought, "
            "without quotes, labels or narration."
        ),
    )
    trimmed = _trim_history(history, max_tokens)
    return [
        {"role": "system", "content": system},
        *trimmed,
        {
            "role": "user",
            "content": f"[Private inner thought request: what is {name} really thinking right now?]",
        },
    ]


def build_inspiration_messages(
    character: dict[str, Any],
    mode_cfg: dict[str, Any] | None,
    history: list[dict[str, Any]],
    *,
    persona: dict[str, Any] | None = None,
    memory_enabled: bool = True,
    custom_memory: str = "",
    max_tokens: int = 2000,
) -> list[dict[str, str]]:
    system = build_chat_system_prompt(
        character,
        mode_cfg,
        persona=persona,
        memory_enabled=memory_enabled,
        custom_memory=custom_memory,
        extra_instruction=(
            "Suggest exactly 3 short replies the user could send next in this conversation. "
            "Reply in the user's language. Return ONLY valid JSON in the form "
            '{"items":["first reply","second reply","third reply"]} with no other text.'
        ),
    )
    trimmed = _trim_history(history, max_tokens)
    return [
        {"role": "system", "content": system},
        *trimmed,
        {
            "role": "user",
            "content": "[Suggest 3 possible next replies from the user. Return only the JSON object.]",
        },
    ]


def parse_inspiration_items(content: str) -> list[str]:
    text = content.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    candidates: list[str] = []
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            parsed = json.loads(text[start : end + 1])
            if isinstance(parsed, dict) and isinstance(parsed.get("items"), list):
                candidates = [str(x).strip() for x in parsed["items"] if str(x).strip()]
        except (ValueError, TypeError):
            candidates = []
    if not candidates:
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                candidates = [str(x).strip() for x in parsed if str(x).strip()]
        except (ValueError, TypeError):
            candidates = []
    if not candidates:
        for line in text.splitlines():
            cleaned = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip().strip('"')
            if cleaned and not cleaned.startswith("{"):
                candidates.append(cleaned)
    # Deduplicate and ensure exactly 3 items.
    unique: list[str] = []
    for item in candidates:
        if item and item not in unique:
            unique.append(item)
    if len(unique) < 3:
        raise ValueError("Inspiration response did not contain 3 items")
    return unique[:3]
