"""规则层：确定性正则与关键词命中，负责基础敏感项。

规则在原文（未脱敏）上运行，结果与模型命中在合并层对齐；
规则只标记，不做处置，也不推断金额与业务结论。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .segmenter import Segment


@dataclass(frozen=True)
class Rule:
    id: str
    flag_type: str
    pattern: re.Pattern[str]
    confidence: float
    note: str


def _keywords(words: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile("|".join(re.escape(word) for word in words))


RULES: tuple[Rule, ...] = (
    Rule(
        id="R-PII-PHONE",
        flag_type="third_party_personal",
        pattern=re.compile(r"(?<![0-9])1[3-9][0-9]{9}(?![0-9])"),
        confidence=0.95,
        note="手机号",
    ),
    Rule(
        id="R-PII-IDCARD",
        flag_type="third_party_personal",
        pattern=re.compile(r"(?<![0-9])[0-9]{17}[0-9Xx](?![0-9])"),
        confidence=0.95,
        note="证件号码",
    ),
    Rule(
        id="R-PII-EMAIL",
        flag_type="third_party_personal",
        pattern=re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),
        confidence=0.95,
        note="邮箱地址",
    ),
    Rule(
        id="R-PII-ADDRESS",
        flag_type="third_party_personal",
        pattern=_keywords(("家庭住址", "家住", "收件地址", "详细住址")),
        confidence=0.9,
        note="住址线索",
    ),
    Rule(
        id="R-BIZ-CONFIDENTIAL",
        flag_type="unpublished_business",
        pattern=_keywords(("内部底价", "商务底价", "保密条款", "内部测算", "内部名单", "尚未公开")),
        confidence=0.9,
        note="未公开经营信息",
    ),
    Rule(
        id="R-BRAND-UNAUTHORIZED",
        flag_type="unlicensed_brand",
        pattern=_keywords(("未经授权", "未获授权", "擅自使用商标")),
        confidence=0.9,
        note="未授权品牌线索",
    ),
    Rule(
        id="R-OTHER-INTERNAL",
        flag_type="other",
        pattern=_keywords(("内部资料", "禁止外传", "仅限内部")),
        confidence=0.85,
        note="内部流通标识",
    ),
)


@dataclass(frozen=True)
class RuleHit:
    seq: int
    start: int
    end: int
    quote: str
    flag_type: str
    rule_id: str
    confidence: float
    note: str

    def as_dict(self) -> dict:
        return {
            "seq": self.seq,
            "start": self.start,
            "end": self.end,
            "quote": self.quote,
            "flag_type": self.flag_type,
            "rule_id": self.rule_id,
            "confidence": self.confidence,
        }


def detect_rules(segments: list[Segment], rules: tuple[Rule, ...] = RULES) -> list[RuleHit]:
    """在每段原文上跑全部规则；同一规则内的重叠命中只保留最左一条。"""
    hits: list[RuleHit] = []
    for segment in segments:
        for rule in rules:
            spans: list[tuple[int, int]] = []
            for match in rule.pattern.finditer(segment.text):
                start, end = match.span()
                if start == end:
                    continue
                if any(start < used_end and used_start < end for used_start, used_end in spans):
                    continue
                spans.append((start, end))
                hits.append(
                    RuleHit(
                        seq=segment.seq,
                        start=start,
                        end=end,
                        quote=segment.text[start:end],
                        flag_type=rule.flag_type,
                        rule_id=rule.id,
                        confidence=rule.confidence,
                        note=rule.note,
                    )
                )
    hits.sort(key=lambda item: (item.seq, item.start, item.end, item.rule_id))
    return hits
