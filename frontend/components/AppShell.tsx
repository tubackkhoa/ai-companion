"use client";

import { LogOut, MessageCirclePlus, Settings, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useState, type ReactNode } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { useAuth } from "@/hooks/useAuth";
import { useConversations } from "@/hooks/useConversations";
import { cn } from "@/lib/cn";
import { relativeTime } from "@/lib/format";

const ShellCtx = createContext<{ openSidebar: () => void }>({ openSidebar: () => undefined });
export const useShell = () => useContext(ShellCtx);

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  // The mobile drawer is open for the page it was opened on; navigating closes it.
  const [openOn, setOpenOn] = useState<string | null>(null);
  const open = openOn === pathname;
  const setOpen = (v: boolean) => setOpenOn(v ? pathname : null);

  return (
    <ShellCtx.Provider value={{ openSidebar: () => setOpen(true) }}>
      <div className="flex h-dvh overflow-hidden">
        <div
          className={cn("fixed inset-0 z-30 bg-black/40 transition-opacity md:hidden", open ? "opacity-100" : "pointer-events-none opacity-0")}
          onClick={() => setOpen(false)}
          aria-hidden
        />
        <aside
          className={cn(
            "fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r bg-card transition-transform md:static md:translate-x-0",
            open ? "translate-x-0" : "-translate-x-full",
          )}
          aria-label="Conversations"
        >
          <Sidebar onClose={() => setOpen(false)} />
        </aside>
        <main className="flex min-w-0 flex-1 flex-col">{children}</main>
      </div>
    </ShellCtx.Provider>
  );
}

function Sidebar({ onClose }: { onClose: () => void }) {
  const { conversations, loading, create, remove } = useConversations();
  const { user, logout } = useAuth();
  const router = useRouter();
  const params = useParams<{ id?: string }>();

  async function newChat() {
    try {
      const c = await create();
      router.push(`/chat/${c.id}`);
    } catch {
      toast.error("Couldn't create a conversation");
    }
  }

  async function del(id: string) {
    if (!confirm("Xoá cuộc trò chuyện này? / Delete this conversation?")) return;
    await remove(id);
    if (params.id === id) router.push("/chat");
  }

  return (
    <>
      <div className="flex items-center gap-2 p-3">
        <Link href="/chat" className="flex items-center gap-2 px-1 font-semibold">
          <span className="grid size-8 place-items-center rounded-full bg-primary/15" aria-hidden>
            🌸
          </span>
          Mai
        </Link>
        <Button variant="ghost" size="iconSm" className="ml-auto md:hidden" onClick={onClose} aria-label="Close menu">
          <X />
        </Button>
      </div>
      <div className="px-3 pb-2">
        <Button className="w-full justify-start" variant="outline" onClick={newChat}>
          <MessageCirclePlus /> Cuộc trò chuyện mới
        </Button>
      </div>
      <nav className="flex-1 overflow-y-auto px-2 pb-2">
        {loading && <p className="px-3 py-2 text-sm text-muted-foreground">…</p>}
        {!loading && conversations.length === 0 && (
          <p className="px-3 py-2 text-sm text-muted-foreground">No conversations yet.</p>
        )}
        <ul className="flex flex-col gap-0.5">
          {conversations.map((c) => (
            <li key={c.id} className="group relative">
              <Link
                href={`/chat/${c.id}`}
                className={cn(
                  "block rounded-md px-3 py-2 pr-9 text-sm hover:bg-accent",
                  params.id === c.id && "bg-accent font-medium",
                )}
              >
                <span className="block truncate">{c.title || "Cuộc trò chuyện mới"}</span>
                <span className="block text-xs text-muted-foreground">{relativeTime(c.last_message_at)}</span>
              </Link>
              <button
                onClick={() => del(c.id)}
                className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-1 text-muted-foreground opacity-0 group-hover:opacity-100 hover:text-destructive focus:opacity-100"
                aria-label={`Delete ${c.title || "conversation"}`}
              >
                <Trash2 className="size-4" />
              </button>
            </li>
          ))}
        </ul>
      </nav>
      <div className="flex items-center gap-1 border-t p-2">
        <span className="min-w-0 flex-1 truncate px-2 text-xs text-muted-foreground" title={user?.email}>
          {user?.display_name || user?.email}
        </span>
        <Button asChild variant="ghost" size="iconSm" aria-label="Settings">
          <Link href="/settings/personality">
            <Settings />
          </Link>
        </Button>
        <Button
          variant="ghost"
          size="iconSm"
          aria-label="Sign out"
          onClick={async () => {
            await logout();
            router.replace("/login");
          }}
        >
          <LogOut />
        </Button>
      </div>
    </>
  );
}
