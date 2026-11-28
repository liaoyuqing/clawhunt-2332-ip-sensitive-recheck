"""把原始正文切成带全局 seq 与字符偏移的分段。"""

from __future__ import annotations

import re
from dataclasses import dataclass

DEFAULT_MAX_CHARS = 400

_PARAGRAPH_RE = re.compile(r"(?:[^\n]|\n(?!\n))+")
_SENTENCE_RE = re.compile(r"[^。！？；!?;]+[。！？；!?;]?")


@dataclass(frozen=True)
class Segment:
    seq: int
    text: str
    start: int
    end: int

    def __len__(self) -> int:
        return self.end - self.start


def _chunks(block: str, max_chars: int) -> list[tuple[str, int]]:
    """把超长段落按句子边界切成不超过 max_chars 的块，返回 (文本, 段内偏移)。"""
    chunks: list[tuple[str, int]] = []
    buffer = ""
    buffer_start = 0
    cursor = 0
    for match in _SENTENCE_RE.finditer(block):
        sentence = match.group(0)
        if not sentence:
            continue
        if not buffer:
            buffer_start = match.start()
        if len(buffer) + len(sentence) > max_chars and buffer:
            chunks.append((buffer, buffer_start))
            buffer = sentence
            buffer_start = match.start()
        else:
            buffer += sentence
        cursor = match.end()
    if buffer:
        chunks.append((buffer, buffer_start))
    if cursor < len(block):
        tail = block[cursor:]
        if chunks:
            last_text, last_start = chunks[-1]
            chunks[-1] = (last_text + tail, last_start)
        else:
            chunks.append((tail, 0))
    return chunks


def split_segments(text: str, max_chars: int = DEFAULT_MAX_CHARS) -> list[Segment]:
    """按空行切段；超长段再按句末标点切分。seq 从 1 开始，偏移相对原文。"""
    if not text or not text.strip():
        return []

    raw: list[tuple[str, int]] = []
    for match in _PARAGRAPH_RE.finditer(text):
        block = match.group(0)
        stripped = block.strip()
        if not stripped:
            continue
        base = match.start() + (len(block) - len(block.lstrip()))
        if len(stripped) <= max_chars:
            raw.append((stripped, base))
            continue
        for chunk, offset in _chunks(stripped, max_chars):
            chunk_text = chunk.strip()
            if not chunk_text:
                continue
            lead = len(chunk) - len(chunk.lstrip())
            raw.append((chunk_text, base + offset + lead))

    segments: list[Segment] = []
    for index, (chunk, _offset) in enumerate(raw, start=1):
        segments.append(Segment(seq=index, text=chunk, start=0, end=0))

    located: list[Segment] = []
    cursor = 0
    for segment in segments:
        position = text.find(segment.text, cursor)
        if position < 0:
            position = text.find(segment.text)
        if position < 0:
            continue
        located.append(
            Segment(seq=len(located) + 1, text=segment.text, start=position, end=position + len(segment.text))
        )
        cursor = position + len(segment.text)
    return located
