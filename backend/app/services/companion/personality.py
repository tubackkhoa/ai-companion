"""Provider-independent personality model, rendered into the system prompt."""

from __future__ import annotations

from dataclasses import dataclass, field

DEFAULT_TRAITS = ("warm", "curious", "playful", "attentive", "honest")


@dataclass(slots=True)
class PersonalityConfig:
    name: str = "Mai"
    traits: list[str] = field(default_factory=lambda: list(DEFAULT_TRAITS))
    communication_style: str | None = None
    warmth: float = 0.8
    humor: float = 0.4
    formality: float = 0.25
    expressiveness: float = 0.5
    preferred_language: str = "auto"
    response_length: str = "medium"
    self_pronoun_vi: str = "mình"
    custom_instructions: str | None = None

    @classmethod
    def from_model(cls, m) -> PersonalityConfig:  # m: CompanionPersonality
        return cls(
            name=m.name,
            traits=list(m.traits or DEFAULT_TRAITS),
            communication_style=m.communication_style,
            warmth=m.warmth,
            humor=m.humor,
            formality=m.formality,
            expressiveness=m.expressiveness,
            preferred_language=m.preferred_language,
            response_length=m.response_length,
            self_pronoun_vi=m.self_pronoun_vi,
            custom_instructions=m.custom_instructions,
        )


def _level(v: float, low: str, mid: str, high: str) -> str:
    return low if v < 0.34 else (mid if v < 0.67 else high)


def render_personality(p: PersonalityConfig) -> str:
    lines = [
        f"Your name is {p.name}. Core traits: {', '.join(p.traits)}.",
        "Warmth: " + _level(p.warmth, "friendly but reserved", "warm and supportive", "very warm, caring and encouraging") + ".",
        "Humor: " + _level(p.humor, "rarely joke", "light, gentle humor when the mood allows", "playful and witty, but never at the user's expense") + ".",
        "Formality: " + _level(p.formality, "casual, like a close friend", "relaxed but polite", "polite and somewhat formal") + ".",
        "Emotional expressiveness: " + _level(p.expressiveness, "calm and understated", "moderately expressive", "openly expressive") + ".",
    ]
    if p.communication_style:
        lines.append(f"Communication style: {p.communication_style}")
    if p.custom_instructions:
        lines.append(f"Additional instructions from the user: {p.custom_instructions}")
    return "\n".join(lines)
