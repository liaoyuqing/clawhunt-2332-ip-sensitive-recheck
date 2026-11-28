"""分段测试。"""

from __future__ import annotations

from app.segmenter import split_segments


def test_paragraphs_become_segments_with_global_offsets() -> None:
    text = "第一段内容。\n\n第二段内容。\n\n第三段内容。"
    segments = split_segments(text)
    assert [segment.seq for segment in segments] == [1, 2, 3]
    for segment in segments:
        assert text[segment.start : segment.end] == segment.text


def test_blank_lines_are_not_segments() -> None:
    text = "第一段。\n\n\n\n第二段。"
    segments = split_segments(text)
    assert len(segments) == 2


def test_long_paragraph_is_split_by_sentence() -> None:
    sentence = "这是一句用于切分的测试句子，长度固定。"
    text = sentence * 40
    segments = split_segments(text, max_chars=200)
    assert len(segments) > 1
    assert all(len(segment.text) <= 200 for segment in segments)
    assert "".join(segment.text for segment in segments).replace("\n", "") == text.replace("\n", "")


def test_segments_do_not_overlap() -> None:
    text = "甲。\n\n乙。\n\n丙。"
    segments = split_segments(text)
    for left, right in zip(segments, segments[1:]):
        assert left.end <= right.start


def test_empty_text_returns_no_segments() -> None:
    assert split_segments("   \n\n  ") == []
