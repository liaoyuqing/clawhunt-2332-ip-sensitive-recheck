"""统一脱敏入口的本地实现（接口桩）。

生产环境由平台统一脱敏服务承担，本模块保持同一接口：redact(text) -> RedactionResult。
脱敏后文本交给模型；模型回传的 quote 先经 BlindMap.restore 还原，才能在原文里做逐字校验。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol

_TOKEN_RE = re.compile(r"<([A-Z]+)_([0-9]+)>")

# 同类区间重叠时的优先级：证件号优先于银行卡号，避免 18 位身份证被当成卡号。
_KIND_PRIORITY: dict[str, int] = {"EMAIL": 0, "IDCARD": 1, "BANKCARD": 2, "PHONE": 3}

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
    ("IDCARD", re.compile(r"(?<![0-9])[0-9]{17}[0-9Xx](?![0-9])")),
    ("BANKCARD", re.compile(r"(?<![0-9])[0-9]{16,19}(?![0-9])")),
    ("PHONE", re.compile(r"(?<![0-9])1[3-9][0-9]{9}(?![0-9])")),
)


class BlindMap:
    """占位符到原值的单向映射，只存在于内存，不落盘、不进日志。"""

    def __init__(self) -> None:
        self._values: dict[str, str] = {}
        self._by_value: dict[tuple[str, str], str] = {}
        self._counters: dict[str, int] = {}

    def mask(self, kind: str, value: str) -> str:
        key = (kind, value)
        existing = self._by_value.get(key)
        if existing is not None:
            return existing
        index = self._counters.get(kind, 0) + 1
        self._counters[kind] = index
        token = "<%s_%d>" % (kind, index)
        self._values[token] = value
        self._by_value[key] = token
        return token

    def restore(self, text: str) -> str:
        if not text:
            return text

        def _replace(match: re.Match[str]) -> str:
            return self._values.get(match.group(0), match.group(0))

        return _TOKEN_RE.sub(_replace, text)

    def token_count(self) -> int:
        return len(self._values)

    def __repr__(self) -> str:  # 不暴露原值
        return "BlindMap(tokens=%d)" % len(self._values)


@dataclass(frozen=True)
class RedactionResult:
    text: str
    blind: BlindMap
    spans: tuple[tuple[str, int, int], ...] = field(default=())

    @property
    def masked_count(self) -> int:
        return len(self.spans)


class Redactor(Protocol):
    def __call__(self, text: str) -> RedactionResult: ...


def _collect_spans(text: str) -> list[tuple[int, int, str]]:
    """收集所有候选区间，按起点升序、长度降序、类别优先级升序排序。"""
    matches: list[tuple[int, int, str]] = []
    for kind, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            matches.append((match.start(), match.end(), kind))
    matches.sort(key=lambda item: (item[0], -(item[1] - item[0]), _KIND_PRIORITY[item[2]]))
    return matches


def redact_with(text: str, blind: BlindMap) -> str:
    """用已有的还原映射做脱敏，保证同一原值在多段里拿到同一个占位符。"""
    if not text:
        return ""
    pieces: list[str] = []
    cursor = 0
    for start, end, kind in _collect_spans(text):
        if start < cursor:
            continue
        pieces.append(text[cursor:start])
        pieces.append(blind.mask(kind, text[start:end]))
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces)


def redact(text: str) -> RedactionResult:
    """把手机号、证件号、银行卡号、邮箱替换为占位符，返回脱敏文本与还原映射。"""
    if not text:
        return RedactionResult("", BlindMap(), ())

    blind = BlindMap()
    chosen: list[tuple[str, int, int]] = []
    pieces: list[str] = []
    cursor = 0
    for start, end, kind in _collect_spans(text):
        if start < cursor:
            continue
        pieces.append(text[cursor:start])
        pieces.append(blind.mask(kind, text[start:end]))
        chosen.append((kind, start, end))
        cursor = end
    pieces.append(text[cursor:])
    return RedactionResult("".join(pieces), blind, tuple(chosen))
