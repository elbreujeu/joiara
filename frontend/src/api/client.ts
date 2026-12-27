import { getClientCuid, randomHex } from "../core/storage";

export interface ApiErrorFields {
  [field: string]: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields?: ApiErrorFields;
  readonly requestId?: string;
  readonly data?: Record<string, unknown>;

  constructor(
    status: number,
    code: string,
    message: string,
    fields?: ApiErrorFields,
    requestId?: string,
    data?: Record<string, unknown>,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fields = fields;
    this.requestId = requestId;
    this.data = data;
    Object.setPrototypeOf(this, ApiError.prototype);
  }

  get isUnauthorized(): boolean {
    return this.status === 401 || this.code === "unauthorized";
  }
}

interface ErrorEnvelope {
  error?: {
    code?: unknown;
    message?: unknown;
    fields?: unknown;
    data?: unknown;
  };
}

export function apiErrorFromPayload(
  status: number,
  payload: unknown,
  requestId?: string,
): ApiError {
  const env = (payload ?? {}) as ErrorEnvelope;
  const err = env.error;
  const code = typeof err?.code === "string" ? err.code : `http_${status}`;
  const message = typeof err?.message === "string" ? err.message : `Request failed (${status})`;
  const fields =
    err?.fields && typeof err.fields === "object"
      ? (err.fields as ApiErrorFields)
      : undefined;
  const data =
    err?.data && typeof err.data === "object"
      ? (err.data as Record<string, unknown>)
      : undefined;
  return new ApiError(status, code, message, fields, requestId, data);
}

function createRequestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `${randomHex(8)}-${randomHex(4)}-${randomHex(4)}-${randomHex(12)}`;
}

export function clientContextHeaders(): Record<string, string> {
  const language =
    (typeof navigator !== "undefined" && navigator.language) || "en";
  let timezone = "UTC";
  try {
    timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    // ignore
  }
  return {
    "X-Client-CUID": getClientCuid(),
    "X-Client-Language": language,
    "X-Client-Timezone": timezone,
  };
}

export interface ApiOptions extends Omit<RequestInit, "body" | "headers"> {
  json?: unknown;
  body?: BodyInit | null;
  headers?: HeadersInit;
}

function apiUrl(path: string): string {
  if (path.startsWith("/api/")) return path;
  return `/api/v1${path.startsWith("/") ? path : `/${path}`}`;
}

export async function apiFetch<T = unknown>(
  path: string,
  options: ApiOptions = {},
): Promise<T> {
  const { json, headers, body: rawBody, ...rest } = options;
  const finalHeaders = new Headers(clientContextHeaders());
  finalHeaders.set("Accept", "application/json");
  finalHeaders.set("X-Request-Id", createRequestId());
  if (headers) {
    new Headers(headers).forEach((value, key) => finalHeaders.set(key, value));
  }

  let body: BodyInit | null | undefined = rawBody;
  if (json !== undefined) {
    if (!finalHeaders.has("Content-Type")) {
      finalHeaders.set("Content-Type", "application/json");
    }
    body = JSON.stringify(json);
  }

  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      ...rest,
      headers: finalHeaders,
      body: body ?? null,
      credentials: rest.credentials ?? "include",
    });
  } catch (error) {
    if ((error as Error)?.name === "AbortError") throw error;
    throw new ApiError(0, "network_error", "Network request failed");
  }

  const requestId = response.headers.get("X-Request-Id") ?? undefined;
  const text = await response.text();
  let parsed: unknown;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = undefined;
    }
  }

  if (!response.ok) {
    if (parsed !== undefined) {
      throw apiErrorFromPayload(response.status, parsed, requestId);
    }
    throw new ApiError(
      response.status,
      `http_${response.status}`,
      `Request failed (${response.status})`,
      undefined,
      requestId,
    );
  }

  if (response.status === 204 || !text) {
    return undefined as T;
  }
  if (parsed === undefined) {
    throw new ApiError(
      0,
      "invalid_response",
      "Server returned an invalid response",
      undefined,
      requestId,
    );
  }
  return parsed as T;
}

export const api = {
  get<T = unknown>(path: string, options: Omit<ApiOptions, "method" | "json" | "body"> = {}) {
    return apiFetch<T>(path, { ...options, method: "GET" });
  },
  post<T = unknown>(path: string, json?: unknown, options: Omit<ApiOptions, "method" | "json"> = {}) {
    return apiFetch<T>(path, { ...options, method: "POST", json });
  },
  put<T = unknown>(path: string, json?: unknown, options: Omit<ApiOptions, "method" | "json"> = {}) {
    return apiFetch<T>(path, { ...options, method: "PUT", json });
  },
  patch<T = unknown>(path: string, json?: unknown, options: Omit<ApiOptions, "method" | "json"> = {}) {
    return apiFetch<T>(path, { ...options, method: "PATCH", json });
  },
  delete<T = unknown>(path: string, options: Omit<ApiOptions, "method" | "json"> = {}) {
    return apiFetch<T>(path, { ...options, method: "DELETE" });
  },
};
