"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { api } from "@/services/api";
import type { Conversation } from "@/types/api";

interface ConversationsState {
  conversations: Conversation[];
  loading: boolean;
  refresh: () => Promise<void>;
  create: () => Promise<Conversation>;
  remove: (id: string) => Promise<void>;
  rename: (id: string, title: string) => Promise<void>;
  /** Locally bump a conversation to the top after activity. */
  touch: (id: string, patch?: Partial<Conversation>) => void;
}

const Ctx = createContext<ConversationsState | null>(null);

export function ConversationsProvider({ children }: { children: ReactNode }) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      setConversations(await api.listConversations());
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const create = useCallback(async () => {
    const c = await api.createConversation();
    setConversations((cs) => [c, ...cs]);
    return c;
  }, []);

  const remove = useCallback(async (id: string) => {
    await api.deleteConversation(id);
    setConversations((cs) => cs.filter((c) => c.id !== id));
  }, []);

  const rename = useCallback(async (id: string, title: string) => {
    const c = await api.renameConversation(id, title);
    setConversations((cs) => cs.map((x) => (x.id === id ? c : x)));
  }, []);

  const touch = useCallback((id: string, patch: Partial<Conversation> = {}) => {
    setConversations((cs) => {
      const c = cs.find((x) => x.id === id);
      if (!c) return cs;
      const updated = { ...c, ...patch, last_message_at: new Date().toISOString() };
      return [updated, ...cs.filter((x) => x.id !== id)];
    });
  }, []);

  const value = useMemo(
    () => ({ conversations, loading, refresh, create, remove, rename, touch }),
    [conversations, loading, refresh, create, remove, rename, touch],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useConversations(): ConversationsState {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useConversations must be used inside <ConversationsProvider>");
  return ctx;
}
