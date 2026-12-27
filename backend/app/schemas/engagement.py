from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class RedeemInvitationIn(BaseModel):
    invitationCode: str = ""


class PreferenceUpdateIn(BaseModel):
    category: str
    enabled: bool


class PushSubscribeIn(BaseModel):
    endpoint: str = ""
    p256dh: str = ""
    auth: str = ""


class PushUnsubscribeIn(BaseModel):
    endpoint: str = ""


class SurveyCheckIn(BaseModel):
    countryCode: str | None = None


class SurveyAnswerIn(BaseModel):
    questionId: str
    answerId: str


class SurveySubmitIn(BaseModel):
    answers: list[SurveyAnswerIn] = Field(default_factory=list)


class SurveyActionIn(BaseModel):
    action: str = ""


class FeedbackIn(BaseModel):
    description: str = ""
    screenshotUrls: list[str] = Field(default_factory=list)


class AdminNotificationIn(BaseModel):
    title: str = ""
    body: str = ""
    imageUrl: str = ""
    cta: Any = None
    category: str = "announcements"
    broadcast: bool = True
    userIds: list[int] | None = None


class AdminReportStatusIn(BaseModel):
    status: Literal["open", "reviewed", "dismissed"]


class AdminConfigIn(BaseModel):
    value: dict[str, Any]
