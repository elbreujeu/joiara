import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./client";
import { parseSseStream, postSse, type SseEvent } from "./sse";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function streamFromChunks(chunks: Array<string | Uint8Array>): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(typeof chunk === "string" ? encoder.encode(chunk) : chunk);
      }
      controller.close();
    },
  });
}

async function collect(stream: ReadableStream<Uint8Array>): Promise<SseEvent[]> {
  const events: SseEvent[] = [];
  for await (const event of parseSseStream(stream)) events.push(event);
  return events;
}

describe("parseSseStream", () => {
  it("parses event/id/data fields and ignores comments", async () => {
    const events = await collect(
      streamFromChunks([
        ": ping\n\n",
        "id: 1\nevent: delta\ndata: {\"content\":\"hi\"}\n\n",
        "data: plain\n\n",
      ]),
    );
    expect(events).toEqual([
      { id: "1", event: "delta", data: '{"content":"hi"}' },
      { data: "plain" },
    ]);
  });

  it("handles CRLF split across chunks and multi-line data", async () => {
    const events = await collect(
      streamFromChunks([
        "event: message\r",
        "\ndata: line1\r\ndata: line2\r\n\r",
        "\n",
      ]),
    );
    expect(events).toEqual([
      { event: "message", data: "line1\nline2" },
    ]);
  });

  it("handles JSON split across arbitrary chunk boundaries", async () => {
    const json = 'data: {"type":"delta","content":"héllo 🌍"}\n\n';
    const encoder = new TextEncoder();
    const bytes = encoder.encode(json);
    const chunks: Uint8Array[] = [];
    for (let i = 0; i < bytes.length; i += 3) chunks.push(bytes.slice(i, i + 3));
    const events = await collect(streamFromChunks(chunks));
    expect(events).toHaveLength(1);
    expect(JSON.parse(events[0].data)).toEqual({ type: "delta", content: "héllo 🌍" });
  });

  it("flushes a final event without trailing blank line", async () => {
    const events = await collect(streamFromChunks(["data: last"]));
    expect(events).toEqual([{ data: "last" }]);
  });

  it("ignores empty data-only frames and handles colon-less fields", async () => {
    const events = await collect(streamFromChunks(["\n\n", "data\n\n"]));
    expect(events).toEqual([{ data: "" }]);
  });

  it("handles fields with no space after colon and extra spaces preserved", async () => {
    const events = await collect(
      streamFromChunks(["data:a\ndata:  b\n\n"]),
    );
    expect(events).toEqual([{ data: "a\n b" }]);
  });
});

describe("postSse", () => {
  it("streams events from an SSE response", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(streamFromChunks(['event: delta\ndata: {"x":1}\n\n']), {
        status: 200,
        headers: { "content-type": "text/event-stream; charset=utf-8" },
      }),
    );
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const events: SseEvent[] = [];
    for await (const event of postSse("/messages/1/stream", { json: { content: "hi" } })) {
      events.push(event);
    }
    expect(events).toEqual([{ event: "delta", data: '{"x":1}' }]);

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/v1/messages/1/stream");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    const headers = init.headers as Headers;
    expect(headers.get("Accept")).toBe("text/event-stream");
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(init.body).toBe(JSON.stringify({ content: "hi" }));
  });

  it("maps JSON error envelopes before streaming", async () => {
    globalThis.fetch = vi.fn(async () =>
      new Response(
        JSON.stringify({ error: { code: "insufficient_gems", message: "Not enough gems" } }),
        { status: 402, headers: { "content-type": "application/json" } },
      ),
    ) as unknown as typeof fetch;

    const iterator = postSse("/messages/stream", { json: {} });
    await expect(iterator.next()).rejects.toMatchObject({
      status: 402,
      code: "insufficient_gems",
      message: "Not enough gems",
    });
  });

  it("rejects a 200 JSON response instead of SSE", async () => {
    globalThis.fetch = vi.fn(async () =>
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    ) as unknown as typeof fetch;

    const iterator = postSse("/messages/stream", { json: {} });
    await expect(iterator.next()).rejects.toMatchObject({
      code: "http_200",
    });
  });

  it("wraps network errors as ApiError", async () => {
    globalThis.fetch = vi.fn(async () => {
      throw new TypeError("offline");
    }) as unknown as typeof fetch;
    const iterator = postSse("/messages/stream", { json: {} });
    await expect(iterator.next()).rejects.toBeInstanceOf(ApiError);
  });

  it("rethrows AbortError", async () => {
    const abortError = new DOMException("aborted", "AbortError");
    globalThis.fetch = vi.fn(async () => {
      throw abortError;
    }) as unknown as typeof fetch;
    const iterator = postSse("/messages/stream", { json: {} });
    await expect(iterator.next()).rejects.toBe(abortError);
  });
});
