"""批处理测试：每批 30 段核心 + 前后各 1 段上下文。"""

from __future__ import annotations

from app.batching import build_batches
from app.segmenter import Segment


def _segments(count: int) -> list[Segment]:
    return [Segment(seq=index, text="第%d段" % index, start=index * 10, end=index * 10 + 4) for index in range(1, count + 1)]


def test_batches_hold_thirty_core_segments() -> None:
    batches = build_batches(_segments(65), batch_size=30, context_size=1)
    assert len(batches) == 3
    assert [len(batch.core_seqs) for batch in batches] == [30, 30, 5]


def test_first_batch_has_no_leading_context() -> None:
    batches = build_batches(_segments(65), batch_size=30, context_size=1)
    assert batches[0].context_before == ()
    assert batches[0].context_after == (31,)


def test_middle_batch_has_both_sides_context() -> None:
    batches = build_batches(_segments(65), batch_size=30, context_size=1)
    middle = batches[1]
    assert middle.core_seqs[0] == 31 and middle.core_seqs[-1] == 60
    assert middle.context_before == (30,)
    assert middle.context_after == (61,)
    assert middle.role_of(30) == "context"
    assert middle.role_of(31) == "core"


def test_last_batch_has_no_trailing_context() -> None:
    batches = build_batches(_segments(65), batch_size=30, context_size=1)
    last = batches[-1]
    assert last.core_seqs == (61, 62, 63, 64, 65)
    assert last.context_before == (60,)
    assert last.context_after == ()


def test_core_and_context_partition_the_window() -> None:
    batches = build_batches(_segments(65), batch_size=30, context_size=1)
    for batch in batches:
        window_seqs = [segment.seq for segment in batch.window]
        assert sorted(window_seqs) == sorted(batch.core_seqs + batch.context_before + batch.context_after)
        assert len(window_seqs) == len(set(window_seqs))


def test_invalid_arguments_raise() -> None:
    import pytest

    with pytest.raises(ValueError):
        build_batches(_segments(5), batch_size=0)
    with pytest.raises(ValueError):
        build_batches(_segments(5), context_size=-1)
