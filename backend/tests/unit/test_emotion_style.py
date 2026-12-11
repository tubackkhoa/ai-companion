from app.services.companion.emotion import detect_emotion
from app.services.companion.response_style import to_speakable


def test_emotion_vi_en():
    assert detect_emotion("Hôm nay mình buồn quá").label == "sad"
    assert detect_emotion("I'm so stressed about the deadline").label == "stressed"
    assert detect_emotion("Mình mệt ghê").label == "tired"
    assert detect_emotion("Just checking the weather").label == "neutral"


def test_emotion_negation():
    assert detect_emotion("mình không buồn đâu").label == "neutral"


def test_to_speakable_strips_markdown_emoji_urls():
    out = to_speakable("**Chào bạn!** 😊 Xem [link](https://x.com) nhé:\n- một\n- hai\nhttps://example.com")
    assert "*" not in out and "😊" not in out and "http" not in out and "- " not in out
    assert "Chào bạn!" in out and "link" in out
