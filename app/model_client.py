"""模型调用层：渲染提示词、解析 JSON、按段做逐字引用校验与置信度过滤。

默认 provider=mock，用确定性假模型驱动全流程，不需要网络与密钥；
provider=http 时走 OpenAI 兼容接口，密钥只从环境变量读取。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Protocol

from .anonymize import BlindMap, redact_with
from .batching import Batch
from .config import FLAG_TYPES, MAX_QUOTE_CHARS, MAX_REASON_CHARS, Settings
from .segmenter import Segment

PROMPT_PATH = "prompts/ip.sensitive.v1.md"
PROMPT_VERSION = "ip.sensitive.v1"
PROMPT_PLACEHOLDER = "{{SEGMENTS_JSON}}"
PAYLOAD_OPEN = "<segments>"
PAYLOAD_CLOSE = "</segments>"

_FENCE_RE = re.compile(r"^\s*\`\`\`(?:json)?\s*|\s*\`\`\`\s*$", re.IGNORECASE)


class ModelError(RuntimeError):
    """模型不可用或返回不可解析的内容。"""


class ModelClient(Protocol):
    model_name: str

    def complete(self, prompt: str) -> str: ...


# --------------------------------------------------------------------------
# 提示词渲染
# --------------------------------------------------------------------------


def load_prompt_text() -> str:
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent / PROMPT_PATH
    return path.read_text(encoding="utf-8")


def render_prompt(
    template: str, batch: Batch, mask: Callable[[str], str] | None = None
) -> str:
    """渲染提示词。mask 是统一脱敏入口，模型只看到脱敏后的分段文本。"""
    payload = [
        {
            "seq": segment.seq,
            "role": batch.role_of(segment.seq),
            "text": segment.text if mask is None else mask(segment.text),
        }
        for segment in batch.window
    ]
    body = json.dumps(payload, ensure_ascii=False, indent=1)
    return template.replace(PROMPT_PLACEHOLDER, body)


# --------------------------------------------------------------------------
# 解析与校验
# --------------------------------------------------------------------------


def parse_flags(raw: str) -> list[dict[str, Any]]:
    """从模型输出里取出 flags 数组；容忍代码块围栏与前后多余文字。"""
    if raw is None:
        raise ModelError("模型返回为空")
    text = _FENCE_RE.sub("", raw.strip())
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise ModelError("模型输出不是合法 JSON") from None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise ModelError("模型输出不是合法 JSON") from exc
    if not isinstance(data, dict):
        raise ModelError("模型输出顶层必须是 JSON 对象")
    flags = data.get("flags")
    if flags is None:
        raise ModelError("模型输出缺少 flags 字段")
    if not isinstance(flags, list):
        raise ModelError("flags 必须是数组")
    return [item for item in flags if isinstance(item, dict)]


def _coerce_confidence(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number:  # NaN
        return 0.0
    return min(1.0, max(0.0, number))


@dataclass(frozen=True)
class DropRecord:
    """被丢弃的候选与原因，写进评测证据，便于逐条追溯。"""

    seq: Any
    quote: str
    reason: str
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"seq": self.seq, "quote": self.quote, "reason": self.reason, "detail": self.detail}


@dataclass
class ModelFlag:
    seq: int
    quote: str
    flag_type: str
    reason: str
    confidence: float
    start: int
    end: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "quote": self.quote,
            "flag_type": self.flag_type,
            "reason": self.reason,
            "confidence": self.confidence,
            "start": self.start,
            "end": self.end,
        }


@dataclass
class ModelBatchResult:
    batch_index: int
    flags: list[ModelFlag] = field(default_factory=list)
    dropped: list[DropRecord] = field(default_factory=list)
    raw_output: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "batch_index": self.batch_index,
            "accepted": [flag.as_dict() for flag in self.flags],
            "dropped": [record.as_dict() for record in self.dropped],
            "raw_chars": len(self.raw_output),
        }


def locate_quote(segment_text: str, quote: str) -> int:
    """在分段原文里逐字查找 quote；找不到返回 -1。"""
    if not quote:
        return -1
    return segment_text.find(quote)


def validate_flags(
    raw_flags: Iterable[dict[str, Any]],
    batch: Batch,
    blind: BlindMap,
    min_confidence: float,
    max_quote_chars: int = MAX_QUOTE_CHARS,
) -> ModelBatchResult:
    """把模型原始候选变成可信标记：引用不逐字存在即丢弃，置信度低于阈值即丢弃。

    判定顺序固定为：结构 -> 段号 -> 引用逐字校验 -> 置信度。
    这样「引用不在原文」永远以 quote_not_verbatim 落账，不会被置信度掩盖。
    """
    by_seq: dict[int, Segment] = {segment.seq: segment for segment in batch.window}
    core = set(batch.core_seqs)
    result = ModelBatchResult(batch_index=batch.index)

    for item in raw_flags:
        seq_raw = item.get("seq")
        quote_raw = item.get("quote")
        quote = quote_raw if isinstance(quote_raw, str) else ""
        try:
            seq = int(seq_raw)
        except (TypeError, ValueError):
            result.dropped.append(DropRecord(seq_raw, quote, "invalid_seq", "seq 不是整数"))
            continue
        if seq not in core:
            reason = "context_segment" if seq in by_seq else "unknown_seq"
            result.dropped.append(DropRecord(seq, quote, reason, "只接受本批核心段的标记"))
            continue

        segment = by_seq[seq]
        restored = blind.restore(quote)
        if not quote or len(restored) < 2:
            result.dropped.append(DropRecord(seq, quote, "quote_too_short", "引用长度不足 2 字符"))
            continue
        if len(restored) > max_quote_chars:
            result.dropped.append(
                DropRecord(seq, quote, "quote_too_long", "引用超过 %d 字符" % max_quote_chars)
            )
            continue
        position = locate_quote(segment.text, restored)
        if position < 0:
            result.dropped.append(
                DropRecord(seq, quote, "quote_not_verbatim", "引用无法在该段原文中逐字定位")
            )
            continue

        flag_type = str(item.get("flag_type") or "").strip()
        if flag_type not in FLAG_TYPES:
            result.dropped.append(DropRecord(seq, quote, "invalid_flag_type", flag_type))
            continue

        reason_text = str(item.get("reason") or "").strip()
        if len(reason_text) > MAX_REASON_CHARS:
            reason_text = reason_text[:MAX_REASON_CHARS]

        confidence = _coerce_confidence(item.get("confidence"))
        if confidence < min_confidence:
            result.dropped.append(
                DropRecord(
                    seq,
                    quote,
                    "low_confidence",
                    "confidence=%s < %s" % (round(confidence, 3), min_confidence),
                )
            )
            continue

        result.flags.append(
            ModelFlag(
                seq=seq,
                quote=restored,
                flag_type=flag_type,
                reason=reason_text,
                confidence=round(confidence, 3),
                start=position,
                end=position + len(restored),
            )
        )
    return result


# --------------------------------------------------------------------------
# 客户端
# --------------------------------------------------------------------------


@dataclass
class MockModelClient:
    """确定性假模型：从分段里挑出预置标记词，模拟一个略有余量的模型。

    - 命中 keywords 的片段作为候选输出，confidence 由命中的词决定；
    - hallucinate_rate 控制「偶尔编造一条引用不存在于原文的候选」，用于验证丢弃逻辑；
    - 纯函数，无网络、无随机种子依赖（用序号做确定性抖动）。
    """

    keywords: dict[str, str]
    model_name: str = "mock-ip-sensitive"
    default_confidence: float = 0.78
    weak_keywords: dict[str, str] = field(default_factory=dict)
    weak_confidence: float = 0.55
    hallucinate_every: int = 0
    emit_context: bool = False
    calls: int = 0

    def complete(self, prompt: str) -> str:
        self.calls += 1
        segments = _segments_from_prompt(prompt)
        flags: list[dict[str, Any]] = []
        for index, segment in enumerate(segments):
            role = segment.get("role", "core")
            if role != "core" and not self.emit_context:
                continue
            text = segment.get("text", "")
            for keyword, confidence in self._keyword_table():
                start = 0
                while True:
                    position = text.find(keyword, start)
                    if position < 0:
                        break
                    flags.append(
                        {
                            "seq": segment.get("seq"),
                            "quote": text[position : position + len(keyword)],
                            "flag_type": self.keywords.get(keyword)
                            or self.weak_keywords.get(keyword, "other"),
                            "reason": "命中关键词，需人工复核",
                            "confidence": confidence,
                        }
                    )
                    start = position + len(keyword)
            if self.hallucinate_every and index % self.hallucinate_every == 0:
                flags.append(
                    {
                        "seq": segment.get("seq"),
                        "quote": "该片段在原稿中并不存在",
                        "flag_type": "other",
                        "reason": "编造的引用",
                        "confidence": 0.9,
                    }
                )
        return json.dumps({"flags": flags}, ensure_ascii=False)

    def _keyword_table(self) -> list[tuple[str, float]]:
        """强/弱两档标记词，弱档用于模拟「宁可多标」带来的误报。"""
        table: list[tuple[str, float]] = [
            (word, self.default_confidence) for word in self.keywords
        ]
        table.extend((word, self.weak_confidence) for word in self.weak_keywords)
        table.sort(key=lambda item: len(item[0]), reverse=True)
        return table


def _segments_from_prompt(prompt: str) -> list[dict[str, Any]]:
    """从提示词的 <segments> 区块里取回分段，供 mock 客户端模拟模型。"""
    end = prompt.rfind(PAYLOAD_CLOSE)
    start = prompt.rfind(PAYLOAD_OPEN, 0, end) if end > 0 else -1
    if start < 0 or end <= start:
        return []
    block = prompt[start + len(PAYLOAD_OPEN) : end].strip()
    try:
        data = json.loads(block)
    except json.JSONDecodeError:
        return []
    return [item for item in data if isinstance(item, dict)]


@dataclass
class HttpModelClient:
    """OpenAI 兼容 Chat Completions 客户端。凭据只从 Settings（环境变量）来。"""

    base_url: str
    api_key: str
    model_name: str
    timeout_s: float = 30.0

    def complete(self, prompt: str) -> str:
        if not self.base_url:
            raise ModelError("未配置模型地址，请设置环境变量 IP_SENSITIVE_MODEL_BASE_URL")
        import httpx

        url = self.base_url.rstrip("/") + "/chat/completions"
        body = {
            "model": self.model_name,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        try:
            with httpx.Client(timeout=self.timeout_s) as client:
                response = client.post(url, json=body, headers=headers)
                response.raise_for_status()
                data = response.json()
        except Exception as exc:  # noqa: BLE001 - 统一收敛成 ModelError，不外泄地址与凭据
            raise ModelError("模型调用失败：%s" % type(exc).__name__) from None
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            raise ModelError("模型响应缺少 choices[0].message.content") from None


def build_client(settings: Settings, keywords: dict[str, str] | None = None) -> ModelClient:
    if settings.model_provider == "http":
        return HttpModelClient(
            base_url=settings.model_base_url,
            api_key=settings.model_api_key,
            model_name=settings.model_name,
            timeout_s=settings.model_timeout_s,
        )
    return MockModelClient(keywords=keywords or {}, model_name=settings.model_name)


def detect_with_model(
    segments: list[Segment],
    batches: list[Batch],
    client: ModelClient,
    blind: BlindMap,
    settings: Settings,
    template: str | None = None,
) -> tuple[list[ModelFlag], list[ModelBatchResult]]:
    """逐批调用模型并校验，返回全部可信标记与逐批明细。"""
    prompt_template = load_prompt_text() if template is None else template
    mask = lambda text: redact_with(text, blind)  # noqa: E731 - 统一脱敏入口
    accepted: list[ModelFlag] = []
    results: list[ModelBatchResult] = []
    for batch in batches:
        prompt = render_prompt(prompt_template, batch, mask=mask)
        raw = client.complete(prompt)
        parsed = parse_flags(raw)
        batch_result = validate_flags(
            parsed,
            batch=batch,
            blind=blind,
            min_confidence=settings.min_model_confidence,
        )
        batch_result.raw_output = raw
        results.append(batch_result)
        accepted.extend(batch_result.flags)
    return accepted, results
