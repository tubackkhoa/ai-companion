import { describe, expect, it } from "vitest";

import { readSSE, SSEParser } from "./sse";

function streamOf(chunks: string[]): ReadableStream<Uint8Array> {
  const enc = new TextEncoder();
  return new ReadableStream({
    start(c) {
      chunks.forEach((x) => c.enqueue(enc.encode(x)));
      c.close();
    },
  });
}

describe("SSEParser", () => {
  it("parses events split across chunks", () => {
    const p = new SSEParser();
    expect(p.push("event: delta\ndata: {\"te")).toEqual([]);
    expect(p.push("xt\":\"Chào\"}\n\nevent: done\ndata: {}\n\n")).toEqual([
      { event: "delta", data: '{"text":"Chào"}', id: undefined },
      { event: "done", data: "{}", id: undefined },
    ]);
  });

  it("handles CRLF, comments, multi-line data and ids", () => {
    const p = new SSEParser();
    const out = p.push(": keepalive\r\n\r\nid: 7\r\nevent: delta\r\ndata: a\r\ndata: b\r\n\r\n");
    expect(out).toEqual([{ event: "delta", data: "a\nb", id: "7" }]);
  });

  it("flushes a trailing event without a blank line", () => {
    const p = new SSEParser();
    p.push("event: done\ndata: {}");
    expect(p.end()).toEqual([{ event: "done", data: "{}", id: undefined }]);
  });
});

describe("readSSE", () => {
  it("decodes multi-byte UTF-8 split across chunks", async () => {
    const bytes = new TextEncoder().encode('event: delta\ndata: {"text":"Mình nhớ"}\n\n');
    const split = 22; // inside a multi-byte character
    const stream = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(bytes.slice(0, split));
        c.enqueue(bytes.slice(split));
        c.close();
      },
    });
    const out = [];
    for await (const m of readSSE(stream)) out.push(m);
    expect(JSON.parse(out[0]!.data)).toEqual({ text: "Mình nhớ" });
  });

  it("yields all events in order", async () => {
    const out = [];
    for await (const m of readSSE(streamOf(["event: meta\ndata: {}\n\n", "event: delta\ndata: {\"text\":\"hi\"}\n\nevent: done\ndata: {}\n\n"]))) {
      out.push(m.event);
    }
    expect(out).toEqual(["meta", "delta", "done"]);
  });
});
