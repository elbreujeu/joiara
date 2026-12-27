import { afterEach, describe, expect, it, vi } from "vitest";
import { newClientRequestId, startChat, streamSendMessage } from "./chat-api";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function sseResponse(chunks: string[]): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { "content-type": "text/event-stream; charset=utf-8" },
  });
}

describe("chat-api", () => {
  it("posts chat start payload", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify({ chatId: 5 }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    const result = await startChat(1, false);
    expect(result.chatId).toBe(5);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/v1/chats");
    expect(init.method).toBe("POST");
    expect(init.body).toBe(JSON.stringify({ characterId: 1, createNew: false }));
  });

  it("streams typed SSE events from send message", async () => {
    globalThis.fetch = vi.fn(async () =>
      sseResponse([
        'event: start\ndata: {"type":"start","sendMessageId":12}\n\n',
        'event: delta\ndata: {"type":"delta","index":0,"content":"Hel"}\n\n',
        'event: delta\ndata: {"type":"delta","index":1,"content":"lo"}\n\n',
        'event: done\ndata: {"type":"done","sendMessageId":12,"message":{"content":"Hello"}}\n\n',
      ]),
    ) as unknown as typeof fetch;

    const events: Record<string, unknown>[] = [];
    await streamSendMessage(
      7,
      { content: "Hi", clientRequestId: "req-1" },
      { onEvent: (data) => events.push(data) },
    );
    expect(events.map((e) => e.type)).toEqual(["start", "delta", "delta", "done"]);
    expect(events[2].content).toBe("lo");
    const [url, init] = (globalThis.fetch as unknown as ReturnType<typeof vi.fn>).mock
      .calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/chats/7/messages/stream");
    expect((init.headers as Headers).get("Accept")).toBe("text/event-stream");
    expect(init.body).toBe(JSON.stringify({ content: "Hi", clientRequestId: "req-1" }));
  });

  it("surfaces pre-stream JSON errors as ApiError", async () => {
    globalThis.fetch = vi.fn(async () =>
      new Response(
        JSON.stringify({ error: { code: "insufficient_gems", message: "Not enough gems", data: { required: 4, balance: 0 } } }),
        { status: 402, headers: { "content-type": "application/json" } },
      ),
    ) as unknown as typeof fetch;

    await expect(
      streamSendMessage(7, { content: "Hi", clientRequestId: "req-2" }, { onEvent: () => {} }),
    ).rejects.toMatchObject({
      status: 402,
      code: "insufficient_gems",
      data: { required: 4, balance: 0 },
    });
  });

  it("generates unique client request ids", () => {
    const a = newClientRequestId();
    const b = newClientRequestId();
    expect(a).not.toBe(b);
    expect(a.length).toBeGreaterThan(8);
  });
});
