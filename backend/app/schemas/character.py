from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class CharacterIn(BaseModel):
    name: str = ""
    gender: str = ""
    age: str | int = ""
    height: str | int = ""
    identity: str = ""
    customIdentity: str = ""
    tags: list[str] = Field(default_factory=list)
    profile: str = ""
    openingMessage: str = ""
    background: str = ""
    visibility: Literal["public", "private"] = "public"
    language: str = "en"
    imageUrl: str = ""


class CharacterUpdateIn(BaseModel):
    name: str | None = None
    gender: str | None = None
    age: str | int | None = None
    height: str | int | None = None
    identity: str | None = None
    customIdentity: str | None = None
    tags: list[str] | None = None
    profile: str | None = None
    openingMessage: str | None = None
    background: str | None = None
    visibility: Literal["public", "private"] | None = None
    language: str | None = None
    imageUrl: str | None = None


class DraftIn(BaseModel):
    characterId: str | int | None = None
    name: str = ""
    gender: str = ""
    age: str | int = ""
    height: str | int = ""
    identity: str = ""
    customIdentity: str = ""
    tags: list[str] = Field(default_factory=list)
    profile: str = ""
    openingMessage: str = ""
    background: str = ""
    visibility: Literal["public", "private"] = "public"
    language: str = "en"
    imageUrl: str = ""

    def to_storage(self) -> dict[str, Any]:
        return {
            "characterId": self.characterId,
            "name": self.name,
            "gender": self.gender,
            "age": str(self.age),
            "height": str(self.height),
            "identity": self.identity,
            "customIdentity": self.customIdentity,
            "tags": self.tags,
            "profile": self.profile,
            "openingMessage": self.openingMessage,
            "background": self.background,
            "visibility": self.visibility,
            "language": self.language,
            "imageUrl": self.imageUrl,
        }


class ReportIn(BaseModel):
    targetType: str
    targetId: str | int
    reason: str
    detail: str = ""
