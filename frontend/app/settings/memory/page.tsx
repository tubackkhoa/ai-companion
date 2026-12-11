"use client";

import { Check, Pencil, Plus, Search, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { relativeTime } from "@/lib/format";
import { ApiError, api } from "@/services/api";
import type { Memory, MemoryKind } from "@/types/api";

const KIND_LABEL: Record<MemoryKind, string> = { profile: "Hồ sơ / Profile", episodic: "Sự kiện / Event", semantic: "Điều biết / Fact" };

export default function MemoryPage() {
  const [memories, setMemories] = useState<Memory[] | null>(null);
  const [kind, setKind] = useState<MemoryKind | "">("");
  const [query, setQuery] = useState("");
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [adding, setAdding] = useState(false);

  const load = useCallback(async () => {
    try {
      if (query.trim()) setMemories((await api.searchMemories(query.trim())).map((h) => h.memory));
      else setMemories(await api.listMemories(kind || undefined));
    } catch {
      toast.error("Couldn't load memories");
    }
  }, [kind, query]);

  useEffect(() => {
    const t = setTimeout(() => void load(), query ? 300 : 0);
    return () => clearTimeout(t);
  }, [load, query]);

  useEffect(() => {
    api
      .getProfile()
      .then((p) => setEnabled(p.memory_enabled))
      .catch(() => undefined);
  }, []);

  async function toggleMemory(v: boolean) {
    setEnabled(v);
    try {
      await api.updateProfile({ memory_enabled: v });
      toast.success(v ? "Mai sẽ ghi nhớ / Memory on" : "Mai sẽ không ghi nhớ thêm / Memory off");
    } catch {
      setEnabled(!v);
      toast.error("Couldn't update");
    }
  }

  async function deleteAll() {
    if (!confirm("Xoá TẤT CẢ ký ức? Không thể hoàn tác. / Delete ALL memories? This cannot be undone.")) return;
    const r = await api.deleteAllMemories();
    toast.success(`Deleted ${r.deleted} memories`);
    void load();
  }

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader className="flex-row items-start justify-between gap-4">
          <div className="flex flex-col gap-1.5">
            <CardTitle>Mai nhớ gì về bạn / What Mai remembers</CardTitle>
            <CardDescription>Memories are learned from your conversations. You can edit or delete any of them.</CardDescription>
          </div>
          {enabled !== null && (
            <label className="flex shrink-0 items-center gap-2 text-sm">
              <Switch checked={enabled} onCheckedChange={toggleMemory} aria-label="Memory enabled" /> {enabled ? "On" : "Off"}
            </label>
          )}
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-col gap-2 sm:flex-row">
            <div className="relative flex-1">
              <Search className="absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input className="pl-9" placeholder="Tìm kiếm / Search" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Search memories" />
            </div>
            <Select className="sm:w-44" value={kind} onChange={(e) => setKind(e.target.value as MemoryKind | "")} disabled={!!query} aria-label="Filter by type">
              <option value="">Tất cả / All</option>
              {(Object.keys(KIND_LABEL) as MemoryKind[]).map((k) => (
                <option key={k} value={k}>
                  {KIND_LABEL[k]}
                </option>
              ))}
            </Select>
            <Button variant="outline" onClick={() => setAdding(true)}>
              <Plus /> Thêm
            </Button>
          </div>

          {adding && (
            <NewMemory
              onDone={(m) => {
                setAdding(false);
                if (m) setMemories((ms) => [m, ...(ms ?? [])]);
              }}
            />
          )}

          {memories === null ? (
            <p className="text-sm text-muted-foreground">…</p>
          ) : memories.length === 0 ? (
            <p className="py-6 text-center text-sm text-muted-foreground">
              {query ? "Không tìm thấy / Nothing found." : "Chưa có ký ức nào. Chat with Mai and she'll remember what matters."}
            </p>
          ) : (
            <ul className="flex flex-col divide-y">
              {memories.map((m) => (
                <MemoryRow
                  key={m.id}
                  m={m}
                  onChange={(u) => setMemories((ms) => ms?.map((x) => (x.id === u.id ? u : x)) ?? null)}
                  onDelete={() => setMemories((ms) => ms?.filter((x) => x.id !== m.id) ?? null)}
                />
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card className="border-destructive/30">
        <CardHeader>
          <CardTitle>Xoá toàn bộ ký ức / Delete all memories</CardTitle>
          <CardDescription>Mai forgets everything she learned about you. Conversations are kept.</CardDescription>
        </CardHeader>
        <CardContent>
          <Button variant="destructive" onClick={deleteAll}>
            <Trash2 /> Delete all memories
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}

function MemoryRow({ m, onChange, onDelete }: { m: Memory; onChange: (m: Memory) => void; onDelete: () => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(m.content);

  async function save() {
    try {
      onChange(await api.updateMemory(m.id, { content: text }));
      setEditing(false);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.detail : "Save failed");
    }
  }

  async function del() {
    if (!confirm("Xoá ký ức này? / Delete this memory?")) return;
    await api.deleteMemory(m.id);
    onDelete();
  }

  return (
    <li className="flex items-start gap-3 py-3">
      <div className="min-w-0 flex-1">
        {editing ? (
          <Textarea value={text} onChange={(e) => setText(e.target.value)} maxLength={2000} autoFocus />
        ) : (
          <p className="text-sm">{m.content}</p>
        )}
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
          <Badge>{KIND_LABEL[m.kind]}</Badge>
          {m.category && <Badge>{m.category}</Badge>}
          {m.source === "user" && <Badge>added by you</Badge>}
          {m.event_at && <span>📅 {new Date(m.event_at).toLocaleDateString()}</span>}
          <span title={`confidence ${Math.round(m.confidence * 100)}% · importance ${Math.round(m.importance * 100)}%`}>
            {Math.round(m.confidence * 100)}% sure
          </span>
          <span>· {relativeTime(m.updated_at)}</span>
        </div>
      </div>
      <div className="flex shrink-0 gap-1">
        {editing ? (
          <>
            <Button size="iconSm" variant="ghost" onClick={save} aria-label="Save">
              <Check />
            </Button>
            <Button
              size="iconSm"
              variant="ghost"
              onClick={() => {
                setText(m.content);
                setEditing(false);
              }}
              aria-label="Cancel"
            >
              <X />
            </Button>
          </>
        ) : (
          <>
            <Button size="iconSm" variant="ghost" onClick={() => setEditing(true)} aria-label="Edit memory">
              <Pencil />
            </Button>
            <Button size="iconSm" variant="ghost" onClick={del} aria-label="Delete memory" className="hover:text-destructive">
              <Trash2 />
            </Button>
          </>
        )}
      </div>
    </li>
  );
}

function NewMemory({ onDone }: { onDone: (m: Memory | null) => void }) {
  const [content, setContent] = useState("");
  const [kind, setKind] = useState<MemoryKind>("semantic");
  return (
    <div className="flex flex-col gap-2 rounded-lg border p-3">
      <Textarea placeholder="Ví dụ: Mình bị dị ứng tôm. / e.g. I'm allergic to shrimp." value={content} onChange={(e) => setContent(e.target.value)} maxLength={2000} autoFocus />
      <div className="flex gap-2">
        <Select className="w-44" value={kind} onChange={(e) => setKind(e.target.value as MemoryKind)} aria-label="Memory type">
          {(Object.keys(KIND_LABEL) as MemoryKind[]).map((k) => (
            <option key={k} value={k}>
              {KIND_LABEL[k]}
            </option>
          ))}
        </Select>
        <Button variant="ghost" className="ml-auto" onClick={() => onDone(null)}>
          Huỷ
        </Button>
        <Button
          disabled={!content.trim()}
          onClick={async () => {
            try {
              onDone(await api.createMemory({ kind, content: content.trim() }));
            } catch (e) {
              toast.error(e instanceof ApiError ? e.detail : "Couldn't save");
            }
          }}
        >
          Lưu
        </Button>
      </div>
    </div>
  );
}
