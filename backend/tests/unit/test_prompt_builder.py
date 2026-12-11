from datetime import UTC, datetime

from app.models import Memory
from app.services.companion.personality import PersonalityConfig
from app.services.companion.prompt_builder import MAX_MEMORY_CHARS, ProfileView, PromptContext, build_messages
from app.services.memory.retrieval import RetrievedMemory
from app.services.memory.working_memory import WMTurn, WorkingMemory
from app.services.providers.base import ImagePart


def _ctx(**kw):
    base = dict(
        personality=PersonalityConfig(), profile=ProfileView(preferred_name="Tú", address_form="anh"),
        reply_language="vi", user_language="vi", mode="text", now=datetime.now(UTC), user_text="Chào em",
    )
    base.update(kw)
    return PromptContext(**base)


def _mem(text):
    m = Memory(content=text, kind="semantic", importance=0.5, confidence=0.9)
    m.created_at = m.updated_at = datetime.now(UTC)
    return RetrievedMemory(memory=m, similarity=0.8, score=0.8)


def test_system_prompt_has_bilingual_and_honesty_rules():
    sys = build_messages(_ctx())[0].text()
    assert "Reply in Vietnamese" in sys
    assert 'address the user as "anh"' in sys
    assert "Never invent shared memories" in sys


def test_voice_mode_rules():
    sys = build_messages(_ctx(mode="voice"))[0].text()
    assert "converted to speech" in sys and "No markdown" in sys


def test_memories_are_capped():
    mems = [_mem("Người dùng thích chạy bộ buổi sáng ở công viên " * 3 + str(i)) for i in range(50)]
    sys = build_messages(_ctx(memories=mems))[0].text()
    block = sys.split("# What you remember")[1].split("\n#")[0]
    assert len(block) < MAX_MEMORY_CHARS + 400


def test_no_memory_section_without_memories():
    assert "# What you remember" not in build_messages(_ctx())[0].text()


def test_history_and_current_turn_with_images():
    wm = WorkingMemory(conversation_id="c")
    hist = [WMTurn(role="user", content="xem nè", images=[{"id": "12345678abcd", "caption": "a cat"}]),
            WMTurn(role="assistant", content="Dễ thương quá", interrupted=True)]
    msgs = build_messages(_ctx(working=wm, history=hist, user_image_parts=[ImagePart(url="data:image/webp;base64,AA")]))
    assert "[image #12345678: a cat]" in msgs[1].text()
    assert "[interrupted by the user]" in msgs[2].text()
    assert msgs[-1].has_images() and msgs[-1].text() == "Chào em"


def test_code_switch_instruction():
    sys = build_messages(_ctx(user_language="mixed"))[0].text()
    assert "code-switching" in sys
