"use client";

import { AudioLines, Menu } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import { toast } from "sonner";

import { useShell } from "@/components/AppShell";
import { Composer, type ComposerHandle } from "@/components/chat/Composer";
import { MessageBubble } from "@/components/chat/MessageBubble";
import { stashFirstMessage, takeFirstMessage } from "@/components/chat/pending";
import { VoicePanel } from "@/components/voice/VoicePanel";
import { Button } from "@/components/ui/button";
import { useChatStream } from "@/hooks/useChatStream";
import { useConversations } from "@/hooks/useConversations";
import { useSpeech } from "@/hooks/useSpeech";
import { cn } from "@/lib/cn";
import { api } from "@/services/api";
import type { ResponseMode } from "@/types/api";

const SUGGESTIONS = [
  "Hôm nay của mình hơi mệt…",
  "Tell me something nice to start my day",
  "Mình đang học tiếng Anh, nói chuyện với mình nha",
  "Gợi ý cho mình một món ăn tối đơn giản",
];

export function ChatView({ conversationId }: { conversationId: string | null }) {
  const router = useRouter();
  const params = useSearchParams();
  const debug = params.get("debug") === "1";
  const { openSidebar } = useShell();
  const { conversations, create, touch, refresh } = useConversations();
  const [responseMode, setResponseMode] = useState<ResponseMode>("text");
  const [voiceOpen, setVoiceOpen] = useState(params.get("voice") === "1");
  const [dragging, setDragging] = useState(false);
  const composerRef = useRef<ComposerHandle>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const speech = useSpeech();

  useEffect(() => {
    api
      .getVoiceSettings()
      .then((v) => setResponseMode(v.response_mode))
      .catch(() => undefined);
  }, []);

  const { messages, loading, streaming, error, send, stop, reload } = useChatStream(conversationId, {
    onReplyDone: (text) => {
      if (responseMode !== "text" && !voiceOpen) void speech.speak(text);
      // the worker sets a title after the first exchange
      if (conversationId) setTimeout(() => void refresh(), 4000);
    },
  });

  // send the first message stashed by the "new chat" screen
  useEffect(() => {
    if (!conversationId) return;
    const p = takeFirstMessage(conversationId);
    if (p) void send(p.text, p.imageIds, responseMode, conversationId);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- run once per conversation
  }, [conversationId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: streaming ? "auto" : "smooth", block: "end" });
  }, [messages, streaming]);

  const handleSend = useCallback(
    async (text: string, imageIds: string[]) => {
      speech.stop();
      if (!conversationId) {
        try {
          const c = await create();
          stashFirstMessage(c.id, text, imageIds);
          router.push(`/chat/${c.id}`);
        } catch {
          toast.error("Couldn't start a conversation");
        }
        return;
      }
      touch(conversationId);
      await send(text, imageIds, responseMode);
    },
    [conversationId, create, router, send, touch, responseMode, speech],
  );

  const startVoice = useCallback(async () => {
    speech.stop();
    if (!conversationId) {
      const c = await create();
      router.push(`/chat/${c.id}?voice=1`);
      return;
    }
    setVoiceOpen(true);
  }, [conversationId, create, router, speech]);

  const onTurnSettled = useCallback(() => {
    void reload();
    if (conversationId) touch(conversationId);
  }, [reload, conversationId, touch]);

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    const files = Array.from(e.dataTransfer.files).filter((f) => f.type.startsWith("image/"));
    if (files.length) composerRef.current?.addFiles(files);
  }

  const title = conversations.find((c) => c.id === conversationId)?.title;
  const empty = !loading && messages.length === 0;

  return (
    <div
      className="relative flex h-full flex-col"
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes("Files")) {
          e.preventDefault();
          setDragging(true);
        }
      }}
      onDragLeave={(e) => {
        if (e.currentTarget === e.target) setDragging(false);
      }}
      onDrop={onDrop}
    >
      <header className="flex h-14 shrink-0 items-center gap-2 border-b px-3">
        <Button variant="ghost" size="iconSm" className="md:hidden" onClick={openSidebar} aria-label="Open menu">
          <Menu />
        </Button>
        <h1 className="min-w-0 flex-1 truncate text-sm font-medium">{title || "Mai"}</h1>
        <Button variant={voiceOpen ? "secondary" : "outline"} size="sm" onClick={() => (voiceOpen ? setVoiceOpen(false) : void startVoice())}>
          <AudioLines /> {voiceOpen ? "Đang gọi" : "Nói chuyện"}
        </Button>
      </header>

      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto flex max-w-3xl flex-col gap-4 px-4 py-6">
          {loading && <p className="text-center text-sm text-muted-foreground">…</p>}
          {empty && (
            <div className="flex flex-col items-center gap-4 py-12 text-center">
              <div className="grid size-16 place-items-center rounded-full bg-primary/15 text-3xl" aria-hidden>
                🌸
              </div>
              <div>
                <p className="text-lg font-semibold">Chào bạn, mình là Mai!</p>
                <p className="text-sm text-muted-foreground">Nói chuyện bằng tiếng Việt, English, hay cả hai đều được nha.</p>
              </div>
              <div className="flex max-w-lg flex-wrap justify-center gap-2">
                {SUGGESTIONS.map((s) => (
                  <button key={s} onClick={() => void handleSend(s, [])} className="rounded-full border px-3 py-1.5 text-sm hover:bg-accent">
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m) => (
            <MessageBubble key={m.id} m={m} debug={debug} onSpeak={(t) => void speech.speak(t)} />
          ))}
          {error && (
            <p role="alert" className="text-center text-sm text-destructive">
              {error}
            </p>
          )}
          <div ref={bottomRef} />
        </div>
      </div>

      <div className="mx-auto w-full max-w-3xl space-y-2 px-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
        {voiceOpen && conversationId && (
          <VoicePanel conversationId={conversationId} onClose={() => setVoiceOpen(false)} onTurnSettled={onTurnSettled} debug={debug} />
        )}
        <Composer ref={composerRef} conversationId={conversationId} streaming={streaming} onSend={(t, ids) => void handleSend(t, ids)} onStop={stop} />
        <p className="text-center text-[11px] text-muted-foreground">Mai là AI và có thể nhầm lẫn. / Mai is an AI and can make mistakes.</p>
      </div>

      <div
        className={cn(
          "pointer-events-none absolute inset-0 z-20 grid place-items-center border-2 border-dashed border-primary bg-background/80 text-sm font-medium transition-opacity",
          dragging ? "opacity-100" : "opacity-0",
        )}
        aria-hidden
      >
        Thả ảnh vào đây / Drop images here
      </div>
    </div>
  );
}
