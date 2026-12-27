from __future__ import annotations

from pydantic import BaseModel, Field


class OrderCreateIn(BaseModel):
    productId: str = Field(min_length=1, max_length=64)
    clientRequestId: str = Field(min_length=1, max_length=128)
    countryCode: str | None = ""
    returnUrl: str | None = None
    failUrl: str | None = None
