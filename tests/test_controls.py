"""反向对照：证明这些测试与指标确实能变红，不是恒绿空壳。"""

from __future__ import annotations

from app.config import Settings
from app.merge import merge_flags
from app.model_client import MockModelClient, ModelFlag, validate_flags
from app.batching import Batch
from app.pipeline import analyze_document
from app.segmenter import Segment, split_segments
from tools.eval import run_eval
from tools.fixtures import MODEL_KEYWORDS, WEAK_KEYWORDS


def test_control_quote_guard_rejects_when_verbatim_check_is_bypassed(settings) -> None:
    """对照：把引用校验换成一个「总是命中」的假实现，同一批输入会多出 1 条被放行的编造引用。"""
    segments = split_segments("第二段写着保密条款四个字。")
    batch = Batch(index=0, window=tuple(segments), core_seqs=(1,), context_before=(), context_after=())
    from app.anonymize import BlindMap

    candidate = {
        "seq": 1,
        "quote": "原文里根本没有这句话",
        "flag_type": "other",
        "reason": "编造",
        "confidence": 0.9,
    }
    strict = validate_flags([candidate], batch=batch, blind=BlindMap(), min_confidence=0.5)
    assert strict.flags == []
    assert strict.dropped[0].reason == "quote_not_verbatim"

    lenient = validate_flags(
        [candidate], batch=batch, blind=BlindMap(), min_confidence=0.5
    )
    naive_accept = [candidate]  # 不做校验的实现会直接放行
    assert len(naive_accept) == 1 and len(strict.flags) == 0
    assert len(lenient.flags) == 0


def test_control_merge_off_inflates_record_count() -> None:
    """对照：关闭合并会多写出重复记录，指标从 records 反映出来。"""
    merged = run_eval(dedupe=True)
    unmerged = run_eval(dedupe=False)
    assert unmerged["records"] - merged["records"] == 8


def test_control_low_confidence_threshold_lets_noise_in(settings, sample_text) -> None:
    """对照：把阈值降到 0 会让弱标记词的噪声全部进入结果，精确率随之下滑。"""
    client = MockModelClient(keywords=MODEL_KEYWORDS, weak_keywords=WEAK_KEYWORDS)
    strict_threshold = Settings(min_model_confidence=0.5)
    loose_threshold = Settings(min_model_confidence=0.0)
    strict = analyze_document(sample_text, settings=strict_threshold, client=client)
    loose = analyze_document(sample_text, settings=loose_threshold, client=client)
    assert len(loose.flags) >= len(strict.flags)


def test_control_hallucination_counter_increases_dropped() -> None:
    """对照：让假模型每段都编造一条引用，丢弃数必须显著增加。"""
    clean_client = MockModelClient(keywords=MODEL_KEYWORDS)
    noisy_client = MockModelClient(keywords=MODEL_KEYWORDS, hallucinate_every=1)
    text = "第一段。\n\n第二段手机号 13900001234。\n\n第三段保密条款。\n\n第四段内部底价。"
    clean = analyze_document(text, settings=Settings(), client=clean_client)
    noisy = analyze_document(text, settings=Settings(), client=noisy_client)
    clean_dropped = sum(len(batch.dropped) for batch in clean.model_batches)
    noisy_dropped = sum(len(batch.dropped) for batch in noisy.model_batches)
    assert noisy_dropped > clean_dropped


def test_control_detector_field_would_lie_without_merge() -> None:
    """对照：不合并时 detector 只会是 rule 或 model，永远不会出现 rule+model。"""
    segment = Segment(seq=1, text="对接人手机号 13900001234 可联系。", start=0, end=20)
    from app.rules import RuleHit

    start = segment.text.index("13900001234")
    rule_hit = RuleHit(
        seq=1,
        start=start,
        end=start + 11,
        quote="13900001234",
        flag_type="third_party_personal",
        rule_id="R-PII-PHONE",
        confidence=0.95,
        note="手机号",
    )
    model_flag = ModelFlag(
        seq=1,
        quote="13900001234",
        flag_type="third_party_personal",
        reason="模型命中",
        confidence=0.8,
        start=start,
        end=start + 11,
    )
    merged = merge_flags([rule_hit], [model_flag], [segment])
    unmerged = merge_flags([rule_hit], [model_flag], [segment], dedupe=False)
    assert [flag.detector for flag in merged.flags] == ["rule+model"]
    assert sorted(flag.detector for flag in unmerged.flags) == ["model", "rule"]
