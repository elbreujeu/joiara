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
from app.core.timeutil import utcnow_iso

logger = logging.getLogger("joiara.request")

HEADER_REQUEST_ID = "x-request-id"
HEADER_CUID = "x-client-cuid"
HEADER_LANGUAGE = "x-client-language"
HEADER_TIMEZONE = "x-client-timezone"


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


def _hostname(value: str) -> str:
    from urllib.parse import urlparse

    text = value.strip()
    if "://" not in text:
        text = "http://" + text
    try:
        return (urlparse(text).hostname or "").lower()
    except ValueError:
        return ""


def is_origin_allowed(origin: str, request: Request, settings: Settings) -> bool:
    from urllib.parse import urlparse

    if origin in settings.allowed_origins:
        return True

    parsed = urlparse(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    origin_host = parsed.hostname.lower()

    # Same host (any port/scheme): covers Vite proxy, cloudflared tunnels and
    # reverse proxies where the public Host header matches the browser origin.
    request_hosts = {
        _hostname(request.headers.get("host", "")),
        _hostname(request.headers.get("x-forwarded-host", "")),
        _hostname(request.headers.get("cf-connecting-host", "")),
    }
    if origin_host in {h for h in request_hosts if h}:
        return True

    if not settings.is_production:
        if origin_host in {"localhost", "127.0.0.1", "::1"}:
            return True
        if origin_host.endswith(".trycloudflare.com"):
            return True
    return False


async def security_headers_middleware(request: Request, call_next):
    settings: Settings = request.app.state.settings
    if request.method in {"POST", "PUT", "PATCH"}:
        length_header = request.headers.get("content-length")
        if length_header:
            try:
                if int(length_header) > settings.max_request_body_bytes:
                    return error_response(
                        413,
                        "payload_too_large",
                        "Request body is too large",
                    )
            except ValueError:
                pass
    response: Response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
    )
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if settings.cookie_secure or settings.is_production:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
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
            if origin and not is_origin_allowed(origin, request, settings):
                return error_response(
                    403,
                    "invalid_origin",
                    "Origin not allowed. Add this origin to EXTRA_ALLOWED_ORIGINS "
                    "in backend/.env (or set FRONTEND_URL) and restart the backend.",
                )
    return await call_next(request)
