"""合并层：把规则命中与模型标记按「同一片段」折叠成一条记录。

合并判据（任一成立即视为同一片段）：
1. 两段区间在同一分段内相交；
2. 一段完整包含另一段。

合并后的记录：
- detector：rule / model / rule+model；
- flag_type：以规则类别为准（规则类别更确定），仅模型命中时用模型类别；
- confidence：取两者较高值，并保留 model_confidence 供复核参考；
- quote：取合并后区间在该段原文中的逐字切片。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .model_client import ModelFlag
from .rules import RuleHit
from .segmenter import Segment


@dataclass
class MergedFlag:
    seq: int
    start: int
    end: int
    quote: str
    flag_type: str
    detector: str
    confidence: float
    reason: str
    rule_ids: tuple[str, ...] = ()
    model_confidence: float | None = None
    sources: int = 1

    def as_dict(self) -> dict:
        return {
            "seq": self.seq,
            "start": self.start,
            "end": self.end,
            "quote": self.quote,
            "flag_type": self.flag_type,
            "detector": self.detector,
            "confidence": self.confidence,
            "reason": self.reason,
            "rule_ids": list(self.rule_ids),
            "model_confidence": self.model_confidence,
        }


@dataclass
class MergeResult:
    flags: list[MergedFlag] = field(default_factory=list)
    rule_hits: int = 0
    model_flags: int = 0
    cross_detector_merges: int = 0
    same_detector_duplicates: int = 0
    records_written: int = 0

    def stats(self) -> dict:
        return {
            "rule_hits": self.rule_hits,
            "model_flags": self.model_flags,
            "candidates": self.rule_hits + self.model_flags,
            "cross_detector_merges": self.cross_detector_merges,
            "same_detector_duplicates": self.same_detector_duplicates,
            "records_written": self.records_written,
        }


def _overlaps(left_start: int, left_end: int, right_start: int, right_end: int) -> bool:
    if left_start == right_start and left_end == right_end:
        return True
    return left_start < right_end and right_start < left_end


def merge_flags(
    rule_hits: list[RuleHit],
    model_flags: list[ModelFlag],
    segments: list[Segment],
    dedupe: bool = True,
) -> MergeResult:
    """合并两类候选。dedupe=False 时每条候选各写一条，用于反向对照实验。"""
    text_by_seq = {segment.seq: segment.text for segment in segments}
    result = MergeResult(rule_hits=len(rule_hits), model_flags=len(model_flags))

    buckets: dict[int, list[tuple[int, int, str, object]]] = {}
    for hit in rule_hits:
        buckets.setdefault(hit.seq, []).append((hit.start, hit.end, "rule", hit))
    for flag in model_flags:
        buckets.setdefault(flag.seq, []).append((flag.start, flag.end, "model", flag))

    for seq in sorted(buckets):
        items = sorted(buckets[seq], key=lambda item: (item[0], -item[1]))
        if not dedupe:
            for start, end, kind, payload in items:
                result.flags.append(_single(seq, start, end, kind, payload))
            continue

        clusters: list[list[tuple[int, int, str, object]]] = []
        for item in items:
            placed = False
            for cluster in clusters:
                if any(_overlaps(item[0], item[1], member[0], member[1]) for member in cluster):
                    cluster.append(item)
                    placed = True
                    break
            if not placed:
                clusters.append([item])
        for cluster in clusters:
            merged = _combine(seq, cluster)
            merged.quote = text_by_seq.get(seq, "")[merged.start : merged.end]
            sources = len(cluster)
            if sources > 1:
                kinds = {member[2] for member in cluster}
                if len(kinds) > 1:
                    result.cross_detector_merges += 1
                else:
                    result.same_detector_duplicates += sources - 1
            merged.sources = sources
            result.flags.append(merged)

    result.flags.sort(key=lambda flag: (flag.seq, flag.start, flag.end))
    result.records_written = len(result.flags)
    return result


def _single(seq: int, start: int, end: int, kind: str, payload: object) -> MergedFlag:
    text = payload.quote  # type: ignore[attr-defined]
    if kind == "rule":
        hit = payload
        return MergedFlag(
            seq=seq,
            start=start,
            end=end,
            quote=text,
            flag_type=hit.flag_type,  # type: ignore[attr-defined]
            detector="rule",
            confidence=hit.confidence,  # type: ignore[attr-defined]
            reason=hit.note,  # type: ignore[attr-defined]
            rule_ids=(hit.rule_id,),  # type: ignore[attr-defined]
        )
    flag = payload
    return MergedFlag(
        seq=seq,
        start=start,
        end=end,
        quote=text,
        flag_type=flag.flag_type,  # type: ignore[attr-defined]
        detector="model",
        confidence=flag.confidence,  # type: ignore[attr-defined]
        reason=flag.reason,  # type: ignore[attr-defined]
        model_confidence=flag.confidence,  # type: ignore[attr-defined]
    )


def _combine(seq: int, cluster: list[tuple[int, int, str, object]]) -> MergedFlag:
    rules = [member[3] for member in cluster if member[2] == "rule"]
    models = [member[3] for member in cluster if member[2] == "model"]
    start = min(member[0] for member in cluster)
    end = max(member[1] for member in cluster)

    if rules and models:
        detector = "rule+model"
    elif rules:
        detector = "rule"
    else:
        detector = "model"

    if rules:
        primary = sorted(rules, key=lambda item: item.rule_id)[0]  # type: ignore[attr-defined]
        flag_type = primary.flag_type  # type: ignore[attr-defined]
        rule_ids = tuple(sorted({item.rule_id for item in rules}))  # type: ignore[attr-defined]
        base_reason = primary.note  # type: ignore[attr-defined]
    else:
        flag_type = models[0].flag_type  # type: ignore[attr-defined]
        rule_ids = ()
        base_reason = models[0].reason  # type: ignore[attr-defined]

    confidences = [item.confidence for item in rules] + [item.confidence for item in models]  # type: ignore[attr-defined]
    confidence = round(max(confidences), 3) if confidences else 0.0
    model_confidence = round(max(item.confidence for item in models), 3) if models else None  # type: ignore[attr-defined]

    if rules and models:
        reason = models[0].reason or base_reason  # type: ignore[attr-defined]
        if not reason:
            reason = base_reason
    else:
        reason = base_reason

    return MergedFlag(
        seq=seq,
        start=start,
        end=end,
        quote="",
        flag_type=flag_type,
        detector=detector,
        confidence=confidence,
        reason=reason,
        rule_ids=rule_ids,
        model_confidence=model_confidence,
    )
