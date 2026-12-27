import { afterEach, describe, expect, it, vi } from "vitest";
import {
  getInvitationDetail,
  readNotification,
  redeemInvitation,
  surveyCheck,
  surveySubmit,
} from "./engagement-api";
import {
  adminCreateNotification,
  adminLlmRequestDetail,
  adminOverview,
} from "../admin/admin-api";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
}

describe("engagement-api", () => {
  it("invokes invitation endpoints", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ inviteCard: { invitationCode: "ABC123" } }))
      .mockResolvedValueOnce(json({ receivedGems: 20, redGemsBalanceAfter: 120 }));
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const detail = await getInvitationDetail();
    expect(detail.inviteCard.invitationCode).toBe("ABC123");
    await redeemInvitation("abc123");
    const [url, init] = fetchMock.mock.calls[1] as unknown as [string, RequestInit];
    expect(url).toBe("/api/v1/invitations/redeem");
    expect(JSON.parse(String(init.body))).toEqual({ invitationCode: "abc123" });
  });

  it("marks notifications read with POST", async () => {
    const fetchMock = vi.fn(async () => json({ recipientId: 7, title: "Hi" }));
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    const detail = await readNotification(7);
    expect(detail.title).toBe("Hi");
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/v1/notifications/7/read");
    expect(init.method).toBe("POST");
  });

  it("checks and submits surveys", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ show: true, surveyId: 1 }))
      .mockResolvedValueOnce(json({ submitted: true, tail: { title: "Thank you!" } }));
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    const check = await surveyCheck();
    expect(check.surveyId).toBe(1);
    const submitted = await surveySubmit(1, [{ questionId: "q1", answerId: "a1" }]);
    expect(submitted.submitted).toBe(true);
    expect((fetchMock.mock.calls[1] as unknown as [string])[0]).toBe("/api/v1/surveys/1/submit");
  });
});

describe("admin-api", () => {
  it("sends the admin token header", async () => {
    const store: Record<string, string> = {};
    (globalThis as unknown as { localStorage: unknown }).localStorage = {
      getItem: (key: string) => store[key] ?? null,
      setItem: (key: string, value: string) => {
        store[key] = value;
      },
      removeItem: (key: string) => {
        delete store[key];
      },
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ users: 1 }))
      .mockResolvedValueOnce(json({ metadata: {}, request: {}, response: {} }))
      .mockResolvedValueOnce(json({ notificationId: 1, recipientCount: 2 }));
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    store["joiara.adminToken"] = "dev-admin-token-change-me";

    await adminOverview();
    let headers = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1].headers as Headers;
    expect(headers.get("X-Admin-Token")).toBe("dev-admin-token-change-me");

    // Simulate token storage and check header again
    store["joiara.adminToken"] = "secret-token";
    await adminLlmRequestDetail("req-1");
    headers = (fetchMock.mock.calls[1] as unknown as [string, RequestInit])[1].headers as Headers;
    expect(headers.get("X-Admin-Token")).toBe("secret-token");

    await adminCreateNotification({ title: "T", body: "B", category: "announcements", broadcast: true });
    const [url, init] = fetchMock.mock.calls[2] as unknown as [string, RequestInit];
    expect(url).toBe("/api/v1/admin/notifications");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toMatchObject({ title: "T", broadcast: true });
    delete (globalThis as unknown as { localStorage?: unknown }).localStorage;
  });
});
