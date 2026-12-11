// Typed client for the FastAPI backend. Platform-neutral: no DOM APIs beyond fetch/FormData, so it
// can be reused from React Native by passing `baseUrl` and a `getToken` (Bearer) instead of cookies.
import { readSSE } from "@/lib/sse";
import type {
  AuthOut,
  ChatEvent,
  Conversation,
  LiveKitToken,
  Memory,
  MemoryKind,
  MemorySearchHit,
  Message,
  Personality,
  Profile,
  ResponseMode,
  UploadedImage,
  User,
  VoiceSettings,
  VoicesOut,
} from "@/types/api";

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string,
  ) {
    super(detail);
    this.name = "ApiError";
  }
}

export interface ApiConfig {
  baseUrl?: string;
  /** Bearer token source (mobile). Web relies on httpOnly cookies instead. */
  getToken?: () => string | null;
  setToken?: (token: string | null) => void;
  fetch?: typeof fetch;
  /** Called when the session cannot be refreshed. */
  onUnauthorized?: () => void;
}

type Body = Record<string, unknown> | unknown[] | FormData | undefined;

// Endpoints where a 401 means "bad credentials", not "access token expired".
const NO_REFRESH = new Set(["/auth/login", "/auth/register", "/auth/refresh", "/auth/logout"]);

export class ApiClient {
  private refreshing: Promise<boolean> | null = null;

  constructor(private cfg: ApiConfig = {}) {}

  configure(patch: Partial<ApiConfig>): void {
    this.cfg = { ...this.cfg, ...patch };
  }

  private get f(): typeof fetch {
    return this.cfg.fetch ?? ((...a) => fetch(...a));
  }

  private async raw(method: string, path: string, body?: Body, signal?: AbortSignal): Promise<Response> {
    const headers: Record<string, string> = {};
    const token = this.cfg.getToken?.();
    if (token) headers.Authorization = `Bearer ${token}`;
    let payload: BodyInit | undefined;
    if (body instanceof FormData) payload = body;
    else if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      payload = JSON.stringify(body);
    }
    return this.f(`${this.cfg.baseUrl ?? ""}/api${path}`, {
      method,
      headers,
      body: payload,
      credentials: "same-origin",
      signal,
    });
  }

  /** Request with one transparent token refresh on 401. */
  async request(method: string, path: string, body?: Body, signal?: AbortSignal): Promise<Response> {
    let res = await this.raw(method, path, body, signal);
    if (res.status === 401 && !NO_REFRESH.has(path)) {
      if (await this.refresh()) res = await this.raw(method, path, body, signal);
      else this.cfg.onUnauthorized?.();
    }
    if (!res.ok) throw new ApiError(res.status, await errorDetail(res));
    return res;
  }

  private async json<T>(method: string, path: string, body?: Body): Promise<T> {
    const res = await this.request(method, path, body);
    return (res.status === 204 ? undefined : await res.json()) as T;
  }

  refresh(): Promise<boolean> {
    // single-flight: concurrent 401s share one refresh (refresh tokens are single-use)
    this.refreshing ??= this.raw("POST", "/auth/refresh")
      .then(async (r) => {
        if (!r.ok) return false;
        const data = (await r.json()) as AuthOut;
        this.cfg.setToken?.(data.access_token);
        return true;
      })
      .catch(() => false)
      .finally(() => {
        this.refreshing = null;
      });
    return this.refreshing;
  }

  // ── auth ──
  async login(email: string, password: string): Promise<User> {
    const out = await this.json<AuthOut>("POST", "/auth/login", { email, password });
    this.cfg.setToken?.(out.access_token);
    return out.user;
  }
  async register(email: string, password: string, display_name?: string): Promise<User> {
    const out = await this.json<AuthOut>("POST", "/auth/register", { email, password, display_name: display_name || null });
    this.cfg.setToken?.(out.access_token);
    return out.user;
  }
  async logout(): Promise<void> {
    await this.json<void>("POST", "/auth/logout").catch(() => undefined);
    this.cfg.setToken?.(null);
  }
  me = () => this.json<User>("GET", "/auth/me");

  // ── profile / settings ──
  getProfile = () => this.json<Profile>("GET", "/profile");
  updateProfile = (p: Partial<Profile>) => this.json<Profile>("PATCH", "/profile", p);
  getPersonality = () => this.json<Personality>("GET", "/personality");
  updatePersonality = (p: Partial<Personality>) => this.json<Personality>("PATCH", "/personality", p);
  getVoiceSettings = () => this.json<VoiceSettings>("GET", "/voice-settings");
  updateVoiceSettings = (p: Partial<VoiceSettings>) => this.json<VoiceSettings>("PATCH", "/voice-settings", p);
  listVoices = () => this.json<VoicesOut>("GET", "/voices");
  exportData = () => this.json<Record<string, unknown>>("GET", "/me/export");
  deleteAccount = () => this.json<void>("DELETE", "/me");

  // ── conversations ──
  listConversations = () => this.json<Conversation[]>("GET", "/conversations");
  createConversation = (title?: string) => this.json<Conversation>("POST", "/conversations", { title: title ?? null });
  getConversation = (id: string) => this.json<Conversation>("GET", `/conversations/${id}`);
  renameConversation = (id: string, title: string) => this.json<Conversation>("PATCH", `/conversations/${id}`, { title });
  deleteConversation = (id: string) => this.json<void>("DELETE", `/conversations/${id}`);
  listMessages = (id: string) => this.json<Message[]>("GET", `/conversations/${id}/messages`);

  /** Send a message and stream the reply. Resolves when the stream ends. */
  async *sendMessage(
    conversationId: string,
    body: { content: string; image_ids?: string[]; response_mode?: ResponseMode },
    signal?: AbortSignal,
  ): AsyncGenerator<ChatEvent> {
    const res = await this.request("POST", `/conversations/${conversationId}/messages`, body, signal);
    if (!res.body) throw new ApiError(500, "empty response stream");
    for await (const msg of readSSE(res.body)) {
      try {
        yield { type: msg.event, data: JSON.parse(msg.data) } as ChatEvent;
      } catch {
        // ignore malformed events
      }
    }
  }

  // ── images ──
  uploadImage(file: Blob, filename: string, conversationId?: string): Promise<UploadedImage> {
    const form = new FormData();
    form.append("file", file, filename);
    if (conversationId) form.append("conversation_id", conversationId);
    return this.json<UploadedImage>("POST", "/images", form);
  }
  imageMeta = (id: string) => this.json<UploadedImage>("GET", `/images/${id}/meta`);
  imageUrl = (id: string) => `${this.cfg.baseUrl ?? ""}/api/images/${id}`;
  deleteImage = (id: string) => this.json<void>("DELETE", `/images/${id}`);

  // ── memories ──
  listMemories = (kind?: MemoryKind) => this.json<Memory[]>("GET", `/memories${kind ? `?kind=${kind}` : ""}`);
  searchMemories = (q: string) => this.json<MemorySearchHit[]>("GET", `/memories/search?q=${encodeURIComponent(q)}`);
  createMemory = (m: { kind: MemoryKind; content: string; importance?: number }) => this.json<Memory>("POST", "/memories", m);
  updateMemory = (id: string, m: { content?: string; importance?: number; kind?: MemoryKind }) =>
    this.json<Memory>("PATCH", `/memories/${id}`, m);
  deleteMemory = (id: string) => this.json<void>("DELETE", `/memories/${id}`);
  deleteAllMemories = () => this.json<{ deleted: number }>("DELETE", "/memories?confirm=true");

  // ── voice ──
  livekitToken = (conversationId?: string) =>
    this.json<LiveKitToken>("POST", "/livekit/token", { conversation_id: conversationId ?? null });
  async speech(text: string, signal?: AbortSignal): Promise<Blob> {
    const res = await this.request("POST", "/speech", { text }, signal);
    return res.blob();
  }
}

async function errorDetail(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) {
      return body.detail.map((d: { msg?: string }) => d.msg ?? "invalid").join("; ");
    }
  } catch {
    // not JSON
  }
  return res.statusText || `HTTP ${res.status}`;
}

export const api = new ApiClient();
