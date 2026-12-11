"""LLM-based extraction of candidate memories and profile updates from recent turns."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.services.providers.base import ChatMessage, TextLLMProvider

Category = Literal[
    "preference", "fact", "relationship", "goal", "plan", "event", "problem", "achievement", "decision",
    "habit", "opinion", "work", "health", "other",
]


class CandidateMemory(BaseModel):
    kind: Literal["profile", "episodic", "semantic"]
    category: Category = "other"
    content: str = Field(description="Self-contained statement about the user, in the language the user used")
    language: Literal["vi", "en", "mixed"] = "en"
    importance: float = Field(ge=0, le=1, default=0.5)
    confidence: float = Field(ge=0, le=1, default=0.7)
    event_date: str | None = Field(default=None, description="ISO date (YYYY-MM-DD) of the event, if any")
    expires_in_days: int | None = Field(default=None, description="For temporary facts only")
    evidence: list[int] = Field(default_factory=list, description="Indexes of the supporting user messages")


class ProfileFieldUpdate(BaseModel):
    field: Literal[
        "preferred_name", "address_form", "occupation", "location", "timezone", "communication_style",
        "language_pref", "interests", "hobbies", "goals", "relationships",
    ]
    value: str
    relation: str | None = Field(default=None, description="For relationships: e.g. coworker, sister")
    confidence: float = Field(ge=0, le=1, default=0.7)
    explicit: bool = Field(default=False, description="True only if the user stated it directly about themselves")


class ExtractionResult(BaseModel):
    memories: list[CandidateMemory] = Field(default_factory=list)
    profile_updates: list[ProfileFieldUpdate] = Field(default_factory=list)


EXTRACTION_PROMPT = """You maintain the long-term memory of an AI companion app. From the conversation excerpt,
extract only information worth remembering about the USER for future conversations.

Rules:
- Extract facts the user states about themselves, their life, people they mention, plans, problems,
  preferences, achievements and decisions. Never extract facts about the assistant.
- Do NOT extract: hypotheticals, jokes, sarcasm, questions, things the user explicitly says are
  untrue, trivial chit-chat, or general knowledge. Do not infer sensitive traits (health, religion,
  politics, sexuality) unless the user explicitly shared them as important to them.
- kind: "profile" = stable identity facts (name, job, location, family, long-term interests);
  "episodic" = specific events/experiences/upcoming plans with a time; "semantic" = durable facts,
  preferences, relationships, ongoing projects.
- Write `content` as one self-contained sentence in the SAME language the user used (Vietnamese stays
  Vietnamese, English stays English, keep code-switched terms as-is). Refer to the user as
  "User" (English) or "Người dùng" (Vietnamese). Include names and dates when known.
- importance: 0.2 minor preference … 0.9 major life event. confidence: how sure you are the user
  meant it literally and it is still true (0.9+ only for direct, unambiguous statements).
- Resolve relative dates ("thứ Sáu này", "next week") to an ISO event_date using today's date: {today}.
- expires_in_days only for clearly temporary states ("đang bị cảm" → 7).
- profile_updates: only fields the user directly stated (set explicit=true) or strongly implied.
- Return {{"memories": [], "profile_updates": []}} when nothing is worth remembering.

Already known about the user (do not repeat unless it changed):
{known}
"""


def format_excerpt(turns: list[tuple[str, str]]) -> str:
    lines = []
    for i, (role, content) in enumerate(turns):
        who = "USER" if role == "user" else "ASSISTANT"
        lines.append(f"[{i}] {who}: {content}")
    return "\n".join(lines)


async def extract_candidates(
    llm: TextLLMProvider, turns: list[tuple[str, str]], *, known: list[str], today: datetime
) -> ExtractionResult:
    if not any(role == "user" for role, _ in turns):
        return ExtractionResult()
    prompt = EXTRACTION_PROMPT.format(today=today.date().isoformat(), known="\n".join(f"- {k}" for k in known[:40]) or "- (nothing yet)")
    msgs = [
        ChatMessage(role="system", content=prompt),
        ChatMessage(role="user", content="Conversation excerpt:\n" + format_excerpt(turns) + "\n\nReturn the json."),
    ]
    return await llm.complete_json(msgs, ExtractionResult, max_tokens=2000)


class PairVerdict(BaseModel):
    index: int
    relation: Literal["duplicate", "update", "contradiction", "unrelated"]


class PairVerdicts(BaseModel):
    verdicts: list[PairVerdict] = Field(default_factory=list)


ADJUDICATE_PROMPT = """Compare each NEW memory with the EXISTING memory it resembles. For each pair decide:
- "duplicate": same information (possibly reworded or in another language)
- "update": the new one refines or supersedes the old (e.g. new job, changed plan, more detail)
- "contradiction": they cannot both be true now (the new statement is more recent)
- "unrelated": different facts that merely look similar
Return json: {"verdicts": [{"index": <pair index>, "relation": "..."}]}"""


async def adjudicate(llm: TextLLMProvider, pairs: list[tuple[str, str]]) -> dict[int, str]:
    if not pairs:
        return {}
    body = "\n".join(f"[{i}] EXISTING: {old}\n    NEW: {new}" for i, (old, new) in enumerate(pairs))
    res = await llm.complete_json(
        [ChatMessage(role="system", content=ADJUDICATE_PROMPT), ChatMessage(role="user", content=body)],
        PairVerdicts,
        max_tokens=600,
    )
    return {v.index: v.relation for v in res.verdicts}
