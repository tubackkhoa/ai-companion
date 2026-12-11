import pytest
from livekit.agents import llm

from voice_agent.turn_detection.backchannel import is_backchannel
from voice_agent.turn_detection.bilingual_detector import (
    UNLIKELY_THRESHOLD,
    BilingualTurnDetector,
    score_completeness,
)


@pytest.mark.parametrize(
    "text",
    ["ừ", "Ừ.", "ừm", "dạ", "Vâng ạ.", "đúng rồi", "ừ ừ đúng rồi", "ờ ha", "thế à?", "yeah", "Uh-huh.", "mm hmm",
     "okay", "I see", "yeah right", "Oke"],
)
def test_backchannels(text):
    assert is_backchannel(text)


@pytest.mark.parametrize(
    "text",
    ["", "Khoan đã, dừng lại", "ừ nhưng mình muốn hỏi cái này", "dạ cho em hỏi", "yeah but wait",
     "okay so what about tomorrow", "Đúng rồi, mà hôm qua mình đi Đà Lạt", "stop", "không"],
)
def test_not_backchannels(text):
    assert not is_backchannel(text)


@pytest.mark.parametrize(
    "text",
    [
        "Hôm qua mình định là",            # trailing "là": mid-sentence pause
        "Mình muốn đi Đà Lạt với",
        "Tại vì",
        "Kiểu như",
        "Mình thấy cái project này hơi khó mà",
        "Ờm…",
        "Hôm nay mình có meeting với team và",
        "I was thinking that",
        "We went to the beach and",
        "So, um",
        "Mình định,",
    ],
)
def test_incomplete_turns_score_below_threshold(text):
    assert score_completeness(text) < UNLIKELY_THRESHOLD


@pytest.mark.parametrize(
    "text",
    [
        "Bạn có nhớ mình thích ăn gì không?",
        "Kể chuyện cho mình nghe đi.",
        "Mai nhắc mình uống thuốc nhé",
        "Cảm ơn bạn nha",
        "Hôm nay mình mệt quá.",
        "What should I cook tonight",
        "I had a great day today.",
        "Can you remember that for me?",
        "Tối nay mình có meeting với team rồi",
    ],
)
def test_complete_turns_score_high(text):
    assert score_completeness(text) >= 0.7


def test_short_ambiguous_turn_is_in_between():
    s = score_completeness("Đà Lạt")
    assert UNLIKELY_THRESHOLD <= s < 0.7


async def test_detector_reads_last_user_message():
    ctx = llm.ChatContext()
    ctx.add_message(role="user", content="Bạn khỏe không?")
    ctx.add_message(role="assistant", content="Mình khỏe nè.")
    ctx.add_message(role="user", content="Mình định kể là")
    det = BilingualTurnDetector()
    assert await det.supports_language("vi") and await det.supports_language("en")
    assert await det.unlikely_threshold("vi") == UNLIKELY_THRESHOLD
    assert await det.predict_end_of_turn(ctx) < UNLIKELY_THRESHOLD
