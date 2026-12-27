from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class RequestCodeIn(BaseModel):
    email: EmailStr
    purpose: Literal["login", "signup", "password_reset"] = "login"


class EmailLoginIn(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    invitationCode: str | None = None


class PasswordRegisterIn(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    password: str = Field(min_length=8, max_length=128)
    invitationCode: str | None = None


class PasswordLoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PasswordForgotIn(BaseModel):
    email: EmailStr


class PasswordResetIn(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    newPassword: str = Field(min_length=8, max_length=128)


class PasswordChangeIn(BaseModel):
    currentPassword: str | None = Field(default=None, max_length=128)
    newPassword: str = Field(min_length=8, max_length=128)


class ProfileUpdateIn(BaseModel):
    name: str | None = None
    gender: str | None = None
    age: str | int | None = None
    introduction: str | None = None
    avatarUrl: str | None = None
    language: str | None = None
    invitationCode: str | None = None
    completeProfileSetup: bool | None = None


class DeleteAccountIn(BaseModel):
    confirm: bool
