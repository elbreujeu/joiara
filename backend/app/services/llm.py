from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.request_info import RequestInfo
from app.core.timeutil import utcnow_iso
from app.db.database import Database

logger = logging.getLogger("joiara.llm")


@dataclass
class LLMContext:
    user_id: int
    kind: str
    info: RequestInfo
    session_id: int | None = None
    chat_id: int | None = None
    message_id: int | None = None
    client_request_id: str | None = None


@dataclass
class LLMCallResult:
    request_id: str
    status: str
    content: str
    reasoning_content: str
    prompt_tokens: int
    completion_tokens: int
    reasoning_tokens: int
    total_tokens: int
    finish_reason: str | None
    latency_ms: int
    time_to_first_token_ms: int | None
    http_status: int | None
    error_code: str | None
    error_message: str | None
    request_file: str
    response_file: str


class LLMCallError(Exception):
    def __init__(self, code: str, message: str, *, http_status: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


def _estimate_tokens(value: str) -> int:
    if not value:
        return 0
    return max(1, (len(value) + 3) // 4)


def _provider_name(settings: Settings) -> str:
    if settings.llm_use_stub:
        return "stub"
    host = urlparse(settings.llm_base_url).hostname or "openai-compatible"
    if "deepseek" in host:
        return "deepseek"
    return host


def _stub_content(kind: str, messages: list[dict[str, Any]]) -> str:
    last_user = ""
    for message in reversed(messages):
        if message.get("role") == "user":
            last_user = str(message.get("content", ""))
            break
    if kind == "inspiration":
        hint = last_user.strip()[:40]
        suggestions = [
            "Tell me more about that.",
            "What happens next?",
            f"I like where this is going — {hint}" if hint else "I have an idea.",
        ]
        return json.dumps({"items": suggestions}, ensure_ascii=False)
    if kind == "inner_thought":
        return "I hope they stay a little longer. There's something comforting about their presence."
    if kind == "continue":
        return " The moment stretches on, and neither of us wants to break it."
    if kind == "regenerate":
        return f"Stub reply (regenerate): {last_user[:90] or 'Hello again.'}"
    return f"Stub reply ({kind}): {last_user[:90] or 'Hello there.'}"


class LLMGateway:
    """Single gateway for every LLM call.

    Every call (success, error or cancellation) writes:
    - raw request JSON to data/requests/<user_id>/<request_id>/request.json
    - raw response JSON to data/requests/<user_id>/<request_id>/response.json
    - metadata (user, tokens, model, latency, IP/UA, files) to llm_requests
    """

    def __init__(self, settings: Settings, database: Database) -> None:
        self.settings = settings
        self.database = database

    async def stream_chat(
        self,
        context: LLMContext,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int = 2048,
        temperature: float = 0.8,
        on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> LLMCallResult:
        settings = self.settings
        request_id = uuid.uuid4().hex
        provider = _provider_name(settings)
        stub = settings.llm_use_stub
        base_url = "stub://local" if stub else settings.llm_base_url.rstrip("/")
        model = settings.llm_model or "stub"
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        rel_dir = f"{context.user_id}/{request_id}"
        request_rel = f"{rel_dir}/request.json"
        response_rel = f"{rel_dir}/response.json"
        request_path = settings.resolved_requests_dir / request_rel
        response_path = settings.resolved_requests_dir / response_rel
        request_path.parent.mkdir(parents=True, exist_ok=True)

        await asyncio.to_thread(
            request_path.write_text,
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        started_at = time.perf_counter()
        started_iso = utcnow_iso()
        await self._insert_pending(
            request_id=request_id,
            context=context,
            provider=provider,
            base_url=base_url,
            model=model,
            request_rel=request_rel,
            response_rel=response_rel,
            created_at=started_iso,
        )

        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        raw_chunks: list[Any] = []
        usage: dict[str, Any] | None = None
        finish_reason: str | None = None
        http_status: int | None = None
        first_token_ms: int | None = None
        status = "success"
        error_code: str | None = None
        error_message: str | None = None
        raw_error: Any = None

        try:
            if stub:
                full = _stub_content(context.kind, messages)
                chunks = re.findall(r"\S+\s*", full) or [full]
                for idx, chunk in enumerate(chunks):
                    if idx == 0:
                        first_token_ms = int((time.perf_counter() - started_at) * 1000)
                    raw_chunks.append(
                        {
                            "choices": [{"delta": {"content": chunk}, "index": 0}],
                            "stub": True,
                        }
                    )
                    content_parts.append(chunk)
                    if on_delta is not None:
                        await on_delta(chunk)
                finish_reason = "stop"
                http_status = 200
            else:
                url = base_url + "/chat/completions"
                headers = {
                    "Authorization": f"Bearer {settings.llm_api_key}",
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                }
                async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
                    async with client.stream(
                        "POST", url, headers=headers, json=payload
                    ) as response:
                        http_status = response.status_code
                        if response.status_code != 200:
                            body_bytes = await response.aread()
                            body_text = body_bytes.decode("utf-8", errors="replace")
                            raw_error = body_text[:4000]
                            raise LLMCallError(
                                "llm_http_error",
                                f"LLM provider returned HTTP {response.status_code}",
                                http_status=response.status_code,
                            )
                        async for line in response.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            raw = line[5:].strip()
                            if raw == "[DONE]":
                                break
                            if not raw:
                                continue
                            try:
                                obj = json.loads(raw)
                            except json.JSONDecodeError:
                                continue
                            raw_chunks.append(obj)
                            if isinstance(obj, dict):
                                if obj.get("usage"):
                                    usage = obj["usage"]
                                choices = obj.get("choices") or []
                                if choices and isinstance(choices[0], dict):
                                    choice = choices[0]
                                    if choice.get("finish_reason"):
                                        finish_reason = str(choice["finish_reason"])
                                    delta = choice.get("delta") or {}
                                    reasoning = delta.get("reasoning_content")
                                    if isinstance(reasoning, str) and reasoning:
                                        reasoning_parts.append(reasoning)
                                    piece = delta.get("content")
                                    if isinstance(piece, str) and piece:
                                        if first_token_ms is None:
                                            first_token_ms = int(
                                                (time.perf_counter() - started_at) * 1000
                                            )
                                        content_parts.append(piece)
                                        if on_delta is not None:
                                            await on_delta(piece)
                if finish_reason is None:
                    finish_reason = "stop"

        except asyncio.CancelledError:
            status = "cancelled"
            error_code = "cancelled"
            error_message = "Request cancelled by client"
            await self._finish(
                request_id=request_id,
                status=status,
                http_status=http_status,
                error_code=error_code,
                error_message=error_message,
                content="".join(content_parts),
                reasoning="".join(reasoning_parts),
                raw_chunks=raw_chunks,
                raw_error=raw_error,
                usage=usage,
                finish_reason=finish_reason,
                prompt_tokens=None,
                completion_tokens=None,
                reasoning_tokens=None,
                total_tokens=None,
                latency_ms=int((time.perf_counter() - started_at) * 1000),
                first_token_ms=first_token_ms,
                response_path=response_path,
                request_id_for_file=request_id,
                context=context,
            )
            raise
        except LLMCallError as exc:
            status = "error"
            error_code = exc.code
            error_message = exc.message
            http_status = exc.http_status or http_status
            prompt_t = _estimate_tokens(
                "".join(str(m.get("content", "")) for m in messages)
            )
            completion_t = _estimate_tokens("".join(content_parts))
            await self._finish(
                request_id=request_id,
                status=status,
                http_status=http_status,
                error_code=error_code,
                error_message=error_message,
                content="".join(content_parts),
                reasoning="".join(reasoning_parts),
                raw_chunks=raw_chunks,
                raw_error=raw_error,
                usage=usage,
                finish_reason=finish_reason,
                prompt_tokens=prompt_t,
                completion_tokens=completion_t,
                reasoning_tokens=0,
                total_tokens=prompt_t + completion_t,
                latency_ms=int((time.perf_counter() - started_at) * 1000),
                first_token_ms=first_token_ms,
                response_path=response_path,
                request_id_for_file=request_id,
                context=context,
            )
            raise
        except Exception as exc:  # network/timeout/parse failures
            status = "error"
            if isinstance(exc, httpx.TimeoutException):
                error_code = "llm_timeout"
                error_message = "LLM request timed out"
            elif isinstance(exc, httpx.HTTPError):
                error_code = "llm_network_error"
                error_message = f"LLM network error: {type(exc).__name__}"
            else:
                error_code = "llm_error"
                error_message = f"LLM error: {type(exc).__name__}"
            logger.warning("llm_call_failed kind=%s code=%s", context.kind, error_code)
            prompt_t = _estimate_tokens(
                "".join(str(m.get("content", "")) for m in messages)
            )
            completion_t = _estimate_tokens("".join(content_parts))
            await self._finish(
                request_id=request_id,
                status=status,
                http_status=http_status,
                error_code=error_code,
                error_message=error_message,
                content="".join(content_parts),
                reasoning="".join(reasoning_parts),
                raw_chunks=raw_chunks,
                raw_error=raw_error,
                usage=usage,
                finish_reason=finish_reason,
                prompt_tokens=prompt_t,
                completion_tokens=completion_t,
                reasoning_tokens=0,
                total_tokens=prompt_t + completion_t,
                latency_ms=int((time.perf_counter() - started_at) * 1000),
                first_token_ms=first_token_ms,
                response_path=response_path,
                request_id_for_file=request_id,
                context=context,
            )
            raise LLMCallError(error_code, error_message, http_status=http_status)

        content = "".join(content_parts)
        reasoning = "".join(reasoning_parts)
        prompt_tokens, completion_tokens, reasoning_tokens, total_tokens = (
            self._extract_usage(usage, messages, content, reasoning)
        )
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        await self._finish(
            request_id=request_id,
            status="success",
            http_status=http_status if http_status is not None else 200,
            error_code=None,
            error_message=None,
            content=content,
            reasoning=reasoning,
            raw_chunks=raw_chunks,
            raw_error=None,
            usage=usage,
            finish_reason=finish_reason,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            reasoning_tokens=reasoning_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
            first_token_ms=first_token_ms,
            response_path=response_path,
            request_id_for_file=request_id,
            context=context,
        )
        return LLMCallResult(
            request_id=request_id,
            status="success",
            content=content,
            reasoning_content=reasoning,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            reasoning_tokens=reasoning_tokens,
            total_tokens=total_tokens,
            finish_reason=finish_reason,
            latency_ms=latency_ms,
            time_to_first_token_ms=first_token_ms,
            http_status=http_status if http_status is not None else 200,
            error_code=None,
            error_message=None,
            request_file=request_rel,
            response_file=response_rel,
        )

    def _extract_usage(
        self,
        usage: dict[str, Any] | None,
        messages: list[dict[str, Any]],
        content: str,
        reasoning: str,
    ) -> tuple[int, int, int, int]:
        if usage:
            prompt = int(usage.get("prompt_tokens") or 0)
            completion = int(usage.get("completion_tokens") or 0)
            total = int(usage.get("total_tokens") or (prompt + completion))
            details = usage.get("completion_tokens_details") or {}
            reasoning_t = int(details.get("reasoning_tokens") or 0)
            if not prompt:
                prompt = _estimate_tokens(
                    "".join(str(m.get("content", "")) for m in messages)
                )
            if not completion:
                completion = _estimate_tokens(content + reasoning)
            if not total:
                total = prompt + completion
            return prompt, completion, reasoning_t, total
        prompt = _estimate_tokens("".join(str(m.get("content", "")) for m in messages))
        completion = _estimate_tokens(content + reasoning)
        reasoning_t = _estimate_tokens(reasoning) if reasoning else 0
        return prompt, completion, reasoning_t, prompt + completion

    async def _insert_pending(
        self,
        *,
        request_id: str,
        context: LLMContext,
        provider: str,
        base_url: str,
        model: str,
        request_rel: str,
        response_rel: str,
        created_at: str,
    ) -> None:
        info = context.info
        async with self.database.session_factory() as session:
            await session.execute(
                text(
                    "INSERT INTO llm_requests ("
                    "request_id, user_id, session_id, chat_id, message_id, client_request_id, "
                    "kind, provider, base_url, model, stream, status, ip, user_agent, cuid, "
                    "local_language, local_timezone, request_file, response_file, created_at"
                    ") VALUES ("
                    ":request_id, :user_id, :session_id, :chat_id, :message_id, :client_request_id, "
                    ":kind, :provider, :base_url, :model, 1, 'pending', :ip, :user_agent, :cuid, "
                    ":local_language, :local_timezone, :request_file, :response_file, :created_at)"
                ),
                {
                    "request_id": request_id,
                    "user_id": context.user_id,
                    "session_id": context.session_id,
                    "chat_id": context.chat_id,
                    "message_id": context.message_id,
                    "client_request_id": context.client_request_id,
                    "kind": context.kind,
                    "provider": provider,
                    "base_url": base_url,
                    "model": model,
                    "ip": info.ip,
                    "user_agent": info.user_agent,
                    "cuid": info.cuid,
                    "local_language": info.local_language,
                    "local_timezone": info.local_timezone,
                    "request_file": request_rel,
                    "response_file": response_rel,
                    "created_at": created_at,
                },
            )
            await session.commit()

    async def _finish(
        self,
        *,
        request_id: str,
        status: str,
        http_status: int | None,
        error_code: str | None,
        error_message: str | None,
        content: str,
        reasoning: str,
        raw_chunks: list[Any],
        raw_error: Any,
        usage: dict[str, Any] | None,
        finish_reason: str | None,
        prompt_tokens: int | None,
        completion_tokens: int | None,
        reasoning_tokens: int | None,
        total_tokens: int | None,
        latency_ms: int,
        first_token_ms: int | None,
        response_path,
        request_id_for_file: str,
        context: LLMContext,
    ) -> None:
        response_doc: dict[str, Any] = {
            "requestId": request_id_for_file,
            "kind": context.kind,
            "status": status,
            "httpStatus": http_status,
            "content": content,
            "reasoningContent": reasoning,
            "finishReason": finish_reason,
            "usage": usage,
            "raw": raw_chunks if raw_chunks else raw_error,
            "error": (
                {"code": error_code, "message": error_message} if error_code else None
            ),
        }
        try:
            response_path.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(
                response_path.write_text,
                json.dumps(response_doc, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            logger.exception("llm_response_file_write_failed request_id=%s", request_id)

        try:
            async with self.database.session_factory() as session:
                await session.execute(
                    text(
                        "UPDATE llm_requests SET status=:status, http_status=:http_status, "
                        "error_code=:error_code, error_message=:error_message, "
                        "prompt_tokens=:prompt_tokens, completion_tokens=:completion_tokens, "
                        "reasoning_tokens=:reasoning_tokens, total_tokens=:total_tokens, "
                        "finish_reason=:finish_reason, latency_ms=:latency_ms, "
                        "time_to_first_token_ms=:ttft, completed_at=:completed_at "
                        "WHERE request_id=:request_id"
                    ),
                    {
                        "status": status,
                        "http_status": http_status,
                        "error_code": error_code,
                        "error_message": error_message,
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "reasoning_tokens": reasoning_tokens,
                        "total_tokens": total_tokens,
                        "finish_reason": finish_reason,
                        "latency_ms": latency_ms,
                        "ttft": first_token_ms,
                        "completed_at": utcnow_iso(),
                        "request_id": request_id,
                    },
                )
                await session.commit()
        except Exception:
            logger.exception("llm_db_update_failed request_id=%s", request_id)


async def fetch_llm_request_row(
    session: AsyncSession, request_id: str
) -> dict[str, Any] | None:
    row = (
        await session.execute(
            text("SELECT * FROM llm_requests WHERE request_id=:rid"), {"rid": request_id}
        )
    ).mappings().first()
    return dict(row) if row else None
