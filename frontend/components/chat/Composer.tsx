"use client";

/* eslint-disable @next/next/no-img-element -- local object URLs for previews */
import { ImagePlus, Loader2, SendHorizontal, Square, X } from "lucide-react";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState, type KeyboardEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";
import { ApiError, api } from "@/services/api";

const MAX_BYTES = 10 * 1024 * 1024;
const ACCEPT = ["image/jpeg", "image/png", "image/webp", "image/gif"];
const MAX_IMAGES = 8;

interface Attachment {
  key: string;
  preview: string;
  status: "uploading" | "ready" | "error";
  id?: string;
}

export interface ComposerHandle {
  addFiles: (files: File[]) => void;
}

interface Props {
  conversationId: string | null;
  streaming: boolean;
  disabled?: boolean;
  onSend: (text: string, imageIds: string[]) => void;
  onStop: () => void;
}

export const Composer = forwardRef<ComposerHandle, Props>(function Composer({ conversationId, streaming, disabled, onSend, onStop }, ref) {
  const [text, setText] = useState("");
  const [atts, setAtts] = useState<Attachment[]>([]);
  const fileRef = useRef<HTMLInputElement>(null);
  const taRef = useRef<HTMLTextAreaElement>(null);

  // auto-grow
  useEffect(() => {
    const ta = taRef.current;
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = `${Math.min(ta.scrollHeight, 200)}px`;
  }, [text]);

  // revoke object URLs on unmount
  const attsRef = useRef(atts);
  useEffect(() => {
    attsRef.current = atts;
  }, [atts]);
  useEffect(() => () => attsRef.current.forEach((a) => URL.revokeObjectURL(a.preview)), []);

  function addFiles(files: File[]) {
    const room = MAX_IMAGES - atts.length;
    for (const file of files.slice(0, Math.max(room, 0))) {
      if (!ACCEPT.includes(file.type)) {
        toast.error(`${file.name}: chỉ hỗ trợ ảnh JPEG, PNG, WebP, GIF`);
        continue;
      }
      if (file.size > MAX_BYTES) {
        toast.error(`${file.name}: ảnh quá lớn (tối đa 10 MB)`);
        continue;
      }
      const key = Math.random().toString(36).slice(2);
      const preview = URL.createObjectURL(file);
      setAtts((a) => [...a, { key, preview, status: "uploading" }]);
      api
        .uploadImage(file, file.name || "image", conversationId ?? undefined)
        .then((img) => setAtts((a) => a.map((x) => (x.key === key ? { ...x, status: "ready", id: img.id } : x))))
        .catch((e: unknown) => {
          toast.error(e instanceof ApiError ? e.detail : "Upload failed");
          setAtts((a) => a.map((x) => (x.key === key ? { ...x, status: "error" } : x)));
        });
    }
    if (files.length > room) toast.message(`Tối đa ${MAX_IMAGES} ảnh mỗi tin nhắn`);
  }
  useImperativeHandle(ref, () => ({ addFiles }));

  function remove(key: string) {
    setAtts((a) => {
      const t = a.find((x) => x.key === key);
      if (t) URL.revokeObjectURL(t.preview);
      return a.filter((x) => x.key !== key);
    });
  }

  const uploading = atts.some((a) => a.status === "uploading");
  const ready = atts.filter((a) => a.status === "ready" && a.id).map((a) => a.id!);
  const canSend = !disabled && !streaming && !uploading && (text.trim().length > 0 || ready.length > 0);

  function submit() {
    if (!canSend) return;
    onSend(text.trim(), ready);
    setText("");
    atts.forEach((a) => URL.revokeObjectURL(a.preview));
    setAtts([]);
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  }

  return (
    <div className="rounded-2xl border bg-card p-2 shadow-sm focus-within:ring-2 focus-within:ring-ring/40">
      {atts.length > 0 && (
        <div className="flex gap-2 overflow-x-auto p-1 pb-2">
          {atts.map((a) => (
            <div key={a.key} className="relative shrink-0">
              <img src={a.preview} alt="Attachment preview" className={cn("size-16 rounded-lg border object-cover", a.status !== "ready" && "opacity-60")} />
              {a.status === "uploading" && <Loader2 className="absolute inset-0 m-auto size-5 animate-spin" />}
              {a.status === "error" && <span className="absolute inset-x-0 bottom-0 rounded-b-lg bg-destructive/90 text-center text-[10px] text-white">failed</span>}
              <button
                onClick={() => remove(a.key)}
                className="absolute -top-1.5 -right-1.5 grid size-5 place-items-center rounded-full bg-foreground text-background"
                aria-label="Remove image"
              >
                <X className="size-3" />
              </button>
            </div>
          ))}
        </div>
      )}
      <div className="flex items-end gap-1">
        <input
          ref={fileRef}
          type="file"
          accept={ACCEPT.join(",")}
          multiple
          hidden
          onChange={(e) => {
            addFiles(Array.from(e.target.files ?? []));
            e.target.value = "";
          }}
        />
        <Button variant="ghost" size="icon" onClick={() => fileRef.current?.click()} aria-label="Attach image" disabled={disabled}>
          <ImagePlus />
        </Button>
        <textarea
          ref={taRef}
          rows={1}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          onPaste={(e) => {
            const files = Array.from(e.clipboardData.files).filter((f) => f.type.startsWith("image/"));
            if (files.length) {
              e.preventDefault();
              addFiles(files);
            }
          }}
          placeholder="Nhắn cho Mai… / Message Mai…"
          className="max-h-[200px] min-h-10 flex-1 resize-none bg-transparent px-2 py-2 text-base outline-none placeholder:text-muted-foreground md:text-sm"
          maxLength={8000}
          disabled={disabled}
          aria-label="Message"
        />
        {streaming ? (
          <Button size="icon" variant="secondary" onClick={onStop} aria-label="Stop">
            <Square className="fill-current" />
          </Button>
        ) : (
          <Button size="icon" onClick={submit} disabled={!canSend} aria-label="Send">
            <SendHorizontal />
          </Button>
        )}
      </div>
    </div>
  );
});
