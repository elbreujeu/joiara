from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class StartChatIn(BaseModel):
    characterId: int
    createNew: bool = False


class ChatPatchIn(BaseModel):
    pinned: bool | None = None
    mode: str | None = None
    title: str | None = None


class SendMessageIn(BaseModel):
    content: str = ""
    clientRequestId: str = Field(min_length=1, max_length=128)
    isRetry: bool = False
    inspirationId: str | None = None
    selectedMessageId: int | None = None


class ContinueIn(BaseModel):
    clientRequestId: str = Field(min_length=1, max_length=128)
    selectedMessageId: int | None = None


class RetryIn(BaseModel):
    clientRequestId: str = Field(min_length=1, max_length=128)


class RegenerateIn(BaseModel):
    candidateIndex: int | None = None


class MessageEditIn(BaseModel):
    content: str = ""
    selectedMessageId: int | None = None


class InspirationIn(BaseModel):
    clientRequestId: str | None = Field(default=None, max_length=128)
    selectedMessageId: int | None = None


class MemoryPreviewIn(BaseModel):
    maxTokens: int


class MemorySaveIn(BaseModel):
    enabled: bool = True
    maxTokens: int = 2000
    globalPolicy: dict[str, Any] | None = None
    applyAll: bool = False


class CustomMemoryIn(BaseModel):
    content: str = ""


class PersonaIn(BaseModel):
    name: str = ""
    age: str | int = ""
    gender: str = ""
    about: str = ""
    avatarUrl: str = ""
    isDefault: bool = False


class PersonaSelectIn(BaseModel):
    personaId: int | None = None
