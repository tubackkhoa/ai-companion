import uuid

from app.models import UserProfile
from app.services.memory.extraction import ProfileFieldUpdate
from app.services.memory.service import apply_profile_updates


def _profile():
    return UserProfile(user_id=uuid.uuid4(), interests=[], hobbies=[], goals=[], relationships=[], preferences={}, field_meta={})


def test_low_confidence_inference_is_ignored():
    p = _profile()
    n = apply_profile_updates(p, [ProfileFieldUpdate(field="occupation", value="engineer", confidence=0.5)], None)
    assert n == 0 and p.occupation is None


def test_explicit_statement_applies_and_lists_dedupe():
    p = _profile()
    ups = [
        ProfileFieldUpdate(field="preferred_name", value="Tú", explicit=True),
        ProfileFieldUpdate(field="interests", value="chạy bộ", confidence=0.9),
        ProfileFieldUpdate(field="interests", value="Chạy bộ", confidence=0.9),
        ProfileFieldUpdate(field="relationships", value="Lan", relation="sister", confidence=0.9),
    ]
    apply_profile_updates(p, ups, None)
    assert p.preferred_name == "Tú" and p.interests == ["chạy bộ"]
    assert p.relationships == [{"name": "Lan", "relation": "sister"}]


def test_user_set_field_is_not_overwritten_by_extraction():
    p = _profile()
    p.preferred_name = "Tu"
    p.field_meta = {"preferred_name": {"source": "user"}}
    apply_profile_updates(p, [ProfileFieldUpdate(field="preferred_name", value="Tony", explicit=True)], None)
    assert p.preferred_name == "Tu"
