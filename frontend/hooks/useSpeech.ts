"use client";

import { useCallback, useEffect, useMemo, useRef } from "react";
import { toast } from "sonner";

import { api } from "@/services/api";

/** Plays assistant replies through the backend /speech endpoint (local VieNeu TTS). */
export function useSpeech() {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const urlRef = useRef<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const stop = useCallback(() => {
    abortRef.current?.abort();
    audioRef.current?.pause();
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    urlRef.current = null;
  }, []);

  const speak = useCallback(
    async (text: string) => {
      stop();
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      try {
        const blob = await api.speech(text.slice(0, 2000), ctrl.signal);
        const url = URL.createObjectURL(blob);
        urlRef.current = url;
        audioRef.current ??= new Audio();
        audioRef.current.src = url;
        await audioRef.current.play();
      } catch (e) {
        if (!ctrl.signal.aborted) toast.error("Couldn't play audio", { description: e instanceof Error ? e.message : undefined });
      }
    },
    [stop],
  );

  useEffect(() => stop, [stop]);
  return useMemo(() => ({ speak, stop }), [speak, stop]);
}
