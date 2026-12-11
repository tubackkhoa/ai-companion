// Hand-off for the first message of a brand-new conversation: /chat creates the conversation,
// navigates to /chat/[id], and that page sends the stashed message once mounted.
let pending: { conversationId: string; text: string; imageIds: string[] } | null = null;

export function stashFirstMessage(conversationId: string, text: string, imageIds: string[]) {
  pending = { conversationId, text, imageIds };
}

export function takeFirstMessage(conversationId: string) {
  if (pending?.conversationId !== conversationId) return null;
  const p = pending;
  pending = null;
  return p;
}
