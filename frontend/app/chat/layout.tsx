import { AppShell } from "@/components/AppShell";
import { RequireAuth } from "@/hooks/useAuth";
import { ConversationsProvider } from "@/hooks/useConversations";

export default function ChatLayout({ children }: { children: React.ReactNode }) {
  return (
    <RequireAuth>
      <ConversationsProvider>
        <AppShell>{children}</AppShell>
      </ConversationsProvider>
    </RequireAuth>
  );
}
