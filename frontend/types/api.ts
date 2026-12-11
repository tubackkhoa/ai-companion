// Mirrors backend/app/schemas (FastAPI OpenAPI). Keep in sync when the API changes.
export type Lang = "vi" | "en";
export type LangPref = "auto" | Lang;
export type ResponseMode = "text" | "voice" | "both";
export type Level = "low" | "medium" | "high";
export type MemoryKind = "profile" | "episodic" | "semantic";

export interface User {
  id: string;
  email: string;
  display_name: string | null;
  created_at: string;
}

export interface AuthOut {
  user: User;
  access_token: string;
  expires_in: number;
}

export interface Conversation {
  id: string;
  title: string | null;
  language: string | null;
  archived: boolean;
  message_count: number;
  created_at: string;
  last_message_at: string;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  language: string | null;
  modality: "text" | "voice";
  image_ids: string[];
  emotion: string | null;
  interrupted: boolean;
  metrics: Record<string, unknown> | null;
  created_at: string;
}

export interface ImageContext {
  caption: string;
  description?: string;
  objects?: string[];
  visible_text?: string;
}

export interface UploadedImage {
  id: string;
  conversation_id: string | null;
  mime_type: string;
  width: number;
  height: number;
  size_bytes: number;
  vision_status: string;
  vision_context: ImageContext | null;
  created_at: string;
}

export interface Memory {
  id: string;
  kind: MemoryKind;
  category: string | null;
  content: string;
  language: string | null;
  importance: number;
  confidence: number;
  status: string;
  source: string;
  source_conversation_id: string | null;
  event_at: string | null;
  expires_at: string | null;
  access_count: number;
  created_at: string;
  updated_at: string;
}

export interface MemorySearchHit {
  memory: Memory;
  score: number;
  similarity: number;
}

export interface Relationship {
  name?: string;
  relation?: string;
  [k: string]: unknown;
}

export interface Profile {
  preferred_name: string | null;
  address_form: string | null;
  language_pref: LangPref;
  interests: string[];
  hobbies: string[];
  goals: string[];
  relationships: Relationship[];
  preferences: Record<string, unknown>;
  communication_style: string | null;
  occupation: string | null;
  location: string | null;
  timezone: string | null;
  memory_enabled: boolean;
  retention_days: number | null;
}

export interface Personality {
  name: string;
  traits: string[];
  communication_style: string | null;
  warmth: number;
  humor: number;
  formality: number;
  expressiveness: number;
  preferred_language: LangPref;
  response_length: "short" | "medium" | "long";
  self_pronoun_vi: "mình" | "em" | "tớ" | "tôi" | "chị" | "anh";
  custom_instructions: string | null;
}

export interface VoiceSettings {
  voice: string | null;
  speed: number;
  response_mode: ResponseMode;
  stt_language: LangPref;
  interruption_sensitivity: Level;
  endpointing_patience: Level;
}

export interface Voice {
  id: string;
  name: string;
  gender?: string;
  accent?: string;
  style?: string;
  featured?: boolean;
}

export interface VoicesOut {
  voices: Voice[];
  default: string;
  available: boolean;
}

export interface LiveKitToken {
  token: string;
  url: string;
  room: string;
  conversation_id: string;
  identity: string;
}

// ── chat stream (SSE) events ──
export interface RecalledMemory {
  id: string;
  content: string;
  score: number;
}

export type ChatEvent =
  | {
      type: "meta";
      data: {
        user_message_id: string;
        language: string;
        reply_language: string;
        emotion: string;
        memories: RecalledMemory[];
        image_ids: string[];
      };
    }
  | { type: "delta"; data: { text: string } }
  | { type: "tool"; data: { name: string } }
  | { type: "done"; data: { metrics?: Record<string, number>; reply_language?: string } }
  | { type: "error"; data: { message: string; code?: string } };

// ── voice agent data-channel events (topic "companion.events") ──
export type AgentEvent =
  | { type: "memories"; items: RecalledMemory[] }
  | { type: "error"; code?: string; message: string }
  | { type: "turn_metrics"; metrics: Record<string, number> }
  | { type: "backchannel"; language?: string };
