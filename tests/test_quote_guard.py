"""AC2：模型返回的 quote 不在原文中时，该条必须被丢弃（并有测试）。"""

from __future__ import annotations

import json

from app.batching import Batch
from app.model_client import MockModelClient, ModelFlag, parse_flags, validate_flags
from app.pipeline import analyze_document
from app.segmenter import Segment, split_segments


def _batch(segments: list[Segment]) -> Batch:
    return Batch(
        index=0,
        window=tuple(segments),
        core_seqs=tuple(segment.seq for segment in segments),
        context_before=(),
        context_after=(),
    )


def _flag(seq: int, quote: str, confidence: float = 0.9, flag_type: str = "third_party_personal") -> dict:
    return {
        "seq": seq,
        "quote": quote,
        "flag_type": flag_type,
        "reason": "测试用例",
        "confidence": confidence,
    }


def test_hallucinated_quote_is_dropped_with_reason() -> None:
    segments = split_segments("第一段正常。\n\n第二段写着保密条款四个字。")
    batch = _batch(segments)
    from app.anonymize import BlindMap

    result = validate_flags(
        [_flag(2, "保密条款"), _flag(2, "原文里根本没有这句话")],
        batch=batch,
        blind=BlindMap(),
        min_confidence=0.5,
    )
    assert [flag.quote for flag in result.flags] == ["保密条款"]
    assert len(result.dropped) == 1
    record = result.dropped[0]
    assert record.reason == "quote_not_verbatim"
    assert record.quote == "原文里根本没有这句话"
    assert record.seq == 2


def test_quote_with_added_punctuation_is_not_verbatim() -> None:
    segments = split_segments("保密条款需要单独保管。")
    batch = _batch(segments)
    from app.anonymize import BlindMap

    result = validate_flags(
        [_flag(1, "保密条款需要单独保管。！")], batch=batch, blind=BlindMap(), min_confidence=0.5
    )
    assert result.flags == []
    assert result.dropped[0].reason == "quote_not_verbatim"


def test_quote_pointing_at_wrong_segment_is_dropped() -> None:
    segments = split_segments("甲段提到保密条款。\n\n乙段什么也没有。")
    batch = _batch(segments)
    from app.anonymize import BlindMap

    # 片段确实存在于文档，但不在它自称的 seq 里
    result = validate_flags([_flag(2, "保密条款")], batch=batch, blind=BlindMap(), min_confidence=0.5)
    assert result.flags == []
    assert result.dropped[0].reason == "quote_not_verbatim"


def test_quote_on_context_segment_is_rejected() -> None:
    segments = split_segments("上一段上下文。\n\n本段核心内容。")
    batch = Batch(index=1, window=tuple(segments), core_seqs=(2,), context_before=(1,), context_after=())
    from app.anonymize import BlindMap

    result = validate_flags([_flag(1, "上一段上下文")], batch=batch, blind=BlindMap(), min_confidence=0.5)
    assert result.flags == []
    assert result.dropped[0].reason == "context_segment"


def test_empty_and_too_long_quotes_are_dropped() -> None:
    segments = split_segments("短段。")
    batch = _batch(segments)
    from app.anonymize import BlindMap

    result = validate_flags(
        [_flag(1, ""), _flag(1, "短" * 201)], batch=batch, blind=BlindMap(), min_confidence=0.5
    )
    assert result.flags == []
    reasons = {record.reason for record in result.dropped}
    assert reasons == {"quote_too_short", "quote_too_long"}


def test_low_confidence_model_only_flag_is_dropped() -> None:
    segments = split_segments("保密条款需要单独保管。")
    batch = _batch(segments)
    from app.anonymize import BlindMap

    result = validate_flags([_flag(1, "保密条款", confidence=0.49)], batch=batch, blind=BlindMap(), min_confidence=0.5)
    assert result.flags == []
    assert result.dropped[0].reason == "low_confidence"


def test_hallucination_is_visible_end_to_end(settings, sample_text) -> None:
    """端到端：模型穿插编造引用时，编造的条目被丢弃、真实的条目保留。"""
    client = MockModelClient(keywords={"保密条款": "unpublished_business"}, hallucinate_every=1)
    result = analyze_document(sample_text, settings=settings, client=client)
    dropped_reasons = [record.reason for batch in result.model_batches for record in batch.dropped]
    assert "quote_not_verbatim" in dropped_reasons
    accepted = [flag for flag in result.flags if flag.detector in ("model", "rule+model")]
    assert accepted, "真实命中不应被一并丢弃"
    for flag in accepted:
        segment = next(segment for segment in result.segments if segment.seq == flag.seq)
        assert flag.quote in segment.text


def test_parse_flags_tolerates_fences_and_prose() -> None:
    raw = (
        "这里是一些说明\n```json\n"
        '{"flags":[{"seq":1,"quote":"甲","flag_type":"other","reason":"r","confidence":0.6}]}\n'
        "```\n结束"
    )
    flags = parse_flags(raw)
    assert len(flags) == 1
    assert flags[0]["quote"] == "甲"


def test_parse_flags_rejects_non_json() -> None:
    from app.model_client import ModelError

    try:
        parse_flags("完全不是 JSON")
    except ModelError as exc:
        assert "JSON" in str(exc)
    else:
        raise AssertionError("应当抛出 ModelError")


def test_restored_placeholder_quote_is_verbatim() -> None:
    """模型看到的是脱敏文本，引用里的占位符还原后仍能逐字命中原文。"""
    from app.anonymize import BlindMap, redact_with

    blind = BlindMap()
    original = "对接人留了手机号 13900001234，请注意保密。"
    masked = redact_with(original, blind)
    assert "<PHONE_1>" in masked
    # 分段建立在原文上；模型看到的是脱敏文本，返回的引用里带占位符
    segments = split_segments(original)
    batch = _batch(segments)
    result = validate_flags(
        [_flag(1, "手机号 <PHONE_1>", confidence=0.8)], batch=batch, blind=blind, min_confidence=0.5
    )
    assert len(result.flags) == 1
    assert result.flags[0].quote == "手机号 13900001234"
    assert result.flags[0].quote in original
