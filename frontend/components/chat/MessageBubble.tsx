"use client";

/* eslint-disable @next/next/no-img-element -- user images are served by the authenticated API */
import { AlertCircle, Brain, Mic, Volume2, Wrench } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/card";
import type { ChatMessage } from "@/hooks/useChatStream";
import { cn } from "@/lib/cn";
import { ms } from "@/lib/format";
import { api } from "@/services/api";

export function MessageBubble({ m, debug, onSpeak }: { m: ChatMessage; debug: boolean; onSpeak?: (text: string) => void }) {
  const mine = m.role === "user";
  const [showMem, setShowMem] = useState(false);
  const metrics = (m.metrics ?? {}) as Record<string, unknown>;

  return (
    <div className={cn("flex w-full flex-col gap-1", mine ? "items-end" : "items-start")}>
      {m.image_ids.length > 0 && (
        <div className={cn("grid gap-1", m.image_ids.length > 1 ? "grid-cols-2" : "grid-cols-1")}>
          {m.image_ids.map((id) => (
            <a key={id} href={api.imageUrl(id)} target="_blank" rel="noreferrer">
              <img
                src={api.imageUrl(id)}
                alt="Uploaded"
                className="max-h-60 max-w-[16rem] rounded-xl border object-cover"
                loading="lazy"
              />
            </a>
          ))}
        </div>
      )}
      {(m.content || m.streaming) && (
        <div
          className={cn(
            "max-w-[85%] whitespace-pre-wrap break-words rounded-2xl px-4 py-2.5 text-[15px] leading-relaxed md:max-w-[75%]",
            mine ? "rounded-br-md bg-primary text-primary-foreground" : "rounded-bl-md bg-muted",
            m.failed && "border border-destructive/40 bg-destructive/10",
            m.pending && "opacity-70",
          )}
        >
          {m.content}
          {m.streaming && !m.content && <TypingDots />}
          {m.streaming && m.content && <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse bg-current align-middle opacity-60" />}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-1.5 px-1 text-xs text-muted-foreground">
        {m.modality === "voice" && (
          <span className="inline-flex items-center gap-1" title="Voice">
            <Mic className="size-3" /> voice
          </span>
        )}
        {m.interrupted && <Badge title="The reply was cut off">interrupted</Badge>}
        {m.failed && (
          <span className="inline-flex items-center gap-1 text-destructive">
            <AlertCircle className="size-3" /> not delivered
          </span>
        )}
        {m.toolsUsed?.map((t, i) => (
          <span key={i} className="inline-flex items-center gap-1" title={`Used tool: ${t}`}>
            <Wrench className="size-3" /> {t.replaceAll("_", " ")}
          </span>
        ))}
        {!!m.recalled?.length && (
          <button className="inline-flex items-center gap-1 hover:text-foreground" onClick={() => setShowMem((v) => !v)} aria-expanded={showMem}>
            <Brain className="size-3" /> remembered {m.recalled.length}
          </button>
        )}
        {!mine && !m.streaming && m.content && onSpeak && (
          <button className="inline-flex items-center gap-1 hover:text-foreground" onClick={() => onSpeak(m.content)} aria-label="Read aloud">
            <Volume2 className="size-3" />
          </button>
        )}
        {debug && !mine && (
          <span className="font-mono">
            {[
              ["ttft", ms(metrics.llm_ttft_ms)],
              ["retr", ms(metrics.retrieval_ms)],
              ["done", ms(metrics.llm_done_ms)],
            ]
              .filter(([, v]) => v)
              .map(([k, v]) => `${k} ${v}`)
              .join(" · ")}
          </span>
        )}
      </div>
      {showMem && m.recalled && (
        <ul className="ml-1 max-w-[85%] list-disc space-y-0.5 rounded-lg border bg-card px-6 py-2 text-xs text-muted-foreground">
          {m.recalled.map((r) => (
            <li key={r.id}>{r.content}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function TypingDots() {
  return (
    <span className="inline-flex gap-1 py-1" aria-label="Mai is typing">
      {[0, 150, 300].map((d) => (
        <span key={d} className="size-1.5 animate-bounce rounded-full bg-current opacity-60" style={{ animationDelay: `${d}ms` }} />
      ))}
    </span>
  );
}
