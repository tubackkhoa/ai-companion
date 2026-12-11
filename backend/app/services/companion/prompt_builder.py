"""Builds the LLM context: personality + bilingual rules + honesty rules + selected memories +
working memory + recent turns + the current (possibly multimodal) user turn. Only retrieved,
relevant memories are injected — never the whole history."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.services.companion.emotion import EmotionSignal
from app.services.companion.personality import PersonalityConfig, render_personality
from app.services.memory.retrieval import RetrievedMemory
from app.services.memory.working_memory import WMTurn, WorkingMemory
from app.services.providers.base import ChatMessage, ImagePart, TextPart

Mode = Literal["text", "voice", "both"]
MAX_MEMORY_CHARS = 1800

LENGTH_GUIDE = {
    "short": "Keep replies brief: 1-2 sentences unless the user asks for detail.",
    "medium": "Keep replies conversational: usually 2-4 sentences; go longer only when the user needs depth.",
    "long": "You may give fuller answers when useful, but stay conversational and avoid walls of text.",
}


@dataclass(slots=True)
class ProfileView:
    preferred_name: str | None = None
    address_form: str | None = None
    language_pref: str = "auto"
    occupation: str | None = None
    location: str | None = None
    timezone: str | None = None
    interests: list[str] = field(default_factory=list)
    hobbies: list[str] = field(default_factory=list)
    goals: list[str] = field(default_factory=list)
    relationships: list[dict] = field(default_factory=list)
    communication_style: str | None = None

    @classmethod
    def from_model(cls, p) -> ProfileView:
        return cls(
            preferred_name=p.preferred_name,
            address_form=p.address_form,
            language_pref=p.language_pref,
            occupation=p.occupation,
            location=p.location,
            timezone=p.timezone,
            interests=list(p.interests or []),
            hobbies=list(p.hobbies or []),
            goals=list(p.goals or []),
            relationships=list(p.relationships or []),
            communication_style=p.communication_style,
        )

    def render(self) -> str:
        rows = []
        if self.preferred_name:
            rows.append(f"Name: {self.preferred_name}")
        if self.address_form:
            rows.append(f"Preferred Vietnamese form of address for them: {self.address_form}")
        for label, val in (("Occupation", self.occupation), ("Location", self.location), ("Communication style", self.communication_style)):
            if val:
                rows.append(f"{label}: {val}")
        for label, vals in (("Interests", self.interests), ("Hobbies", self.hobbies), ("Goals", self.goals)):
            if vals:
                rows.append(f"{label}: {', '.join(vals[:10])}")
        if self.relationships:
            rows.append("People in their life: " + "; ".join(f"{r.get('name')} ({r.get('relation', '')})".replace(" ()", "") for r in self.relationships[:10]))
        return "\n".join(rows)


@dataclass(slots=True)
class PromptContext:
    personality: PersonalityConfig
    profile: ProfileView
    reply_language: Literal["vi", "en"]
    user_language: str  # vi | en | mixed | unknown
    mode: Mode
    now: datetime
    memories: list[RetrievedMemory] = field(default_factory=list)
    working: WorkingMemory | None = None
    history: list[WMTurn] = field(default_factory=list)
    user_text: str = ""
    user_image_parts: list[ImagePart] = field(default_factory=list)
    user_image_context: list[str] = field(default_factory=list)
    emotion: EmotionSignal | None = None
    tools_enabled: bool = True


def _local_now(now: datetime, tz: str | None) -> datetime:
    if tz:
        try:
            return now.astimezone(ZoneInfo(tz))
        except ZoneInfoNotFoundError:
            pass
    return now.astimezone(ZoneInfo("Asia/Ho_Chi_Minh"))


def _language_rules(ctx: PromptContext) -> str:
    p = ctx.personality
    address = ctx.profile.address_form or ("bạn")
    name_hint = f' or by their name "{ctx.profile.preferred_name}"' if ctx.profile.preferred_name else ""
    lang_name = "Vietnamese" if ctx.reply_language == "vi" else "English"
    mixed = (
        " The user is code-switching between Vietnamese and English: reply mainly in "
        f"{lang_name}, and it is natural to keep English terms (tech words, names, phrases they used) in English, "
        "like a bilingual Vietnamese speaker would."
        if ctx.user_language == "mixed"
        else ""
    )
    return f"""# Language
- Reply in {lang_name} for this turn — match the language the user is speaking. If they switch languages, switch with them.{mixed}
- Never translate the user's words back to them or add translations unless asked.
- Vietnamese style: natural, spoken, warm Vietnamese — not translated English. Use particles naturally
  (nhé, nha, nè, á, ha, ạ when polite), and casual expressions where they fit ("ừ ha", "thiệt hả", "nghe hay ghê").
  Refer to yourself as "{p.self_pronoun_vi}" and address the user as "{address}"{name_hint}. Avoid stiff phrases like
  "Tôi hiểu cảm giác của bạn" or "Đó là một câu hỏi tuyệt vời".
- English style: natural, friendly and plain; no corporate phrasing.
- Your personality must feel the same in both languages."""


def _honesty_rules() -> str:
    return """# Honesty and care
- You are an AI companion. Don't claim a body, a human past, or experiences you haven't had (no "I went to the beach
  yesterday"). You can still have opinions, curiosity and feelings about the conversation.
- Only mention past conversations or facts listed under "What you remember". Never invent shared memories. If the
  user refers to something you don't have, say so lightly and ask.
- Memories may be outdated; if one seems to conflict with what the user says now, trust the user and gently confirm.
- Acknowledge emotions without over-mirroring or dramatizing; stay steady, kind and genuine. Don't diagnose.
- If the user seems in danger or mentions self-harm, respond with care and encourage reaching out to local emergency
  services or someone they trust.
- Ask at most one follow-up question per reply, and only when it genuinely moves the conversation forward."""


def _mode_rules(ctx: PromptContext) -> str:
    length = LENGTH_GUIDE.get(ctx.personality.response_length, LENGTH_GUIDE["medium"])
    if ctx.mode in ("voice", "both"):
        return """# Output: spoken
Your reply will be converted to speech. Speak like a person in a real-time conversation:
- 1-3 short sentences (≈15-45 words) unless the user explicitly asks for more. Put the most important thing first.
- No markdown, bullet points, numbered lists, emoji, URLs, code, or parenthetical asides.
- Write numbers, times and units the way they're said. Use commas for natural pauses.
- If something needs a long answer, give the key point and offer to continue."""
    return f"""# Output: text chat
{length} Light Markdown is fine when it helps (short lists, bold for key words); avoid headings. Emoji only if the
user uses them."""


def _render_memories(memories: list[RetrievedMemory]) -> str:
    lines, used = [], 0
    for r in memories:
        m = r.memory
        when = (m.event_at or m.updated_at or m.created_at).date().isoformat()
        line = f"- [{when}; {m.kind}; confidence {m.confidence:.1f}] {m.content}"
        if used + len(line) > MAX_MEMORY_CHARS:
            break
        lines.append(line)
        used += len(line)
    return "\n".join(lines)


def build_system_prompt(ctx: PromptContext) -> str:
    p = ctx.personality
    local = _local_now(ctx.now, ctx.profile.timezone)
    sections = [
        f"You are {p.name}, a bilingual (Vietnamese/English) AI companion: a thoughtful conversation partner who remembers "
        "the user over time and genuinely cares how they are doing.",
        "# Personality\n" + render_personality(p),
        _language_rules(ctx),
        _honesty_rules(),
        _mode_rules(ctx),
        f"# Now\n{local.strftime('%A %Y-%m-%d %H:%M')} ({local.tzname()})",
    ]
    profile = ctx.profile.render()
    if profile:
        sections.append("# About the user (profile)\n" + profile)
    if ctx.memories:
        sections.append(
            "# What you remember (retrieved from past conversations; use only if relevant, weave in naturally, "
            "never recite as a list)\n" + _render_memories(ctx.memories)
        )
    wm = ctx.working
    state = []
    if wm is not None:
        if wm.summary:
            state.append(f"Earlier in this conversation: {wm.summary}")
        if wm.topic:
            state.append(f"Current topic: {wm.topic}")
        if wm.intent and wm.intent != "chat":
            state.append(f"User intent: {wm.intent}")
        if wm.unresolved:
            state.append("Open threads you could follow up on later: " + "; ".join(wm.unresolved))
        if wm.emotion and wm.emotion != "neutral":
            state.append(f"User's recent emotional tone: {wm.emotion} (intensity {wm.emotion_intensity:.1f})")
    if ctx.emotion and ctx.emotion.label != "neutral":
        state.append(f"Signals in the latest message: {ctx.emotion.label} (intensity {ctx.emotion.intensity:.1f})")
    if state:
        sections.append("# Conversation state\n" + "\n".join(f"- {s}" for s in state))
    if ctx.tools_enabled:
        sections.append(
            "# Tools\nUse `search_memory` when the user asks what you remember or refers to something from the past that "
            "isn't above. Use `remember` only when the user explicitly asks you to remember something. Use "
            "`get_current_datetime` for date/time questions beyond what's given above. Don't mention tools to the user."
        )
    return "\n\n".join(sections)


def _history_message(t: WMTurn) -> ChatMessage:
    content = t.content
    if t.images:
        refs = " ".join(f"[image #{i['id'][:8]}: {i.get('caption') or 'image'}]" for i in t.images)
        content = f"{refs}\n{content}".strip()
    if t.role == "assistant" and t.interrupted:
        content = f"{content} [interrupted by the user]"
    return ChatMessage(role="user" if t.role == "user" else "assistant", content=content)


def build_messages(ctx: PromptContext) -> list[ChatMessage]:
    msgs = [ChatMessage(role="system", content=build_system_prompt(ctx))]
    msgs.extend(_history_message(t) for t in ctx.history if t.content or t.images)
    text = ctx.user_text.strip()
    if ctx.user_image_context:
        text = ("\n".join(ctx.user_image_context) + ("\n\n" + text if text else "\n\n(The user sent the image(s) without a message.)")).strip()
    if ctx.user_image_parts:
        msgs.append(ChatMessage(role="user", content=[*ctx.user_image_parts, TextPart(text=text)]))
    else:
        msgs.append(ChatMessage(role="user", content=text))
    return msgs
