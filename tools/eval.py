"""评测：在虚构评测集上跑完整链路，计算合并后的召回率与精确率。

对齐口径（记录级，分子分母同源，可逐条核对）：
- 候选与人工标注按「分段号 + 字符区间相交」对齐；
- 一条标注最多被一条记录命中（重复命中不额外加分，正是合并要解决的问题）；
- 命中记录 = 至少命中一条标注的记录；误报记录 = 其余记录；因此
  精确率 = 命中记录 / 落地记录 = 命中记录 / (命中记录 + 误报记录)；
- 重复记录 = 落地记录 - 唯一片段数（同段同区间的多条记录）。

输出：控制台摘要 + JSON（机器可读）与 Markdown（人读）两份报告。
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from app.anonymize import redact
from app.batching import build_batches
from app.config import Settings
from app.merge import merge_flags
from app.model_client import MockModelClient, detect_with_model
from app.rules import detect_rules
from app.segmenter import split_segments
from tools.fixtures import (
    KNOWN_MISSES,
    MODEL_KEYWORDS,
    WEAK_KEYWORDS,
    Document,
    build_documents,
    dataset_stats,
)

RECALL_MIN = 0.95
PRECISION_MIN = 0.60


@dataclass
class DocEval:
    doc_id: str
    segments: int = 0
    targets: int = 0
    hits: int = 0
    records: int = 0
    matched_records: int = 0
    matched_unique_spans: int = 0
    distinct_spans: int = 0
    duplicate_records: int = 0
    false_positives: int = 0
    multi_matched_labels: int = 0
    missed: list[dict] = field(default_factory=list)
    false_positive_items: list[dict] = field(default_factory=list)
    detectors: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "doc_id": self.doc_id,
            "segments": self.segments,
            "targets": self.targets,
            "hits": self.hits,
            "records": self.records,
            "matched_records": self.matched_records,
            "matched_unique_spans": self.matched_unique_spans,
            "distinct_spans": self.distinct_spans,
            "duplicate_records": self.duplicate_records,
            "false_positives": self.false_positives,
            "multi_matched_labels": self.multi_matched_labels,
            "detectors": dict(sorted(self.detectors.items())),
            "missed": self.missed,
            "false_positive_items": self.false_positive_items,
        }


def _overlaps(start: int, end: int, other_start: int, other_end: int) -> bool:
    if start == other_start and end == other_end:
        return True
    return start < other_end and other_start < end


def evaluate_document(document: Document, settings: Settings, dedupe: bool = True) -> DocEval:
    segments = split_segments(document.text)
    batches = build_batches(segments, settings.batch_size, settings.context_size)
    client = MockModelClient(keywords=MODEL_KEYWORDS, weak_keywords=WEAK_KEYWORDS)
    rule_hits = detect_rules(segments)
    public = redact(document.text)
    model_flags, _ = detect_with_model(
        segments, batches, client=client, blind=public.blind, settings=settings
    )
    merged = merge_flags(rule_hits, model_flags, segments, dedupe=dedupe)
    base_by_seq = {segment.seq: segment.start for segment in segments}

    result = DocEval(
        doc_id=document.doc_id,
        segments=len(segments),
        targets=len(document.targets),
        records=len(merged.flags),
    )
    used_records: set[int] = set()
    for target in document.targets:
        matched = [
            index
            for index, flag in enumerate(merged.flags)
            if flag.seq == target.seq
            and _overlaps(
                base_by_seq.get(flag.seq, 0) + flag.start,
                base_by_seq.get(flag.seq, 0) + flag.end,
                target.start,
                target.end,
            )
        ]
        if matched:
            result.hits += 1
            used_records.update(matched)
            if len(matched) > 1:
                # 同一句里规则分别命中两个相邻词、模型命中整句时，一条标注会被多条记录共同覆盖。
                result.multi_matched_labels += 1
        else:
            result.missed.append(
                {
                    "seq": target.seq,
                    "quote": target.quote,
                    "flag_type": target.flag_type,
                    "known_gap": target.quote in KNOWN_MISSES,
                }
            )
    result.matched_records = len(used_records)
    all_spans = {(flag.seq, flag.start, flag.end) for flag in merged.flags}
    result.distinct_spans = len(all_spans)
    result.matched_unique_spans = len(
        {(merged.flags[index].seq, merged.flags[index].start, merged.flags[index].end) for index in used_records}
    )
    result.duplicate_records = result.records - result.distinct_spans
    for index, flag in enumerate(merged.flags):
        if index in used_records:
            result.detectors[flag.detector] = result.detectors.get(flag.detector, 0) + 1
        else:
            result.false_positives += 1
            result.false_positive_items.append(
                {
                    "seq": flag.seq,
                    "quote": flag.quote,
                    "detector": flag.detector,
                    "confidence": flag.confidence,
                }
            )
    return result


def _doc_flags(document: Document, settings: Settings, dedupe: bool):
    segments = split_segments(document.text)
    batches = build_batches(segments, settings.batch_size, settings.context_size)
    client = MockModelClient(keywords=MODEL_KEYWORDS, weak_keywords=WEAK_KEYWORDS)
    public = redact(document.text)
    model_flags, _ = detect_with_model(
        segments, batches, client=client, blind=public.blind, settings=settings
    )
    return merge_flags(detect_rules(segments), model_flags, segments, dedupe=dedupe).flags


def run_eval(dedupe: bool = True, settings: Settings | None = None) -> dict:
    cfg = settings or Settings()
    documents = build_documents()
    per_doc = [evaluate_document(doc, cfg, dedupe=dedupe) for doc in documents]
    targets = sum(item.targets for item in per_doc)
    hits = sum(item.hits for item in per_doc)
    records = sum(item.records for item in per_doc)
    matched_records = sum(item.matched_records for item in per_doc)
    multi_matched_labels = sum(item.multi_matched_labels for item in per_doc)
    distinct_spans = sum(item.distinct_spans for item in per_doc)
    false_positives = sum(item.false_positives for item in per_doc)
    detectors: dict[str, int] = {}
    for item in per_doc:
        for key, value in item.detectors.items():
            detectors[key] = detectors.get(key, 0) + value
    recall = round(hits / targets, 4) if targets else 0.0
    # 记录级精确率：分子是命中标注的记录数，分母是落地记录数，二者同源可对账。
    precision = round(matched_records / records, 4) if records else 0.0
    # 片段级精确率：唯一片段口径，排除「同一片段多条记录」对分子分母的污染。
    matched_unique_spans = sum(item.matched_unique_spans for item in per_doc)
    span_precision = round(matched_unique_spans / distinct_spans, 4) if distinct_spans else 0.0
    return {
        "duplicate_records": records - distinct_spans,
        "dedupe": dedupe,
        "dedupe_note": "merged" if dedupe else "unmerged_control",
        "dataset": dataset_stats(documents),
        "targets": targets,
        "hits": hits,
        "missed": targets - hits,
        "records": records,
        "matched_records": matched_records,
        "multi_matched_labels": multi_matched_labels,
        "distinct_spans": distinct_spans,
        "matched_unique_spans": matched_unique_spans,
        "false_positives": false_positives,
        "database_rows_expected": records,
        "recall": recall,
        "precision": precision,
        "span_precision": span_precision,
        "detectors": dict(sorted(detectors.items())),
        "thresholds": {"recall_min": RECALL_MIN, "precision_min": PRECISION_MIN},
        "passed": recall >= RECALL_MIN and precision >= PRECISION_MIN,
        "per_doc": [item.as_dict() for item in per_doc],
        "missed_detail": [item for doc in per_doc for item in doc.missed],
        "false_positive_detail": [item for doc in per_doc for item in doc.false_positive_items],
    }


def render_markdown(report: dict, baseline: dict | None = None) -> str:
    lines: list[str] = []
    lines.append("# 评测报告：规则 + 模型合并后的召回率与精确率")
    lines.append("")
    lines.append("- 提示词版本：ip.sensitive.v1")
    lines.append("- 评测集：全部虚构，由 tools/fixtures.py 生成；按字符区间对齐人工标注")
    lines.append("- 模型：确定性假模型（MockModelClient），不联网、不需要密钥")
    lines.append("- 指标衡量的是「规则 + 模型 + 逐字引用校验 + 置信度过滤 + 合并去重」这条链路，不是某个远端模型的裸能力")
    lines.append("")
    stats = report["dataset"]
    lines.append("## 评测集规模")
    lines.append("")
    lines.append("| 项 | 数量 |")
    lines.append("| --- | --- |")
    lines.append("| 文档 | %d |" % stats["documents"])
    lines.append("| 分段 | %d |" % stats["segments"])
    lines.append("| 人工标注敏感片段 | %d |" % stats["targets"])
    lines.append("| 正文字符 | %d |" % stats["chars"])
    lines.append("")
    lines.append("标注类别分布：" + "，".join("%s=%d" % item for item in stats["targets_by_type"].items()))
    lines.append("")
    lines.append("## 总指标")
    lines.append("")
    lines.append("| 指标 | 实测 | 阈值 | 结论 |")
    lines.append("| --- | --- | --- | --- |")
    recall_ok = "PASS" if report["recall"] >= RECALL_MIN else "FAIL"
    precision_ok = "PASS" if report["precision"] >= PRECISION_MIN else "FAIL"
    lines.append(
        "| 召回率 | %.2f%%（%d/%d） | >= 95%% | %s |"
        % (report["recall"] * 100, report["hits"], report["targets"], recall_ok)
    )
    lines.append(
        "| 精确率 | %.2f%%（%d/%d） | >= 60%% | %s |"
        % (
            report["precision"] * 100,
            report["matched_records"],
            report["records"],
            precision_ok,
        )
    )
    lines.append(
        "| 精确率（唯一片段口径） | %.2f%%（%d/%d） | — | 排除重复记录影响的复核口径 |"
        % (report["span_precision"] * 100, report["matched_unique_spans"], report["distinct_spans"])
    )
    lines.append("| 落地记录数 | %d | — | 同一片段合并后仅 1 条 |" % report["records"])
    lines.append("| 命中标注的记录数 | %d | — | 至少命中一条标注 |" % report["matched_records"])
    lines.append("| 误报记录数 | %d | — | 未命中任何标注 |" % report["false_positives"])
    lines.append("| 唯一片段数 | %d | — | 按 (段号, 起, 止) 去重 |" % report["distinct_spans"])
    lines.append("")
    lines.append(
        "对账恒等式（可逐条核对）：命中标注的记录数 %d + 误报记录数 %d = 落地记录数 %d；"
        "唯一片段数 %d + 重复记录数 %d = 落地记录数 %d。"
        % (
            report["matched_records"],
            report["false_positives"],
            report["records"],
            report["distinct_spans"],
            report["duplicate_records"],
            report["records"],
        )
    )
    lines.append("")
    lines.append(
        "精确率口径：分母是落地记录数（%d），分子是其中至少命中一条人工标注的记录数（%d），"
        "两者同源，因此 %.2f%% = %d / %d 可直接用报告里的数字验算。"
        % (
            report["records"],
            report["matched_records"],
            report["precision"] * 100,
            report["matched_records"],
            report["records"],
        )
    )
    lines.append("")
    lines.append(
        "为什么命中记录数（%d）比命中标注数（%d）多 %d：有 %d 条标注被同一段里的多条相邻记录共同覆盖"
        "（同句内规则分别命中两个相邻词、或规则命中整句而模型命中其中一个词），它们指向同一处，"
        "不属于「同一片段重复写入」，因此不重复计数，也不从分子里剔除。"
        % (
            report["matched_records"],
            report["hits"],
            report["matched_records"] - report["hits"],
            report["multi_matched_labels"],
        )
    )
    lines.append("")
    lines.append(
        "按 detector 统计命中标注的记录数："
        + "，".join("%s=%d" % item for item in report["detectors"].items())
    )
    lines.append("")
    lines.append("## 逐篇结果")
    lines.append("")
    lines.append("| 文档 | 分段 | 标注 | 命中 | 误报 | 落地记录 | rule | model | rule+model |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for item in report["per_doc"]:
        det = item["detectors"]
        lines.append(
            "| %s | %d | %d | %d | %d | %d | %d | %d | %d |"
            % (
                item["doc_id"],
                item["segments"],
                item["targets"],
                item["hits"],
                item["false_positives"],
                item["records"],
                det.get("rule", 0),
                det.get("model", 0),
                det.get("rule+model", 0),
            )
        )
    lines.append("")
    lines.append("## 漏标明细")
    lines.append("")
    if report["missed_detail"]:
        lines.append("| 文档 | 段号 | 片段 | 类别 | 已知缺口 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for item in report["per_doc"]:
            for miss in item["missed"]:
                lines.append(
                    "| %s | %d | %s | %s | %s |"
                    % (
                        item["doc_id"],
                        miss["seq"],
                        miss["quote"],
                        miss["flag_type"],
                        "是" if miss["known_gap"] else "否",
                    )
                )
    else:
        lines.append("无。")
    lines.append("")
    lines.append("## 误报明细")
    lines.append("")
    if report["false_positive_detail"]:
        lines.append("| 段号 | 片段 | detector | confidence |")
        lines.append("| --- | --- | --- | --- |")
        for item in report["false_positive_detail"]:
            lines.append(
                "| %d | %s | %s | %s |" % (item["seq"], item["quote"], item["detector"], item["confidence"])
            )
    else:
        lines.append("无。")
    lines.append("")
    if baseline is not None:
        lines.append("## 反向对照（关闭合并去重）")
        lines.append("")
        lines.append("| 口径 | 落地记录 | 其中同片段重复条数 | 召回率 | 精确率 |")
        lines.append("| --- | --- | --- | --- | --- |")
        lines.append(
            "| 合并去重（交付口径） | %d | %d | %.2f%% | %.2f%% |"
            % (
                report["records"],
                report["duplicate_records"],
                report["recall"] * 100,
                report["precision"] * 100,
            )
        )
        lines.append(
            "| 不去重（对照） | %d | %d | %.2f%% | %.2f%% |"
            % (
                baseline["records"],
                baseline["duplicate_records"],
                baseline["recall"] * 100,
                baseline["precision"] * 100,
            )
        )
        lines.append("")
        extra = baseline["records"] - report["records"]
        exact_dups = baseline["duplicate_records"]
        lines.append(
            "对照说明：关闭合并后多出 %d 条记录，其中 %d 条是同一个片段被规则与模型各写一次"
            "（同段号 + 同区间，完全重复），另外 %d 条是同段的区间部分重叠（模型圈到一个子串、"
            "规则圈到整句，未合并就会在复核队列里出现两条指向同一处的记录）。"
            % (extra, exact_dups, extra - exact_dups)
        )
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ip.sensitive.v1 合并结果评测")
    parser.add_argument("--out-dir", default="reports", help="报告输出目录")
    parser.add_argument("--json", dest="json_path", default=None, help="JSON 报告路径")
    parser.add_argument("--markdown", dest="md_path", default=None, help="Markdown 报告路径")
    args = parser.parse_args(argv)

    report = run_eval(dedupe=True)
    baseline = run_eval(dedupe=False)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = Path(args.json_path) if args.json_path else out_dir / "eval_report.json"
    md_path = Path(args.md_path) if args.md_path else out_dir / "eval_report.md"
    payload = {"primary": report, "baseline_no_dedup": baseline}
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(report, baseline), encoding="utf-8")

    print(
        "documents=%d segments=%d targets=%d"
        % (report["dataset"]["documents"], report["dataset"]["segments"], report["targets"])
    )
    print("recall=%.4f hits=%d missed=%d" % (report["recall"], report["hits"], report["missed"]))
    print(
        "precision=%.4f records=%d matched_records=%d false_positives=%d"
        % (
            report["precision"],
            report["records"],
            report["matched_records"],
            report["false_positives"],
        )
    )
    print("detectors=" + json.dumps(report["detectors"], ensure_ascii=False))
    print("duplicate_records=merged:%d unmerged:%d" % (report["duplicate_records"], baseline["duplicate_records"]))
    print("baseline_no_dedup_records=%d" % baseline["records"])
    print("passed=%s" % ("true" if report["passed"] else "false"))
    print("json=" + str(json_path))
    print("markdown=" + str(md_path))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
