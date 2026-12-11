import { describe, expect, it, vi } from "vitest";

import { ApiClient, ApiError } from "./api";

function json(status: number, body: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

describe("ApiClient", () => {
  it("refreshes once on 401 and retries", async () => {
    const calls: string[] = [];
    let authed = false;
    const fetchMock = vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
      const u = String(url);
      calls.push(`${init?.method} ${u}`);
      if (u.endsWith("/auth/refresh")) {
        authed = true;
        return json(200, { access_token: "new", expires_in: 900, user: {} });
      }
      return authed ? json(200, []) : json(401, { detail: "Not authenticated" });
    });
    const api = new ApiClient({ fetch: fetchMock as unknown as typeof fetch });
    // two concurrent requests share a single refresh (refresh tokens are single-use)
    const [a, b] = await Promise.all([api.listConversations(), api.listMemories()]);
    expect(a).toEqual([]);
    expect(b).toEqual([]);
    expect(calls.filter((c) => c.endsWith("/auth/refresh"))).toHaveLength(1);
  });

  it("calls onUnauthorized when refresh fails", async () => {
    const onUnauthorized = vi.fn();
    const fetchMock = vi.fn(async () => json(401, { detail: "nope" }));
    const api = new ApiClient({ fetch: fetchMock as unknown as typeof fetch, onUnauthorized });
    await expect(api.me()).rejects.toBeInstanceOf(ApiError);
    expect(onUnauthorized).toHaveBeenCalledOnce();
  });

  it("surfaces FastAPI validation errors", async () => {
    const fetchMock = vi.fn(async () => json(422, { detail: [{ msg: "String should have at least 8 characters" }] }));
    const api = new ApiClient({ fetch: fetchMock as unknown as typeof fetch });
    await expect(api.register("a@b.co", "short")).rejects.toMatchObject({ status: 422, detail: "String should have at least 8 characters" });
  });

  it("sends Bearer tokens when configured (mobile) and stores refreshed tokens", async () => {
    let token: string | null = "t1";
    const seen: (string | undefined)[] = [];
    const fetchMock = vi.fn(async (_url: string | URL | Request, init?: RequestInit) => {
      seen.push((init?.headers as Record<string, string>).Authorization);
      return json(200, { user: { id: "u" }, access_token: "t2", expires_in: 900 });
    });
    const api = new ApiClient({ fetch: fetchMock as unknown as typeof fetch, baseUrl: "https://example.test", getToken: () => token, setToken: (t) => (token = t) });
    await api.login("a@b.co", "password1");
    expect(seen[0]).toBe("Bearer t1");
    expect(token).toBe("t2");
    expect(String(fetchMock.mock.calls[0]![0])).toBe("https://example.test/api/auth/login");
  });

  it("streams chat events from SSE", async () => {
    const body = [
      'event: meta\ndata: {"user_message_id":"m1","language":"vi","reply_language":"vi","emotion":"neutral","memories":[],"image_ids":[]}\n\n',
      'event: delta\ndata: {"text":"Chào "}\n\n',
      'event: delta\ndata: {"text":"bạn!"}\n\n',
      'event: done\ndata: {"metrics":{"llm_ttft_ms":420}}\n\n',
    ].join("");
    const fetchMock = vi.fn(async () => new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } }));
    const api = new ApiClient({ fetch: fetchMock as unknown as typeof fetch });
    let text = "";
    const types: string[] = [];
    for await (const ev of api.sendMessage("c1", { content: "Chào" })) {
      types.push(ev.type);
      if (ev.type === "delta") text += ev.data.text;
    }
    expect(types).toEqual(["meta", "delta", "delta", "done"]);
    expect(text).toBe("Chào bạn!");
    const init = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(JSON.parse(String(init[1].body))).toEqual({ content: "Chào" });
  });
});
