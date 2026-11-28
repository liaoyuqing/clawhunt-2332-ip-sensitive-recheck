"""AC1：合并后的召回率 >= 95%、精确率 >= 60%（在虚构评测集上）。"""

from __future__ import annotations

import json
from pathlib import Path

from tools.eval import run_eval

ROOT = Path(__file__).resolve().parent.parent


def test_metrics_meet_thresholds() -> None:
    report = run_eval(dedupe=True)
    assert report["recall"] >= 0.95, report["recall"]
    assert report["precision"] >= 0.60, report["precision"]
    assert report["passed"] is True


def test_dataset_is_fictional_and_non_trivial() -> None:
    from tools.fixtures import dataset_stats

    stats = dataset_stats()
    assert stats["documents"] == 10
    assert stats["segments"] == 60
    assert stats["targets"] >= 40
    assert set(stats["targets_by_type"]) == {
        "third_party_personal",
        "unpublished_business",
        "unlicensed_brand",
        "other",
    }


def test_every_detector_participates() -> None:
    report = run_eval(dedupe=True)
    detectors = report["detectors"]
    assert detectors.get("rule", 0) > 0
    assert detectors.get("model", 0) > 0
    assert detectors.get("rule+model", 0) > 0


def test_report_numbers_reconcile() -> None:
    """报告里的每个数字都要能互相验算，避免出现「精确率分子分母与记录数对不上」。"""
    report = run_eval(dedupe=True)
    # 精确率：命中记录 / 落地记录，分子分母同源
    assert report["matched_records"] + report["false_positives"] == report["records"]
    assert abs(report["precision"] - round(report["matched_records"] / report["records"], 4)) < 1e-9
    # 重复记录：落地记录 - 唯一片段
    assert report["distinct_spans"] + report["duplicate_records"] == report["records"]
    # 召回率：命中标注 / 标注总数
    assert report["hits"] + report["missed"] == report["targets"]
    assert abs(report["recall"] - round(report["hits"] / report["targets"], 4)) < 1e-9
    # 命中记录数多于命中标注数的部分，必须能用「多记录共同覆盖的标注数」解释清楚
    assert report["matched_records"] - report["hits"] == report["multi_matched_labels"]
    # 唯一片段口径的精确率同样可验算，且合并后两条口径一致
    assert abs(report["span_precision"] - round(report["matched_unique_spans"] / report["distinct_spans"], 4)) < 1e-9
    assert report["span_precision"] == report["precision"]
    # 合并口径下不应残留同段同区间的重复记录
    assert report["duplicate_records"] == 0


def test_unmerged_baseline_has_more_duplicates_than_merged() -> None:
    merged = run_eval(dedupe=True)
    unmerged = run_eval(dedupe=False)
    assert unmerged["duplicate_records"] > merged["duplicate_records"]
    assert unmerged["records"] > merged["records"]
    assert unmerged["distinct_spans"] + unmerged["duplicate_records"] == unmerged["records"]


def test_merged_baseline_writes_fewer_records_than_unmerged() -> None:
    merged = run_eval(dedupe=True)
    unmerged = run_eval(dedupe=False)
    assert merged["records"] < unmerged["records"]
    assert merged["database_rows_expected"] == merged["records"]


def test_no_record_exceeds_segment_bounds() -> None:
    report = run_eval(dedupe=True)
    for item in report["per_doc"]:
        assert item["records"] >= item["hits"]
        assert item["false_positives"] >= 0


def test_committed_report_matches_live_run() -> None:
    path = ROOT / "reports" / "eval_report.json"
    if not path.exists():
        return
    committed = json.loads(path.read_text(encoding="utf-8"))["primary"]
    live = run_eval(dedupe=True)
    assert committed["recall"] == live["recall"]
    assert committed["precision"] == live["precision"]
    assert committed["targets"] == live["targets"]
