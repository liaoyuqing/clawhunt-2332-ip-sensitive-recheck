"""统一脱敏入口测试。"""

from __future__ import annotations

from app.anonymize import BlindMap, redact, redact_with


def test_phone_id_and_email_are_masked() -> None:
    text = "手机 13900001234，证件 110101199003071234，邮箱 chen.mo@example-firm.cn"
    result = redact(text)
    assert "13900001234" not in result.text
    assert "110101199003071234" not in result.text
    assert "chen.mo@example-firm.cn" not in result.text
    assert "<PHONE_1>" in result.text
    assert "<IDCARD_1>" in result.text
    assert "<EMAIL_1>" in result.text
    assert result.masked_count == 3


def test_restore_returns_original_values() -> None:
    text = "手机 13900001234"
    result = redact(text)
    assert result.blind.restore(result.text) == text


def test_same_value_gets_same_placeholder() -> None:
    blind = BlindMap()
    first = redact_with("手机 13900001234", blind)
    second = redact_with("再写一次 13900001234", blind)
    assert "<PHONE_1>" in first and "<PHONE_1>" in second
    assert blind.token_count() == 1


def test_placeholder_texts_survive_round_trip() -> None:
    blind = BlindMap()
    masked = redact_with("证件 110101199003071234", blind)
    assert blind.restore(masked) == "证件 110101199003071234"


def test_blind_map_repr_does_not_leak_values() -> None:
    blind = BlindMap()
    redact_with("手机 13900001234", blind)
    assert "13900001234" not in repr(blind)


def test_empty_text_is_safe() -> None:
    result = redact("")
    assert result.text == ""
    assert result.blind.token_count() == 0
