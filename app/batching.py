"""按「每批 30 段核心 + 前后各 1 段上下文」构造模型请求批次。"""

from __future__ import annotations

from dataclasses import dataclass

from .config import DEFAULT_BATCH_SIZE, DEFAULT_CONTEXT_SIZE
from .segmenter import Segment


@dataclass(frozen=True)
class Batch:
    index: int
    window: tuple[Segment, ...]
    core_seqs: tuple[int, ...]
    context_before: tuple[int, ...]
    context_after: tuple[int, ...]

    def role_of(self, seq: int) -> str:
        return "core" if seq in self.core_seqs else "context"


def build_batches(
    segments: list[Segment],
    batch_size: int = DEFAULT_BATCH_SIZE,
    context_size: int = DEFAULT_CONTEXT_SIZE,
) -> list[Batch]:
    """切批：核心段数不超过 batch_size，上下文段不进入核心计数。"""
    if batch_size < 1:
        raise ValueError("batch_size 必须为正整数")
    if context_size < 0:
        raise ValueError("context_size 不能为负")

    ordered = sorted(segments, key=lambda item: item.seq)
    position = {segment.seq: index for index, segment in enumerate(ordered)}
    batches: list[Batch] = []
    for chunk_index, offset in enumerate(range(0, len(ordered), batch_size)):
        core = ordered[offset : offset + batch_size]
        first = position[core[0].seq]
        last = position[core[-1].seq]
        before = ordered[max(0, first - context_size) : first]
        after = ordered[last + 1 : last + 1 + context_size]
        window = tuple(before) + tuple(core) + tuple(after)
        batches.append(
            Batch(
                index=chunk_index,
                window=window,
                core_seqs=tuple(segment.seq for segment in core),
                context_before=tuple(segment.seq for segment in before),
                context_after=tuple(segment.seq for segment in after),
            )
        )
    return batches
