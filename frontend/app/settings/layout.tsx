"use client";

import { ArrowLeft, Brain, Mic, ShieldCheck, Sparkles } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { RequireAuth } from "@/hooks/useAuth";
import { cn } from "@/lib/cn";

const TABS = [
  { href: "/settings/personality", label: "Tính cách", en: "Personality", icon: Sparkles },
  { href: "/settings/voice", label: "Giọng nói", en: "Voice", icon: Mic },
  { href: "/settings/memory", label: "Trí nhớ", en: "Memory", icon: Brain },
  { href: "/settings/privacy", label: "Quyền riêng tư", en: "Privacy", icon: ShieldCheck },
];

export default function SettingsLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  return (
    <RequireAuth>
      <div className="mx-auto flex min-h-dvh max-w-4xl flex-col px-4 pb-12">
        <header className="flex h-14 items-center gap-3">
          <Link href="/chat" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
            <ArrowLeft className="size-4" /> Chat
          </Link>
          <h1 className="text-base font-semibold">Cài đặt / Settings</h1>
        </header>
        <nav className="-mx-4 mb-6 flex gap-1 overflow-x-auto border-b px-4" aria-label="Settings sections">
          {TABS.map(({ href, label, en, icon: Icon }) => (
            <Link
              key={href}
              href={href}
              className={cn(
                "inline-flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2.5 text-sm",
                pathname === href ? "border-primary font-medium text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
              )}
              title={en}
            >
              <Icon className="size-4" /> {label}
            </Link>
          ))}
        </nav>
        {children}
      </div>
    </RequireAuth>
  );
}
