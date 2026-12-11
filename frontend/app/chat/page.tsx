import { Suspense } from "react";

import { ChatView } from "@/components/chat/ChatView";

export default function NewChatPage() {
  return (
    <Suspense>
      <ChatView conversationId={null} />
    </Suspense>
  );
}
