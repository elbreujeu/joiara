import {
  ApiError,
  apiErrorFromPayload,
  apiFetch,
  clientContextHeaders,
  type ApiOptions,
} from "./client";
import { randomHex } from "../core/storage";

export interface SseEvent {
  id?: string;
  event?: string;
  data: string;
}

interface ParserState {
  buffer: string;
  eventName?: string;
  eventId?: string;
  dataLines: string[];
}

function dispatchEvent(state: ParserState): SseEvent | null {
  const event: SseEvent | null =
    state.dataLines.length > 0
      ? {
          data: state.dataLines.join("\n"),
          ...(state.eventName ? { event: state.eventName } : {}),
          ...(state.eventId ? { id: state.eventId } : {}),
        }
      : null;
  state.eventName = undefined;
  state.eventId = undefined;
  state.dataLines = [];
  return event;
}

function processLine(state: ParserState, rawLine: string): SseEvent | null {
  const line = rawLine.endsWith("\r") ? rawLine.slice(0, -1) : rawLine;
  if (line === "") return dispatchEvent(state);
  if (line.startsWith(":")) return null;
  const colon = line.indexOf(":");
  const field = colon === -1 ? line : line.slice(0, colon);
  let value = colon === -1 ? "" : line.slice(colon + 1);
  if (value.startsWith(" ")) value = value.slice(1);
  if (field === "event") state.eventName = value;
  else if (field === "data") state.dataLines.push(value);
  else if (field === "id") state.eventId = value;
  return null;
}

export async function* parseSseStream(
  stream: ReadableStream<Uint8Array>,
): AsyncGenerator<SseEvent> {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  const state: ParserState = { buffer: "", dataLines: [] };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      state.buffer += decoder.decode(value, { stream: true });
      let newlineIndex = state.buffer.indexOf("\n");
      while (newlineIndex !== -1) {
        const line = state.buffer.slice(0, newlineIndex);
        state.buffer = state.buffer.slice(newlineIndex + 1);
        const event = processLine(state, line);
        if (event) yield event;
        newlineIndex = state.buffer.indexOf("\n");
      }
    }
    state.buffer += decoder.decode();
    if (state.buffer.length > 0) {
      const line = state.buffer;
      state.buffer = "";
      const event = processLine(state, line);
      if (event) yield event;
    }
    const finalEvent = dispatchEvent(state);
    if (finalEvent) yield finalEvent;
  } finally {
    reader.releaseLock();
  }
}

export interface PostSseOptions {
  json?: unknown;
  headers?: HeadersInit;
  signal?: AbortSignal;
  method?: string;
}

function createRequestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `${randomHex(8)}-${randomHex(4)}-${randomHex(4)}-${randomHex(12)}`;
}

export async function* postSse(
  path: string,
  options: PostSseOptions = {},
): AsyncGenerator<SseEvent> {
  const headers = new Headers(clientContextHeaders());
  headers.set("Accept", "text/event-stream");
  headers.set("X-Request-Id", createRequestId());
  if (options.json !== undefined) headers.set("Content-Type", "application/json");
  if (options.headers) {
    new Headers(options.headers).forEach((value, key) => headers.set(key, value));
  }

  let response: Response;
  try {
    response = await fetch(path.startsWith("/api/") ? path : `/api/v1${path}`, {
      method: options.method ?? "POST",
      headers,
      body: options.json !== undefined ? JSON.stringify(options.json) : undefined,
      credentials: "include",
      signal: options.signal,
    });
  } catch (error) {
    if ((error as Error)?.name === "AbortError") throw error;
    throw new ApiError(0, "network_error", "Network request failed");
  }

  const requestId = response.headers.get("X-Request-Id") ?? undefined;
  const contentType = response.headers.get("content-type") ?? "";

  if (!response.ok || !contentType.includes("text/event-stream")) {
    const text = await response.text();
    let parsed: unknown;
    if (text) {
      try {
        parsed = JSON.parse(text);
      } catch {
        parsed = undefined;
      }
    }
    if (parsed !== undefined) {
      throw apiErrorFromPayload(response.status || 200, parsed, requestId);
    }
    if (!response.ok) {
      throw new ApiError(
        response.status,
        `http_${response.status}`,
        `Request failed (${response.status})`,
        undefined,
        requestId,
      );
    }
    throw new ApiError(
      0,
      "network-unexpected-response",
      "SSE request returned a non-stream response.",
      undefined,
      requestId,
    );
  }

  if (!response.body) {
    throw new ApiError(
      0,
      "network-unexpected-response",
      "SSE response has no body.",
      undefined,
      requestId,
    );
  }

  yield* parseSseStream(response.body);
}

// Keep apiFetch referenced for potential GET-SSE helpers/tests.
export { apiFetch };
export type { ApiOptions };
