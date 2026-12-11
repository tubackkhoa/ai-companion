import type { ReactNode } from "react";

import { Label } from "@/components/ui/input";

export function Field({ label, hint, htmlFor, children }: { label: string; hint?: string; htmlFor?: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-2">
      <Label htmlFor={htmlFor}>{label}</Label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function SaveBar({ dirty, saving, onSave, onReset }: { dirty: boolean; saving: boolean; onSave: () => void; onReset: () => void }) {
  if (!dirty) return null;
  return (
    <div className="sticky bottom-4 z-10 mt-6 flex items-center justify-end gap-2 rounded-xl border bg-card/95 p-3 shadow-lg backdrop-blur">
      <span className="mr-auto text-sm text-muted-foreground">Có thay đổi chưa lưu / Unsaved changes</span>
      <button className="px-3 py-2 text-sm text-muted-foreground hover:text-foreground" onClick={onReset} disabled={saving}>
        Huỷ
      </button>
      <button className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground disabled:opacity-50" onClick={onSave} disabled={saving}>
        {saving ? "…" : "Lưu / Save"}
      </button>
    </div>
  );
}
