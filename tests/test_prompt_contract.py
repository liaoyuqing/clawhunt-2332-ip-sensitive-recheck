"""提示词契约测试：ip.sensitive.v1 的字段、类别与约束必须与代码一致。"""

from __future__ import annotations

import json
from pathlib import Path

from app.config import FLAG_TYPES, MAX_REASON_CHARS
from app.model_client import PROMPT_PLACEHOLDER, PROMPT_VERSION, load_prompt_text

ROOT = Path(__file__).resolve().parent.parent


def test_prompt_file_exists_and_declares_version() -> None:
    text = load_prompt_text()
    assert PROMPT_VERSION in text
    assert "# ip.sensitive.v1" in text


def test_prompt_has_segment_placeholder_and_sentinel() -> None:
    text = load_prompt_text()
    assert PROMPT_PLACEHOLDER in text
    assert "<segments>" in text and "</segments>" in text


def test_prompt_lists_all_flag_types() -> None:
    text = load_prompt_text()
    for flag_type in FLAG_TYPES:
        assert flag_type in text, flag_type


def test_prompt_requires_verbatim_quote_and_reason_limit() -> None:
    text = load_prompt_text()
    assert "逐字" in text
    assert str(MAX_REASON_CHARS) in text


def test_prompt_spec_matches_code_constants() -> None:
    spec = json.loads((ROOT / "prompts" / "ip.sensitive.v1.json").read_text(encoding="utf-8"))
    assert spec["prompt_version"] == PROMPT_VERSION
    assert spec["batch_size"] == 30
    assert spec["context_segments"] == 1
    assert spec["flag_types"] == list(FLAG_TYPES)
    assert spec["fields"] == ["seq", "quote", "flag_type", "reason", "confidence"]
    assert spec["max_reason_chars"] == MAX_REASON_CHARS
    assert spec["min_model_confidence"] == 0.5
    assert spec["initial_disposition"] == "pending"
    assert spec["quote_must_be_verbatim"] is True


def test_prompt_states_no_direct_outbound_and_no_amount_math() -> None:
    text = load_prompt_text()
    assert "不得直接对外发送" in text or "不直接对外发送" in text or "由员工" in text
    assert "不计算金额" in text
    assert "宁可多标" in text
