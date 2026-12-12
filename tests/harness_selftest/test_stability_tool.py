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


def _case(name: str, outcome: str = "passed", *, kind: str = "", duration: float = 0.0) -> str:
    time_attr = f' time="{duration}"'
    if outcome == "failure":
        return f'<testcase classname="m" name="{name}"{time_attr}><failure message="x" /></testcase>'
    if outcome == "error":
        return f'<testcase classname="m" name="{name}"{time_attr}><error message="x" /></testcase>'
    if outcome == "skipped":
        return f'<testcase classname="m" name="{name}"{time_attr}><skipped type="{kind}" /></testcase>'
    return f'<testcase classname="m" name="{name}"{time_attr} />'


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


def test_parse_junit_keeps_failure_details(tmp_path: Path):
    result = _run(
        tmp_path,
        1,
        _xml(
            '<testcase classname="m" name="bad">'
            '<failure message="断言失败">Traceback line</failure>'
            "</testcase>"
        ),
    )

    assert result.cases["m::bad"] == "failed"
    assert "断言失败" in result.case_messages["m::bad"]
    assert "Traceback line" in result.case_messages["m::bad"]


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
    assert "## 失败详情" in text
    assert "## 结果不一致" in text
    assert "## 部分运行缺失" in text


def test_run_env_sets_hash_seed_and_pending_convention():
    base = {"PATH": "/bin"}
    env = check_stability._run_env(7, base)

    assert env["PYTHONHASHSEED"] == "7"
    assert env["PLATOON_PENDING"] == "xfail"
    assert base == {"PATH": "/bin"}, "不应修改调用方传入的环境"

    explicit = check_stability._run_env(8, {"PLATOON_PENDING": "no"})
    assert explicit["PLATOON_PENDING"] == "no"


def test_bad_exits_flags_nonzero_status_without_failed_cases(tmp_path: Path):
    ok = _run(tmp_path, 1, _xml(_case("ok")))
    bad_exit = _run(tmp_path, 2, _xml(_case("ok")))
    bad_exit.returncode = 1
    failed_case = _run(tmp_path, 3, _xml(_case("bad", "failure")))
    failed_case.returncode = 1

    # 有失败用例时已由 _analyse 报告，不要重复；只有“JUnit 全绿但进程非零退出”才单独标记。
    assert check_stability._bad_exits([ok, bad_exit, failed_case]) == [2]


def test_report_includes_failure_output_excerpt(tmp_path: Path):
    run = _run(tmp_path, 1, _xml(_case("bad", "failure")))
    run.returncode = 1
    run.stdout = "E   AssertionError: changed is False\nshort test summary"
    report = tmp_path / "stability.md"

    check_stability._write_report(
        report,
        runs=[run],
        failed=["m::bad"],
        inconsistent=[],
        missing=[],
        command="python -m pytest -q",
        total_duration=1.0,
    )

    text = report.read_text(encoding="utf-8")
    assert "发现需要处理的问题。" in text
    assert "## 失败运行输出（尾部）" in text
    assert "### 第 01 次（退出码 1）" in text
    assert "AssertionError: changed is False" in text


def test_report_includes_environment_and_slowest_cases(tmp_path: Path):
    run = _run(
        tmp_path,
        1,
        _xml(_case("slow", duration=2.5), _case("fast", duration=0.01)),
    )
    report = tmp_path / "stability.md"

    check_stability._write_report(
        report,
        runs=[run],
        failed=[],
        inconsistent=[],
        missing=[],
        command="python -m pytest -q",
        total_duration=3.0,
    )

    text = report.read_text(encoding="utf-8")
    assert "- 代码版本：" in text
    assert "- PLATOON_PENDING：" in text
    assert "## 最慢用例" in text
    assert "`m::slow`" in text
    assert "2.500s" in text
