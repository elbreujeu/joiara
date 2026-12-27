import { afterEach, describe, expect, it, vi } from "vitest";
import {
  claimCheckin,
  createOrder,
  getGemProducts,
  mockCompleteOrder,
} from "./economy-api";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

describe("economy-api", () => {
  it("fetches gem catalog", async () => {
    globalThis.fetch = vi.fn(async () =>
      json({ items: [{ productId: "gems_100" }], discountPercent: 20 }),
    ) as unknown as typeof fetch;
    const result = await getGemProducts();
    expect(result.discountPercent).toBe(20);
    expect(result.items[0].productId).toBe("gems_100");
  });

  it("creates an order and completes mock payment", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ orderId: "ord_1", status: "pending" }))
      .mockResolvedValueOnce(json({ orderId: "ord_1", status: "delivered" }));
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const order = await createOrder("gems_100", "req-1", {
      returnUrl: "http://localhost:5173/my/paywall",
    });
    expect(order.orderId).toBe("ord_1");
    const [url1, init1] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url1).toBe("/api/v1/payment/orders");
    expect(JSON.parse(String(init1.body))).toMatchObject({
      productId: "gems_100",
      clientRequestId: "req-1",
    });

    const paid = await mockCompleteOrder("ord_1");
    expect(paid.status).toBe("delivered");
    const [url2, init2] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(url2).toBe("/api/v1/payment/orders/ord_1/mock-complete");
    expect(init2.method).toBe("POST");
  });

  it("claims daily checkin", async () => {
    const fetchMock = vi.fn(async () =>
      json({ success: true, blueGems: 10, dailyCheckin: { currentDay: 1 } }),
    );
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    const res = await claimCheckin();
    expect(res.blueGems).toBe(10);
    expect((fetchMock.mock.calls[0] as unknown as [string])[0]).toBe(
      "/api/v1/me/checkin/claim",
    );
  });
});
