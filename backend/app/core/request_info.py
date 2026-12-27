from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Request, Response

from app.config import Settings
from app.core.errors import error_response

logger = logging.getLogger("joiara.request")

HEADER_REQUEST_ID = "x-request-id"
HEADER_CUID = "x-client-cuid"
HEADER_LANGUAGE = "x-client-language"
HEADER_TIMEZONE = "x-client-timezone"


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


@dataclass(frozen=True)
class RequestInfo:
    request_id: str
    method: str
    path: str
    ip: str
    user_agent: str
    cuid: str
    local_language: str
    local_timezone: str


def extract_client_ip(request: Request, settings: Settings) -> str:
    mode = (settings.trust_proxy_mode or "none").lower()
    headers = request.headers
    if mode == "cloudflare":
        cf_ip = headers.get("cf-connecting-ip")
        if cf_ip:
            return cf_ip.strip()
        forwarded = headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    elif mode == "any":
        forwarded = headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        real_ip = headers.get("x-real-ip")
        if real_ip:
            return real_ip.strip()
    if request.client and request.client.host:
        return request.client.host
    return ""


def build_request_info(request: Request, settings: Settings, request_id: str) -> RequestInfo:
    return RequestInfo(
        request_id=request_id,
        method=request.method,
        path=request.url.path,
        ip=extract_client_ip(request, settings),
        user_agent=request.headers.get("user-agent", ""),
        cuid=request.headers.get(HEADER_CUID, "")[:64],
        local_language=request.headers.get(HEADER_LANGUAGE, "")[:32],
        local_timezone=request.headers.get(HEADER_TIMEZONE, "")[:64],
    )


async def request_context_middleware(request: Request, call_next):
    settings: Settings = request.app.state.settings
    request_id = (request.headers.get(HEADER_REQUEST_ID) or "").strip() or uuid.uuid4().hex
    info = build_request_info(request, settings, request_id)
    request.state.request_info = info
    start = time.perf_counter()

    response: Response = await call_next(request)
    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    response.headers["X-Request-Id"] = request_id
    logger.info(
        json.dumps(
            {
                "event": "http_request",
                "request_id": info.request_id,
                "method": info.method,
                "path": info.path,
                "status": response.status_code,
                "duration_ms": duration_ms,
                "ip": info.ip,
                "user_id": getattr(request.state, "user_id", None),
            },
            ensure_ascii=False,
        )
    )
    return response


async def origin_check_middleware(request: Request, call_next):
    """CSRF defence for cookie auth: reject cross-origin state-changing requests.

    Requests without Origin/Referer (curl, tests, server-to-server) are allowed;
    SameSite=Lax cookies provide the remaining browser-side protection.
    """
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        path = request.url.path
        exempt = path.startswith("/api/v1/auth/oauth/") or path.startswith("/api/v1/webhooks/")
        if not exempt:
            settings: Settings = request.app.state.settings
            origin = request.headers.get("origin")
            if not origin:
                referer = request.headers.get("referer")
                if referer:
                    from urllib.parse import urlparse

                    parsed = urlparse(referer)
                    origin = f"{parsed.scheme}://{parsed.netloc}"
            if origin and origin not in settings.allowed_origins:
                return error_response(403, "invalid_origin", "Origin not allowed")
    return await call_next(request)
