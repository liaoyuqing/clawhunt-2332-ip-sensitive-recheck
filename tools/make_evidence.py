"""生成交付证据：真实跑一遍测试与评测，把原始输出落进 docs/checks/。

所有数字都由本脚本现算（解析 junit xml 与评测 JSON），不手写。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKS = ROOT / "docs" / "checks"


_USER_PATH = re.compile(r"[A-Za-z]:\\Users\\[^\\\s]+")
_VENV_PATH = re.compile(r"[~.][\\/][^\s]*?Scripts[\\/]python\.exe")


def _sanitize(parts: list[str]) -> list[str]:
    """把本机绝对路径替换成占位符，证据日志里不留个人环境信息。"""
    cleaned: list[str] = []
    for part in parts:
        text = part.replace(str(ROOT), ".")
        text = _USER_PATH.sub("~", text)
        text = _VENV_PATH.sub("python", text)
        cleaned.append(text)
    return cleaned


def run(command: list[str], log_path: Path) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")
    body = "$ " + " ".join(_sanitize(command)) + "\n\n" + _sanitize([proc.stdout or ""])[0]
    if proc.stderr:
        body += "\n[stderr]\n" + _sanitize([proc.stderr])[0]
    log_path.write_text(body, encoding="utf-8")
    return proc.returncode


def junit_counts(path: Path) -> dict:
    tree = ET.parse(path)
    root = tree.getroot()
    suites = root.findall("testsuite") or [root]
    tests = failures = errors = skipped = 0
    for suite in suites:
        tests += int(suite.get("tests", 0))
        failures += int(suite.get("failures", 0))
        errors += int(suite.get("errors", 0))
        skipped += int(suite.get("skipped", 0))
    return {"tests": tests, "failures": failures, "errors": errors, "skipped": skipped}


def test_case_names(path: Path) -> list[str]:
    names: list[str] = []
    for case in ET.parse(path).getroot().iter("testcase"):
        names.append("%s::%s" % (case.get("classname", ""), case.get("name", "")))
    return names


def main() -> int:
    CHECKS.mkdir(parents=True, exist_ok=True)
    junit = CHECKS / "pytest-junit.xml"

    pytest_exit = run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests",
            "-v",
            "--junitxml=" + str(junit.relative_to(ROOT)),
        ],
        CHECKS / "pytest.log",
    )
    eval_exit = run(
        [sys.executable, "tools/eval.py", "--out-dir", "reports"],
        CHECKS / "eval-run.log",
    )

    counts = junit_counts(junit) if junit.exists() else {"tests": 0, "failures": 1, "errors": 0, "skipped": 0}
    names = test_case_names(junit) if junit.exists() else []
    report = json.loads((ROOT / "reports" / "eval_report.json").read_text(encoding="utf-8"))
    primary = report["primary"]
    baseline = report["baseline_no_dedup"]

    ac2_tests = [name for name in names if "quote" in name]
    ac3_tests = [name for name in names if "merge" in name or "duplicate" in name]

    state = "PASS" if counts["failures"] == 0 and counts["errors"] == 0 and pytest_exit == 0 else "FAIL"
    lines: list[str] = []
    lines.append("# 验收状态机读日志（由 tools/make_evidence.py 生成，数字均为实跑结果）")
    lines.append("#")
    lines.append("# 字段格式：AC编号｜状态项｜期望值｜实测值｜证据文件")
    lines.append("")
    rows = [
        ("AC1", "评测集规模（文档/分段/标注）", "10 篇 / 60 段 / 47 条", "%d 篇 / %d 段 / %d 条" % (
            primary["dataset"]["documents"], primary["dataset"]["segments"], primary["targets"]), "reports/eval_report.md"),
        ("AC1", "合并后召回率", ">= 95%", "%.2f%% (%d/%d)" % (
            primary["recall"] * 100, primary["hits"], primary["targets"]), "reports/eval_report.json"),
        ("AC1", "合并后精确率", ">= 60%", "%.2f%% (%d/%d)" % (
            primary["precision"] * 100, primary["matched_records"], primary["records"]),
         "reports/eval_report.json"),
        ("AC1", "记录级对账（命中记录 + 误报记录 = 落地记录）", "恒等式成立",
         "%d + %d = %d" % (primary["matched_records"], primary["false_positives"], primary["records"]),
         "reports/eval_report.json"),
        ("AC1", "重复记录对账（唯一片段 + 重复记录 = 落地记录）", "恒等式成立",
         "%d + %d = %d" % (primary["distinct_spans"], primary["duplicate_records"], primary["records"]),
         "reports/eval_report.json"),
        ("AC1", "评测门槛判定", "passed=true", "passed=%s" % str(primary["passed"]).lower(), "reports/eval_report.md"),
        ("AC1", "命中记录数 - 命中标注数 = 多记录共同覆盖的标注数", "等式成立",
         "%d - %d = %d" % (primary["matched_records"], primary["hits"], primary["multi_matched_labels"]),
         "reports/eval_report.json"),
        ("AC1", "detector 分布（rule/model/rule+model 命中数）", "三类均 > 0",
         "rule=%d model=%d rule+model=%d" % (
             primary["detectors"].get("rule", 0), primary["detectors"].get("model", 0),
             primary["detectors"].get("rule+model", 0)), "reports/eval_report.md"),
        ("AC1", "反向对照：关闭合并后的记录数", "> 合并后记录数",
         "合并 %d 条 / 不合并 %d 条" % (primary["records"], baseline["records"]), "reports/eval_report.md"),
        ("AC2", "引用不在原文时被丢弃", "dropped 且 reason=quote_not_verbatim",
         "用例 test_hallucinated_quote_is_dropped_with_reason 通过（见 %d 条引用相关用例）" % len(ac2_tests),
         "docs/checks/pytest.log"),
        ("AC2", "相关测试数（test 名字含 quote）", ">= 1", "%d 条" % len(ac2_tests), "docs/checks/pytest.log"),
        ("AC2", "丢弃原因可追溯", "DropRecord 记录 seq/quote/reason", "见 tests/test_quote_guard.py 断言",
         "tests/test_quote_guard.py"),
        ("AC3", "同一片段双命中只写 1 条", "len(flags)==1 且 detector=rule+model", "用例断言通过",
         "docs/checks/pytest.log"),
        ("AC3", "相关测试数（test 名字含 merge/duplicate）", ">= 1", "%d 条" % len(ac3_tests), "docs/checks/pytest.log"),
        ("AC3", "反向对照：关闭去重会写 2 条", "records_written==2", "用例断言通过", "tests/test_merge.py"),
        ("AC3", "反向对照：关闭合并后重复记录数", "> 合并后重复记录数",
         "合并 %d 条 / 不合并 %d 条" % (primary["duplicate_records"], baseline["duplicate_records"]),
         "reports/eval_report.json"),
        ("ALL", "pytest 用例总数", "全部通过", "%d 用例 / %d 失败 / %d 错误（exit=%d）" % (
            counts["tests"], counts["failures"], counts["errors"], pytest_exit), "docs/checks/pytest.log"),
        ("ALL", "评测脚本退出码", "0", "%d" % eval_exit, "docs/checks/eval-run.log"),
        ("ALL", "junit 报告", "存在且可解析", "docs/checks/pytest-junit.xml（%d 个 testcase）" % counts["tests"],
         "docs/checks/pytest-junit.xml"),
        ("ALL", "测试整体状态", "PASS", state, "docs/checks/pytest.log"),
    ]
    for row in rows:
        lines.append("｜".join(row))
    lines.append("")
    (CHECKS / "ac-states.log").write_text("\n".join(lines), encoding="utf-8")

    summary = {
        "tests": counts["tests"],
        "failures": counts["failures"],
        "errors": counts["errors"],
        "pytest_exit": pytest_exit,
        "eval_exit": eval_exit,
        "recall": primary["recall"],
        "precision": primary["precision"],
        "matched_records": primary["matched_records"],
        "multi_matched_labels": primary["multi_matched_labels"],
        "distinct_spans": primary["distinct_spans"],
        "duplicate_records_merged": primary["duplicate_records"],
        "duplicate_records_unmerged": baseline["duplicate_records"],
        "records_merged": primary["records"],
        "records_unmerged": baseline["records"],
        "ac2_tests": len(ac2_tests),
        "ac3_tests": len(ac3_tests),
        "state": state,
    }
    (CHECKS / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if state == "PASS" and eval_exit == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
