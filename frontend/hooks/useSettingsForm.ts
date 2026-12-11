"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { ApiError } from "@/services/api";

/** Load → edit locally → PATCH only changed fields. */
export function useSettingsForm<T extends object>(load: () => Promise<T>, save: (patch: Partial<T>) => Promise<T>) {
  const [saved, setSaved] = useState<T | null>(null);
  const [draft, setDraft] = useState<T | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    load()
      .then((v) => {
        setSaved(v);
        setDraft(v);
      })
      .catch(() => toast.error("Couldn't load settings"));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once
  }, []);

  const set = useCallback(<K extends keyof T>(key: K, value: T[K]) => {
    setDraft((d) => (d ? { ...d, [key]: value } : d));
  }, []);

  const patch = useMemo(() => {
    const out: Partial<T> = {};
    if (saved && draft) {
      for (const k of Object.keys(draft) as (keyof T)[]) {
        if (JSON.stringify(draft[k]) !== JSON.stringify(saved[k])) out[k] = draft[k];
      }
    }
    return out;
  }, [saved, draft]);
  const dirty = Object.keys(patch).length > 0;

  const submit = useCallback(async () => {
    setSaving(true);
    try {
      const v = await save(patch);
      setSaved(v);
      setDraft(v);
      toast.success("Đã lưu / Saved");
    } catch (e) {
      toast.error(e instanceof ApiError ? e.detail : "Save failed");
    } finally {
      setSaving(false);
    }
  }, [save, patch]);

  return { draft, set, dirty, saving, submit, reset: () => setDraft(saved) };
}
