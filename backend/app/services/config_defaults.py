from __future__ import annotations

STARTUP_DEFAULTS: dict = {
    "blocked": False,
    "blockReason": "",
    "forceUpgrade": False,
    "forceUpgradeReason": "",
    "supportedLanguages": ["en"],
}

TAGS = [
    "Romance",
    "Fantasy",
    "Sci-Fi",
    "Adventure",
    "Slice of Life",
    "Mystery",
    "Historical",
    "Comedy",
    "Drama",
    "Action",
    "Supernatural",
    "Anime",
]


def _membership_tier(
    *,
    monthly_gems: str,
    checkin_multiplier: str,
    persona_limit: str,
    custom_memory_limit: str,
    memory_limit: str,
    inspiration_limit: str,
    regenerate_limit: str,
    pinned_limit: str,
) -> dict:
    return {
        "monthlyGemAmount": monthly_gems,
        "isTransferSupported": True,
        "checkinRewardMultiplier": checkin_multiplier,
        "chatPersonaLimit": persona_limit,
        "customMemoryLimit": custom_memory_limit,
        "conversationMemoryLimit": memory_limit,
        "dailyFreeInspirationReplyLimit": inspiration_limit,
        "dailyFreeRegenerateLimit": regenerate_limit,
        "pinnedCharacterLimit": pinned_limit,
        "characterCreation": True,
        "fasterReply": True,
        "advancedModel": False,
        "earlyFeatureAccess": False,
    }


COMMON_CONFIG_DEFAULTS: dict = {
    "tags": TAGS,
    "chatModes": [
        {
            "key": "immersive",
            "title": "Immersive",
            "subtitle": "Deep, vivid roleplay",
            "iconUrl": "",
            "price": {"gems": 12, "unit": "message", "display": "12 / msg"},
            "memoryFeeRate": 0,
            "replyLength": {"min": 120, "max": 300, "unit": "words", "display": "120-300 words"},
            "sort": 1,
        },
        {
            "key": "story",
            "title": "Story",
            "subtitle": "Narrative-driven replies",
            "iconUrl": "",
            "price": {"gems": 8, "unit": "message", "display": "8 / msg"},
            "memoryFeeRate": 0,
            "replyLength": {"min": 80, "max": 200, "unit": "words", "display": "80-200 words"},
            "sort": 2,
        },
        {
            "key": "companion",
            "title": "Companion",
            "subtitle": "Warm everyday conversation",
            "iconUrl": "",
            "price": {"gems": 8, "unit": "message", "display": "8 / msg"},
            "memoryFeeRate": 0,
            "replyLength": {"min": 40, "max": 120, "unit": "words", "display": "40-120 words"},
            "sort": 3,
        },
        {
            "key": "daily",
            "title": "Daily",
            "subtitle": "Light, quick chats",
            "iconUrl": "",
            "price": {"gems": 4, "unit": "message", "display": "4 / msg"},
            "memoryFeeRate": 0,
            "replyLength": {"min": 20, "max": 80, "unit": "words", "display": "20-80 words"},
            "sort": 4,
        },
    ],
    "membershipBenefits": {
        "plus": _membership_tier(
            monthly_gems="500",
            checkin_multiplier="1.5",
            persona_limit="10",
            custom_memory_limit="2000",
            memory_limit="4000",
            inspiration_limit="10",
            regenerate_limit="10",
            pinned_limit="5",
        ),
        "ultra": _membership_tier(
            monthly_gems="1500",
            checkin_multiplier="2",
            persona_limit="30",
            custom_memory_limit="6000",
            memory_limit="12000",
            inspiration_limit="30",
            regenerate_limit="30",
            pinned_limit="15",
        ),
    },
    "innerThoughtCostGems": 2,
    "inspirationGenerateCostGems": 4,
    "memoryReelGenerateCostGems": 100,
    "trackSwitchInfo": {"mainSwitch": True, "purchase": True},
}
