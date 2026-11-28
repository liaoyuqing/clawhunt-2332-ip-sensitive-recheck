"""端到端流水线：脱敏 -> 分段 -> 规则 -> 模型复判 -> 合并 -> 落库。

调用顺序与需求一致：调用前经统一脱敏入口；输出作为 L1 草稿进入复核队列。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from .anonymize import redact
from .batching import build_batches
from .config import Settings
from .db import IpSensitiveFlag, write_flags
from .merge import MergeResult, merge_flags
from .model_client import ModelBatchResult, ModelClient, detect_with_model
from .rules import detect_rules
from .segmenter import Segment, split_segments


@dataclass
class PipelineResult:
    segments: list[Segment]
    merge: MergeResult
    model_batches: list[ModelBatchResult] = field(default_factory=list)
    prompt_chars: int = 0
    masked_values: int = 0
    rows: list[IpSensitiveFlag] = field(default_factory=list)

    @property
    def flags(self):
        return self.merge.flags

    def as_dict(self) -> dict:
        return {
            "segments": len(self.segments),
            "candidates": self.merge.stats(),
            "model_batches": [batch.as_dict() for batch in self.model_batches],
            "masked_values": self.masked_values,
            "prompt_chars": self.prompt_chars,
            "flags": [flag.as_dict() for flag in self.merge.flags],
        }


def analyze_document(
    text: str,
    settings: Settings,
    client: ModelClient,
    session: Session | None = None,
    org_id: str = "00000000-0000-0000-0000-000000000001",
    site_id: str = "00000000-0000-0000-0000-000000000002",
    document_id: str = "00000000-0000-0000-0000-000000000003",
    template: str | None = None,
    dedupe: bool = True,
) -> PipelineResult:
    """跑完整条链路，可选落库。返回逐条标记与统计。"""
    public = redact(text)
    segments = split_segments(text)
    batches = build_batches(segments, settings.batch_size, settings.context_size)
    rule_hits = detect_rules(segments)
    model_flags, batch_results = detect_with_model(
        segments, batches, client=client, blind=public.blind, settings=settings, template=template
    )
    merged = merge_flags(rule_hits, model_flags, segments, dedupe=dedupe)
    result = PipelineResult(
        segments=segments,
        merge=merged,
        model_batches=batch_results,
        masked_values=public.blind.token_count(),
    )
    if session is not None:
        result.rows = write_flags(session, merged.flags, org_id, site_id, document_id)
        session.commit()
    return result
