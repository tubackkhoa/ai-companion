import pytest

from app.services.companion.language import detect_language, reply_language


@pytest.mark.parametrize(
    "text,lang,dominant",
    [
        ("Hôm nay mình đi làm hơi mệt", "vi", "vi"),
        ("I had a really long day at work", "en", "en"),
        ("Mình vừa deploy cái project lên production xong", "mixed", "vi"),
        ("Can you help me với cái bug này không?", "mixed", "vi"),
        ("meeting với team lúc 3pm nha", "mixed", "vi"),
        ("minh di lam ve roi", "vi", "vi"),  # unaccented Vietnamese
        ("ko biet nua", "vi", "vi"),
        ("Let me know when you are free", "en", "en"),
        ("I really love eating phở with my family", "mixed", "en"),
    ],
)
def test_detect_language(text, lang, dominant):
    r = detect_language(text)
    assert (r.lang, r.dominant) == (lang, dominant), r


def test_short_neutral_follows_hint_or_history():
    assert detect_language("ok").lang == "unknown"
    assert detect_language("ok", hint="vi").dominant == "vi"
    assert reply_language(detect_language("okay"), recent=["vi", "vi"]) == "vi"
    assert reply_language(detect_language("yeah"), recent=["en"]) == "en"


def test_vietnamese_backchannel_is_vietnamese():
    assert detect_language("ừ").lang == "vi"
    assert detect_language("dạ vâng").lang == "vi"


def test_reply_follows_language_switch():
    assert reply_language(detect_language("Thôi mình nói tiếng Việt nha"), recent=["en", "en"]) == "vi"
    assert reply_language(detect_language("Let's switch to English please"), recent=["vi", "vi"]) == "en"
