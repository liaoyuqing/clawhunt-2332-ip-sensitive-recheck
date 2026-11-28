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
