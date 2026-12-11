"use client";

import {
  BarVisualizer,
  LiveKitRoom,
  RoomAudioRenderer,
  StartAudio,
  TrackToggle,
  useConnectionState,
  useDataChannel,
  useTranscriptions,
  useVoiceAssistant,
} from "@livekit/components-react";
import { ConnectionState, MediaDeviceFailure, Track } from "livekit-client";
import { Brain, Loader2, PhoneOff, WifiOff } from "lucide-react";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";
import { ApiError, api } from "@/services/api";
import type { AgentEvent, LiveKitToken, RecalledMemory } from "@/types/api";

interface Props {
  conversationId: string;
  onClose: () => void;
  /** Called when the agent finishes a turn, so the thread can merge persisted voice messages. */
  onTurnSettled: () => void;
  debug: boolean;
}

// Browsers only expose the microphone on https:// or localhost. Opening the app as http://<server-ip>
// would fail later with an unhelpful "couldn't open the microphone", so say why up front.
const noopSubscribe = () => () => {};
const useSecureContext = () =>
  useSyncExternalStore(noopSubscribe, () => window.isSecureContext, () => true);

const INSECURE_MESSAGE =
  "Voice needs a secure page: open the app over https://, or via localhost (e.g. an SSH tunnel: " +
  "ssh -L 3000:localhost:3000 -L 7880:localhost:7880 <server>). Text chat works as is.";

export function VoicePanel({ conversationId, onClose, onTurnSettled, debug }: Props) {
  const secure = useSecureContext();
  const [conn, setConn] = useState<LiveKitToken | null>(null);
  const [tokenError, setError] = useState<string | null>(null);
  const error = secure ? tokenError : INSECURE_MESSAGE;

  useEffect(() => {
    if (!secure) return; // no token → no agent dispatched for a session that can't use the mic
    let alive = true;
    api
      .livekitToken(conversationId)
      .then((t) => alive && setConn(t))
      .catch((e: unknown) => alive && setError(e instanceof ApiError ? e.detail : "Couldn't start a voice session"));
    return () => {
      alive = false;
    };
  }, [conversationId, secure]);

  const onMediaFailure = useCallback((f?: MediaDeviceFailure) => {
    setError(
      f === MediaDeviceFailure.PermissionDenied
        ? "Microphone access was blocked. Allow it in your browser settings to talk with Mai."
        : f === MediaDeviceFailure.NotFound
          ? "No microphone found."
          : "Couldn't open the microphone.",
    );
  }, []);

  return (
    <div className="rounded-2xl border bg-card p-4 shadow-sm" role="region" aria-label="Voice conversation">
      {error ? (
        <div className="flex items-center gap-3">
          <p className="flex-1 text-sm text-destructive" role="alert">
            {error}
          </p>
          <Button variant="outline" size="sm" onClick={onClose}>
            Close
          </Button>
        </div>
      ) : !conn ? (
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" /> Đang kết nối… / Connecting…
        </div>
      ) : (
        <LiveKitRoom
          serverUrl={conn.url}
          token={conn.token}
          connect
          audio={{ echoCancellation: true, noiseSuppression: true, autoGainControl: true }}
          video={false}
          onMediaDeviceFailure={onMediaFailure}
          onError={(e) => setError(e.message)}
          onDisconnected={() => undefined}
        >
          <RoomAudioRenderer />
          <VoiceSession onClose={onClose} onTurnSettled={onTurnSettled} debug={debug} />
        </LiveKitRoom>
      )}
    </div>
  );
}

const STATE_LABEL: Record<string, string> = {
  disconnected: "Disconnected",
  connecting: "Đang kết nối…",
  "pre-connect-buffering": "Đang kết nối…",
  initializing: "Mai đang vào…",
  idle: "Đang nghe",
  listening: "Đang nghe / Listening",
  thinking: "Đang nghĩ / Thinking",
  speaking: "Mai đang nói / Speaking",
  failed: "Agent failed",
};

function VoiceSession({ onClose, onTurnSettled, debug }: Omit<Props, "conversationId">) {
  const connection = useConnectionState();
  const { state, audioTrack, agent } = useVoiceAssistant();
  const transcriptions = useTranscriptions();
  const [recalled, setRecalled] = useState<RecalledMemory[]>([]);
  const [metrics, setMetrics] = useState<Record<string, number> | null>(null);
  const [agentMissing, setAgentMissing] = useState(false);
  const prevState = useRef(state);

  useDataChannel("companion.events", (msg) => {
    let ev: AgentEvent;
    try {
      ev = JSON.parse(new TextDecoder().decode(msg.payload)) as AgentEvent;
    } catch {
      return;
    }
    if (ev.type === "memories") setRecalled(ev.items);
    else if (ev.type === "error") toast.error(ev.message);
    else if (ev.type === "turn_metrics") setMetrics(ev.metrics);
  });

  // agent finished speaking (or was interrupted) → the turn is persisted; refresh the thread
  useEffect(() => {
    if (prevState.current === "speaking" && state !== "speaking") onTurnSettled();
    prevState.current = state;
  }, [state, onTurnSettled]);

  // surface a helpful hint if no agent joins (voice agent worker not running)
  useEffect(() => {
    if (agent || connection !== ConnectionState.Connected) return;
    const t = setTimeout(() => setAgentMissing(true), 15000);
    return () => clearTimeout(t);
  }, [agent, connection]);
  const showAgentMissing = agentMissing && !agent && connection === ConnectionState.Connected;

  const captions = transcriptions
    .slice()
    .sort((a, b) => a.streamInfo.timestamp - b.streamInfo.timestamp)
    .slice(-2);
  const agentIdentity = agent?.identity;

  return (
    <div className="flex flex-col gap-3">
      {connection === ConnectionState.Reconnecting || connection === ConnectionState.SignalReconnecting ? (
        <p className="flex items-center gap-2 text-sm text-amber-600" role="status">
          <WifiOff className="size-4" /> Mất kết nối, đang thử lại… / Reconnecting…
        </p>
      ) : connection === ConnectionState.Disconnected ? (
        <p className="text-sm text-muted-foreground" role="status">
          Voice session ended.
        </p>
      ) : null}

      <div className="flex items-center gap-4">
        <div className="relative grid size-16 shrink-0 place-items-center">
          {state === "listening" && (
            <span className="absolute inset-0 rounded-full bg-primary/30" style={{ animation: "pulse-ring 1.6s ease-out infinite" }} />
          )}
          <div
            className={cn(
              "relative grid size-14 place-items-center rounded-full bg-primary/15 text-2xl transition-transform",
              state === "speaking" && "scale-110",
            )}
            aria-hidden
          >
            🌸
          </div>
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium" aria-live="polite">
            {STATE_LABEL[state] ?? state}
          </p>
          <BarVisualizer
            state={state}
            trackRef={audioTrack}
            barCount={7}
            className="mt-1 h-8 w-full max-w-48 [--lk-va-bar-width:6px] [&>span]:rounded-full [&>span]:bg-muted-foreground/30 [&>span[data-lk-highlighted=true]]:bg-primary"
          />
        </div>
        <div className="flex items-center gap-1">
          <TrackToggle
            source={Track.Source.Microphone}
            className="inline-flex size-10 items-center justify-center rounded-md border border-input hover:bg-accent [&[data-lk-enabled=false]]:bg-destructive/10 [&[data-lk-enabled=false]]:text-destructive"
            aria-label="Toggle microphone"
          />
          <Button variant="destructive" size="icon" onClick={onClose} aria-label="End voice conversation">
            <PhoneOff />
          </Button>
        </div>
      </div>

      <StartAudio label="Bấm để bật âm thanh / Tap to enable audio" className="rounded-md bg-primary px-3 py-2 text-sm text-primary-foreground" />

      {showAgentMissing && (
        <p className="text-sm text-amber-600" role="status">
          Mai hasn&apos;t joined yet. Is the voice agent running? (<code>make agent</code>)
        </p>
      )}

      {captions.length > 0 && (
        <div className="space-y-1 rounded-lg bg-muted/60 px-3 py-2 text-sm" aria-live="polite">
          {captions.map((t) => (
            <p key={t.streamInfo.id} className={cn(t.participantInfo.identity === agentIdentity ? "text-foreground" : "text-muted-foreground italic")}>
              <span className="mr-1 font-medium not-italic">{t.participantInfo.identity === agentIdentity ? "Mai:" : "Bạn:"}</span>
              {t.text}
            </p>
          ))}
        </div>
      )}

      {recalled.length > 0 && (
        <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
          <Brain className="mt-0.5 size-3 shrink-0" /> <span>Remembering: {recalled.map((r) => r.content).join(" · ")}</span>
        </p>
      )}

      {debug && metrics && (
        <p className="font-mono text-xs text-muted-foreground">
          {Object.entries(metrics)
            .filter(([, v]) => typeof v === "number")
            .map(([k, v]) => `${k}=${Math.round(v)}`)
            .join(" ")}
        </p>
      )}
    </div>
  );
}
