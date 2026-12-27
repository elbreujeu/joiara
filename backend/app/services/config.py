from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.repositories.config import get_config_value, set_config_value
from app.services.config_defaults import COMMON_CONFIG_DEFAULTS, STARTUP_DEFAULTS

STARTUP_KEY = "startup"
COMMON_CONFIG_KEY = "common_config"


async def seed_default_config(session: AsyncSession) -> None:
    if await get_config_value(session, STARTUP_KEY) is None:
        await set_config_value(session, STARTUP_KEY, STARTUP_DEFAULTS)
    if await get_config_value(session, COMMON_CONFIG_KEY) is None:
        await set_config_value(session, COMMON_CONFIG_KEY, COMMON_CONFIG_DEFAULTS)


async def get_startup_payload(session: AsyncSession) -> dict:
    value = await get_config_value(session, STARTUP_KEY)
    return value if value is not None else dict(STARTUP_DEFAULTS)


async def get_common_config_payload(session: AsyncSession, settings: Settings) -> dict:
    value = await get_config_value(session, COMMON_CONFIG_KEY)
    config = value if value is not None else dict(COMMON_CONFIG_DEFAULTS)
    # Dynamic, deploy-time capabilities are not stored in editable config.
    config = dict(config)
    config["auth"] = {
        "password": True,
        "oauthProviders": settings.oauth_providers,
    }
    return config
