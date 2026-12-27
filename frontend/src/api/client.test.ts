import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, apiFetch, clientContextHeaders } from "./client";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function jsonResponse(
  body: unknown,
  init: ResponseInit & { requestId?: string } = {},
): Response {
  const headers = new Headers(init.headers);
  headers.set("content-type", "application/json");
  if (init.requestId) headers.set("X-Request-Id", init.requestId);
  return new Response(JSON.stringify(body), { status: init.status ?? 200, headers });
}

describe("apiFetch", () => {
  it("sends API v1 path, credentials and client context headers", async () => {
    const fetchMock = vi.fn(async () => jsonResponse({ status: "ok" }));
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const data = await api.get<{ status: string }>("/health");
    expect(data).toEqual({ status: "ok" });

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/v1/health");
    expect(init.method).toBe("GET");
    expect(init.credentials).toBe("include");
    const headers = init.headers as Headers;
    expect(headers.get("Accept")).toBe("application/json");
    expect(headers.get("X-Request-Id")).toBeTruthy();
    expect(headers.get("X-Client-CUID")).toMatch(/^[0-9a-f]{32}$/);
    expect(headers.get("X-Client-Language")).toBeTruthy();
    expect(headers.get("X-Client-Timezone")).toBeTruthy();
  });

  it("serializes JSON bodies on POST", async () => {
    const fetchMock = vi.fn(async () => jsonResponse({ ok: true }));
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    await api.post("/auth/password/login", { email: "a@b.co", password: "secret" });
    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(init.method).toBe("POST");
    expect((init.headers as Headers).get("Content-Type")).toBe("application/json");
    expect(init.body).toBe(JSON.stringify({ email: "a@b.co", password: "secret" }));
  });

  it("maps error envelopes to ApiError", async () => {
    globalThis.fetch = vi.fn(async () =>
      jsonResponse(
        { error: { code: "unauthorized", message: "Authentication required" } },
        { status: 401, requestId: "req-1" },
      ),
    ) as unknown as typeof fetch;

    try {
      await api.get("/me");
      expect.fail("expected error");
    } catch (error) {
      expect(error).toBeInstanceOf(ApiError);
      const apiError = error as ApiError;
      expect(apiError.status).toBe(401);
      expect(apiError.code).toBe("unauthorized");
      expect(apiError.message).toBe("Authentication required");
      expect(apiError.requestId).toBe("req-1");
      expect(apiError.isUnauthorized).toBe(true);
    }
  });

  it("preserves validation fields", async () => {
    globalThis.fetch = vi.fn(async () =>
      jsonResponse(
        {
          error: {
            code: "validation_error",
            message: "Invalid request",
            fields: { email: "value is not a valid email address" },
          },
        },
        { status: 422 },
      ),
    ) as unknown as typeof fetch;

    await expect(apiFetch("/x")).rejects.toMatchObject({
      status: 422,
      code: "validation_error",
      fields: { email: "value is not a valid email address" },
    });
  });

  it("exposes structured error data (e.g. login conflict)", async () => {
    globalThis.fetch = vi.fn(async () =>
      jsonResponse(
        {
          error: {
            code: "login_method_conflict",
            message: "This email is linked to google sign-in.",
            data: { email: "a@b.co", lastLoginMethod: "google" },
          },
        },
        { status: 409 },
      ),
    ) as unknown as typeof fetch;

    await expect(apiFetch("/x")).rejects.toMatchObject({
      status: 409,
      code: "login_method_conflict",
      data: { email: "a@b.co", lastLoginMethod: "google" },
    });
  });

  it("handles non-JSON HTTP errors", async () => {
    globalThis.fetch = vi.fn(async () => new Response("boom", { status: 500 })) as unknown as typeof fetch;
    await expect(api.get("/x")).rejects.toMatchObject({
      status: 500,
      code: "http_500",
    });
  });

  it("wraps network failures", async () => {
    globalThis.fetch = vi.fn(async () => {
      throw new TypeError("failed to fetch");
    }) as unknown as typeof fetch;
    await expect(api.get("/x")).rejects.toMatchObject({
      status: 0,
      code: "network_error",
    });
  });

  it("rethrows abort errors", async () => {
    const abortError = new DOMException("aborted", "AbortError");
    globalThis.fetch = vi.fn(async () => {
      throw abortError;
    }) as unknown as typeof fetch;
    await expect(api.get("/x")).rejects.toBe(abortError);
  });

  it("returns undefined for 204 responses", async () => {
    globalThis.fetch = vi.fn(async () => new Response(null, { status: 204 })) as unknown as typeof fetch;
    await expect(api.delete("/x")).resolves.toBeUndefined();
  });

  it("rejects invalid JSON on success", async () => {
    globalThis.fetch = vi.fn(async () =>
      new Response("<html>oops</html>", { status: 200 }),
    ) as unknown as typeof fetch;
    await expect(api.get("/x")).rejects.toMatchObject({
      code: "invalid_response",
    });
  });
});

describe("clientContextHeaders", () => {
  it("includes a 32-hex cuid", () => {
    const headers = clientContextHeaders();
    expect(headers["X-Client-CUID"]).toMatch(/^[0-9a-f]{32}$/);
  });
});
