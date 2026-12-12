"""稳定性检查工具自身的检查（不启动 pytest 子进程）。"""

from __future__ import annotations

from pathlib import Path

from tools import check_stability


def _run(tmp_path: Path, index: int, xml: str) -> check_stability.RunResult:
    path = tmp_path / f"run-{index}.xml"
    path.write_text(xml, encoding="utf-8")
    return check_stability._parse_junit(path, index, str(index), 0)


def _xml(*cases: str, duration: float = 1.25) -> str:
    return (
        f'<testsuites><testsuite name="pytest" time="{duration}">'
        + "".join(cases)
        + "</testsuite></testsuites>"
    )


def _case(name: str, outcome: str = "passed", *, kind: str = "") -> str:
    if outcome == "failure":
        return f'<testcase classname="m" name="{name}"><failure message="x" /></testcase>'
    if outcome == "error":
        return f'<testcase classname="m" name="{name}"><error message="x" /></testcase>'
    if outcome == "skipped":
        return f'<testcase classname="m" name="{name}"><skipped type="{kind}" /></testcase>'
    return f'<testcase classname="m" name="{name}" />'


def test_parse_junit_classifies_outcomes(tmp_path: Path):
    result = _run(
        tmp_path,
        1,
        _xml(
            _case("passed"),
            _case("failed", "failure"),
            _case("error", "error"),
            _case("xfailed", "skipped", kind="pytest.xfail"),
            _case("skipped", "skipped"),
        ),
    )

    assert result.duration_s == 1.25
    assert result.cases["m::passed"] == "passed"
    assert result.cases["m::failed"] == "failed"
    assert result.cases["m::error"] == "error"
    assert result.cases["m::xfailed"] == "xfailed"
    assert result.cases["m::skipped"] == "skipped"
    assert check_stability._format_counts(result.counts) == (
        "passed 1, xfailed 1, skipped 1, failed 1, error 1"
    )


def test_analyse_reports_failures_inconsistencies_and_missing_cases(tmp_path: Path):
    first = _run(tmp_path, 1, _xml(_case("stable"), _case("flaky"), _case("gone")))
    second = _run(
        tmp_path,
        2,
        _xml(_case("stable"), _case("flaky", "failure"), _case("extra")),
    )

    failed, inconsistent, missing = check_stability._analyse([first, second])

    assert failed == ["m::flaky"]
    assert inconsistent == ["m::flaky"]
    assert missing == ["m::extra", "m::gone"]


def test_report_lists_each_run_and_problem(tmp_path: Path):
    runs = [
        _run(tmp_path, 1, _xml(_case("ok"), _case("bad"))),
        _run(tmp_path, 2, _xml(_case("ok"), _case("bad", "failure"))),
    ]
    failed, inconsistent, missing = check_stability._analyse(runs)
    report = tmp_path / "reports" / "stability.md"

    check_stability._write_report(
        report,
        runs=runs,
        failed=failed,
        inconsistent=inconsistent,
        missing=missing,
        command="python -m pytest -q",
        total_duration=2.5,
    )

    text = report.read_text(encoding="utf-8")
    assert "# 测试稳定性报告" in text
    assert "| 01 | 1 | 通过 |" in text
    assert "`m::bad`" in text
    assert "## 结果不一致" in text
    assert "## 部分运行缺失" in text
