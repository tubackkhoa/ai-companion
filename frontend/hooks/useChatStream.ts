"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, api } from "@/services/api";
import type { Message, RecalledMemory, ResponseMode } from "@/types/api";

export interface ChatMessage extends Message {
  pending?: boolean;
  streaming?: boolean;
  failed?: boolean;
  recalled?: RecalledMemory[];
  toolsUsed?: string[];
}

const tempId = () => `tmp-${Math.random().toString(36).slice(2, 10)}`;

function draft(conversationId: string, role: Message["role"], content: string, extra: Partial<ChatMessage> = {}): ChatMessage {
  return {
    id: tempId(),
    conversation_id: conversationId,
    role,
    content,
    language: null,
    modality: "text",
    image_ids: [],
    emotion: null,
    interrupted: false,
    metrics: null,
    created_at: new Date().toISOString(),
    ...extra,
  };
}

export function useChatStream(conversationId: string | null, opts: { onReplyDone?: (text: string) => void } = {}) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  // ChatView is keyed by conversation id, so this hook mounts fresh per conversation.
  const [loading, setLoading] = useState(!!conversationId);
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const onDone = useRef(opts.onReplyDone);
  useEffect(() => {
    onDone.current = opts.onReplyDone;
  });

  const reload = useCallback(async () => {
    if (!conversationId) return;
    const msgs = await api.listMessages(conversationId);
    setMessages(msgs.filter((m) => m.role === "user" || m.role === "assistant"));
  }, [conversationId]);

  useEffect(() => {
    if (!conversationId) return;
    let alive = true;
    api
      .listMessages(conversationId)
      .then((msgs) => alive && setMessages(msgs.filter((m) => m.role === "user" || m.role === "assistant")))
      .catch((e: unknown) => alive && setError(e instanceof Error ? e.message : "Failed to load messages"))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
      abortRef.current?.abort();
    };
  }, [conversationId]);

  const stop = useCallback(() => abortRef.current?.abort(), []);

  const send = useCallback(
    async (content: string, imageIds: string[] = [], responseMode: ResponseMode = "text", cid = conversationId) => {
      if (!cid || (!content.trim() && !imageIds.length)) return;
      setError(null);
      const userMsg = draft(cid, "user", content, { image_ids: imageIds, pending: true });
      const reply = draft(cid, "assistant", "", { streaming: true });
      setMessages((ms) => [...ms, userMsg, reply]);
      setStreaming(true);
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      const patchReply = (fn: (m: ChatMessage) => ChatMessage) =>
        setMessages((ms) => ms.map((m) => (m.id === reply.id ? fn(m) : m)));
      let text = "";
      try {
        for await (const ev of api.sendMessage(cid, { content, image_ids: imageIds, response_mode: responseMode }, ctrl.signal)) {
          if (ev.type === "meta") {
            setMessages((ms) =>
              ms.map((m) =>
                m.id === userMsg.id
                  ? { ...m, id: ev.data.user_message_id, pending: false, language: ev.data.language }
                  : m.id === reply.id
                    ? { ...m, recalled: ev.data.memories, language: ev.data.reply_language }
                    : m,
              ),
            );
          } else if (ev.type === "delta") {
            text += ev.data.text;
            patchReply((m) => ({ ...m, content: text }));
          } else if (ev.type === "tool") {
            patchReply((m) => ({ ...m, toolsUsed: [...(m.toolsUsed ?? []), ev.data.name] }));
          } else if (ev.type === "error") {
            text = text || ev.data.message;
            patchReply((m) => ({ ...m, content: text, failed: true }));
          } else if (ev.type === "done") {
            patchReply((m) => ({ ...m, metrics: ev.data.metrics ?? null }));
          }
        }
        patchReply((m) => ({ ...m, streaming: false }));
        if (text) onDone.current?.(text);
      } catch (e) {
        const aborted = ctrl.signal.aborted;
        patchReply((m) => ({ ...m, streaming: false, interrupted: aborted || m.interrupted }));
        setMessages((ms) => ms.map((m) => (m.id === userMsg.id ? { ...m, pending: false } : m)));
        if (!aborted) {
          setError(e instanceof ApiError && e.status === 429 ? "Slow down a little — too many messages." : "Couldn't reach Mai. Check your connection and try again.");
          setMessages((ms) => ms.filter((m) => !(m.id === reply.id && !m.content)));
        }
      } finally {
        setStreaming(false);
        abortRef.current = null;
      }
    },
    [conversationId],
  );

  return { messages, setMessages, loading, streaming, error, send, stop, reload };
}
