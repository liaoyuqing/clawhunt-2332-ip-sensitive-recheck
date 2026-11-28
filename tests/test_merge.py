"""AC3：同一片段被规则与模型重复命中时只写 1 条记录（有测试）。"""

from __future__ import annotations

from app.merge import merge_flags
from app.model_client import ModelFlag, MockModelClient
from app.pipeline import analyze_document
from app.rules import RuleHit, detect_rules
from app.segmenter import Segment, split_segments
from tools.fixtures import MODEL_KEYWORDS, WEAK_KEYWORDS


def _segment(text: str, seq: int = 1) -> Segment:
    return Segment(seq=seq, text=text, start=0, end=len(text))


def _rule_hit(segment: Segment, quote: str, flag_type: str = "third_party_personal") -> RuleHit:
    start = segment.text.index(quote)
    return RuleHit(
        seq=segment.seq,
        start=start,
        end=start + len(quote),
        quote=quote,
        flag_type=flag_type,
        rule_id="R-PII-PHONE",
        confidence=0.95,
        note="手机号",
    )


def _model_flag(
    segment: Segment, quote: str, confidence: float = 0.8, flag_type: str = "third_party_personal"
) -> ModelFlag:
    start = segment.text.index(quote)
    return ModelFlag(
        seq=segment.seq,
        quote=quote,
        flag_type=flag_type,
        reason="模型命中",
        confidence=confidence,
        start=start,
        end=start + len(quote),
    )


def test_identical_span_from_both_detectors_merges_to_one_record() -> None:
    segment = _segment("对接人手机号 13900001234 可联系。")
    merged = merge_flags(
        [_rule_hit(segment, "13900001234")],
        [_model_flag(segment, "13900001234")],
        [segment],
    )
    assert len(merged.flags) == 1
    record = merged.flags[0]
    assert record.detector == "rule+model"
    assert record.sources == 2
    assert merged.records_written == 1
    assert merged.cross_detector_merges == 1


def test_overlapping_but_not_identical_span_also_merges() -> None:
    segment = _segment("对接人手机号 13900001234 可联系。")
    merged = merge_flags(
        [_rule_hit(segment, "13900001234")],
        [_model_flag(segment, "手机号 13900001234")],
        [segment],
    )
    assert len(merged.flags) == 1
    record = merged.flags[0]
    assert record.detector == "rule+model"
    assert record.quote == "手机号 13900001234"
    assert record.start == segment.text.index("手机号")


def test_contained_span_merges() -> None:
    segment = _segment("保密条款约定双方不得对外披露细节。")
    merged = merge_flags(
        [_rule_hit(segment, "保密条款", flag_type="unpublished_business")],
        [_model_flag(segment, "保密条款约定双方不得对外披露", flag_type="unpublished_business")],
        [segment],
    )
    assert len(merged.flags) == 1
    assert merged.flags[0].detector == "rule+model"
    assert merged.flags[0].flag_type == "unpublished_business"


def test_non_overlapping_spans_stay_separate() -> None:
    segment = _segment("对接人陈默留了手机号 13900001234。")
    merged = merge_flags(
        [_rule_hit(segment, "13900001234")],
        [_model_flag(segment, "对接人陈默")],
        [segment],
    )
    assert len(merged.flags) == 2
    assert {flag.detector for flag in merged.flags} == {"rule", "model"}


def test_duplicate_model_flags_collapse_to_one() -> None:
    segment = _segment("保密条款需要单独保管。")
    merged = merge_flags(
        [],
        [_model_flag(segment, "保密条款"), _model_flag(segment, "保密条款")],
        [segment],
    )
    assert len(merged.flags) == 1
    assert merged.same_detector_duplicates == 1


def test_merged_confidence_keeps_both_signals() -> None:
    segment = _segment("对接人手机号 13900001234 可联系。")
    merged = merge_flags(
        [_rule_hit(segment, "13900001234")],
        [_model_flag(segment, "13900001234", confidence=0.72)],
        [segment],
    )
    record = merged.flags[0]
    assert record.confidence == 0.95
    assert record.model_confidence == 0.72


def test_dedupe_off_produces_duplicates_as_control() -> None:
    """反向对照：关掉合并会写出 2 条，证明去重逻辑确实在起作用。"""
    segment = _segment("对接人手机号 13900001234 可联系。")
    merged = merge_flags(
        [_rule_hit(segment, "13900001234")],
        [_model_flag(segment, "13900001234")],
        [segment],
        dedupe=False,
    )
    assert len(merged.flags) == 2
    assert merged.records_written == 2


def test_two_types_on_different_spans_keep_own_type() -> None:
    segment = _segment("内部底价与手机号 13900001234 都在这一句。")
    merged = merge_flags(
        [_rule_hit(segment, "13900001234", flag_type="third_party_personal")],
        [_model_flag(segment, "内部底价", flag_type="unpublished_business")],
        [segment],
    )
    assert len(merged.flags) == 2
    types = {flag.quote: flag.flag_type for flag in merged.flags}
    assert types["13900001234"] == "third_party_personal"
    assert types["内部底价"] == "unpublished_business"


def test_end_to_end_no_duplicate_records(settings, sample_text) -> None:
    client = MockModelClient(keywords=MODEL_KEYWORDS, weak_keywords=WEAK_KEYWORDS)
    result = analyze_document(sample_text, settings=settings, client=client)
    keys = [(flag.seq, flag.start, flag.end, flag.flag_type) for flag in result.flags]
    assert len(keys) == len(set(keys)), "同一片段被写入了多条记录"
    for flag in result.flags:
        segment = next(segment for segment in result.segments if segment.seq == flag.seq)
        assert segment.text[flag.start : flag.end] == flag.quote


def test_rule_detection_is_stable_for_phone_and_terms() -> None:
    segments = split_segments("手机号 13900001234，另有保密条款。")
    hits = detect_rules(segments)
    assert {hit.quote for hit in hits} >= {"13900001234", "保密条款"}
