"""W-80 发布演练脚本守护：计划、筛选、执行、超时、失败与报告。"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "rehearse_release.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("rehearse_release", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


rehearse = _load()


def test_full_plan_follows_the_release_checklist_order() -> None:
    plan = rehearse.build_plan(profile="full", only=(), skip=())

    assert [step.id for step in plan] == list(rehearse.FULL_STEPS)
    assert rehearse.FULL_STEPS[:6] == rehearse.QUICK_STEPS
    assert rehearse.FULL_STEPS[:9] == rehearse.STANDARD_STEPS
    for step in plan:
        assert step.title
        assert step.description
        assert step.timeout > 0


def test_profiles_are_prefixes_and_only_overrides_profile_order() -> None:
    quick = rehearse.build_plan(profile="quick", only=(), skip=())
    standard = rehearse.build_plan(profile="standard", only=(), skip=())
    full = rehearse.build_plan(profile="full", only=(), skip=())

    assert [step.id for step in quick] == list(rehearse.QUICK_STEPS)
    assert [step.id for step in standard] == list(rehearse.STANDARD_STEPS)
    assert [step.id for step in full] == list(rehearse.FULL_STEPS)

    selected = rehearse.build_plan(profile="quick", only=("tests", "version"), skip=())
    assert [step.id for step in selected] == ["version", "tests"]


def test_skip_and_unknown_ids_are_explicit() -> None:
    plan = rehearse.build_plan(profile="full", only=(), skip=("tests", "e2e"))
    assert "tests" not in {step.id for step in plan}
    assert "e2e" not in {step.id for step in plan}

    with pytest.raises(ValueError, match="未知步骤"):
        rehearse.build_plan(profile="full", only=("versions",), skip=())
    with pytest.raises(ValueError, match="未知步骤"):
        rehearse.build_plan(profile="full", only=(), skip=("e2e2",))
    with pytest.raises(ValueError, match="没有可执行"):
        rehearse.build_plan(profile="quick", only=(), skip=rehearse.QUICK_STEPS)


def test_run_step_captures_success_failure_and_output_tail(tmp_path: Path) -> None:
    ctx = rehearse.Context(python=sys.executable, workdir=tmp_path)
    ok = rehearse.Step(
        id="ok",
        title="ok",
        description="ok",
        command=lambda context: [context.python, "-c", "print('hello')"],
    )
    failed = rehearse.Step(
        id="failed",
        title="failed",
        description="failed",
        command=lambda context: [
            context.python,
            "-c",
            "print('boom'); raise SystemExit(3)",
        ],
    )

    ok_result = rehearse._run_step(ok, ctx)
    failed_result = rehearse._run_step(failed, ctx)

    assert ok_result.status == "passed"
    assert ok_result.exit_code == 0
    assert "hello" in ok_result.output_tail
    assert failed_result.status == "failed"
    assert failed_result.exit_code == 3
    assert "boom" in failed_result.output_tail


def test_run_step_reports_timeout_without_raising(tmp_path: Path) -> None:
    ctx = rehearse.Context(python=sys.executable, workdir=tmp_path)
    slow = rehearse.Step(
        id="slow",
        title="slow",
        description="slow",
        command=lambda context: [context.python, "-c", "import time; time.sleep(5)"],
        timeout=1,
    )

    result = rehearse._run_step(slow, ctx, timeout=0.2)

    assert result.status == "timeout"
    assert result.exit_code is None
    assert result.duration_s < 4


@pytest.mark.skipif(os.name == "nt", reason="POSIX 进程组语义")
def test_timeout_kills_the_whole_process_group(tmp_path: Path) -> None:
    late = tmp_path / "late.txt"
    child = (
        "import pathlib, time; "
        f"time.sleep(0.4); pathlib.Path({str(late)!r}).write_text('late', encoding='utf-8')"
    )
    parent = (
        f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(5)"
    )
    ctx = rehearse.Context(python=sys.executable, workdir=tmp_path)
    step = rehearse.Step(
        id="timeout-tree",
        title="timeout-tree",
        description="timeout-tree",
        command=lambda context: [context.python, "-c", parent],
        timeout=0.2,
    )

    result = rehearse._run_step(step, ctx)

    assert result.status == "timeout"
    time.sleep(0.6)
    assert not late.exists(), "超时后孙进程仍在运行并写入了文件"


def test_run_step_reports_startup_error_for_missing_interpreter(tmp_path: Path) -> None:
    ctx = rehearse.Context(python=sys.executable, workdir=tmp_path)
    missing = tmp_path / "missing-python"
    step = rehearse.Step(
        id="missing-interpreter",
        title="missing-interpreter",
        description="missing-interpreter",
        command=lambda context: [str(missing), "-c", "print('never')"],
    )

    result = rehearse._run_step(step, ctx)

    assert result.status == "error"
    assert result.exit_code is None
    assert result.output_tail


def test_missing_required_executable_is_a_startup_error(tmp_path: Path) -> None:
    ctx = rehearse.Context(python=sys.executable, workdir=tmp_path)
    step = rehearse.Step(
        id="missing-requirement",
        title="missing-requirement",
        description="missing-requirement",
        command=lambda context: [context.python, "-c", "print('never')"],
        requires=("platoon-requirement-that-does-not-exist",),
    )

    result = rehearse._run_step(step, ctx)

    assert result.status == "error"
    assert "platoon-requirement-that-does-not-exist" in result.output_tail


def test_command_builder_failure_is_reported_as_startup_error(tmp_path: Path) -> None:
    ctx = rehearse.Context(python=sys.executable, workdir=tmp_path)

    def broken(context: rehearse.Context) -> list[str]:
        raise RuntimeError("plan exploded")

    step = rehearse.Step(
        id="broken-command",
        title="broken-command",
        description="broken-command",
        command=broken,
    )

    result = rehearse._run_step(step, ctx)

    assert result.status == "error"
    assert "plan exploded" in result.output_tail
    assert "RuntimeError" in result.output_tail


def test_run_step_replaces_invalid_utf8_instead_of_crashing(tmp_path: Path) -> None:
    ctx = rehearse.Context(python=sys.executable, workdir=tmp_path)
    step = rehearse.Step(
        id="invalid-utf8",
        title="invalid-utf8",
        description="invalid-utf8",
        command=lambda context: [
            context.python,
            "-c",
            "import sys; sys.stdout.buffer.write(b'ok\\xff\\n')",
        ],
    )

    result = rehearse._run_step(step, ctx)

    assert result.status == "passed"
    assert "ok" in result.output_tail
    assert "\ufffd" in result.output_tail


def test_execute_marks_remaining_steps_skipped_with_fail_fast(tmp_path: Path) -> None:
    ctx = rehearse.Context(python=sys.executable, workdir=tmp_path)
    fail = rehearse.Step(
        id="fail",
        title="fail",
        description="fail",
        command=lambda context: [context.python, "-c", "raise SystemExit(7)"],
    )
    later = rehearse.Step(
        id="later",
        title="later",
        description="later",
        command=lambda context: [context.python, "-c", "print('later')"],
    )

    results = rehearse.execute([fail, later], ctx, fail_fast=True)

    assert [result.status for result in results] == ["failed", "skipped"]
    assert results[1].output_tail == "前一步失败，--fail-fast 停止后续步骤"


def test_dry_run_plans_every_command_without_executing(tmp_path: Path) -> None:
    marker = tmp_path / "executed"
    fake_python = tmp_path / "fake-python"
    fake_python.write_text(f"#!/bin/sh\ntouch {marker}\nexit 0\n", encoding="utf-8")
    fake_python.chmod(0o755)
    plan = rehearse.build_plan(profile="quick", only=(), skip=())
    ctx = rehearse.Context(python=str(fake_python), workdir=tmp_path)

    results = rehearse.execute(plan, ctx, dry_run=True)

    assert [result.status for result in results] == ["planned"] * len(plan)
    assert all(result.command[0] == str(fake_python) for result in results)
    assert not marker.exists()


def test_cli_lists_the_plan_as_json_without_running(capsys: pytest.CaptureFixture[str]) -> None:
    assert rehearse.main(["--list", "--json", "--profile", "quick"]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["dry_run"] is True
    assert [step["id"] for step in payload["steps"]] == list(rehearse.QUICK_STEPS)
    assert all(step["status"] == "planned" for step in payload["steps"])


def test_cli_runs_a_fast_real_subset_and_writes_a_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "rehearsal.md"

    assert rehearse.main(["--only", "version,trace", "--json", "--report", str(report)]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["passed"] == 2
    assert payload["only"] == ["version", "trace"]
    assert [step["id"] for step in payload["steps"]] == ["version", "trace"]

    text = report.read_text(encoding="utf-8")
    assert "# Platoon 发布演练报告" in text
    assert "| 1 | version" in text
    assert "| 2 | trace" in text
    assert "通过" in text


@pytest.mark.skipif(os.name == "nt", reason="用 POSIX shell 伪造失败解释器")
def test_cli_returns_nonzero_and_keeps_failure_evidence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_python = tmp_path / "fake-python"
    fake_python.write_text("#!/bin/sh\necho 'cannot run gates' >&2\nexit 7\n", encoding="utf-8")
    fake_python.chmod(0o755)
    report = tmp_path / "failed.md"

    code = rehearse.main(
        [
            "--only",
            "version",
            "--python",
            str(fake_python),
            "--json",
            "--report",
            str(report),
        ]
    )

    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["failed"] == 1
    assert payload["steps"][0]["exit_code"] == 7
    assert "cannot run gates" in payload["steps"][0]["output_tail"]
    assert "cannot run gates" in report.read_text(encoding="utf-8")


def test_artifact_step_checks_the_sdist_before_installing_the_wheel() -> None:
    plan = rehearse.build_plan(profile="full", only=(), skip=())
    ids = [step.id for step in plan]
    assert ids.index("build") < ids.index("artifact") < ids.index("wheel")

    ctx = rehearse.Context(python="/usr/bin/python3", workdir=Path("/tmp/rehearsal"))
    command = plan[ids.index("artifact")].command(ctx)
    assert command[0] == "/usr/bin/python3"
    assert command[1] == "scripts/verify_artifact.py"
    assert command[2:4] == ["--dist", "dist"]
    assert command[-1] == "--json"


def test_install_step_is_posix_only_and_uses_a_temporary_venv() -> None:
    plan = {step.id: step for step in rehearse.build_plan(profile="full", only=(), skip=())}
    install = plan["install"]
    workdir = Path("/tmp/rehearsal")
    ctx = rehearse.Context(python="/usr/bin/python3", workdir=workdir)

    assert install.posix_only is True
    assert install.requires == ("bash",)
    command = install.command(ctx)
    assert command[0] == "bash"
    assert command[1] == "install.sh"
    assert "--venv" in command
    assert str(workdir / "install-venv") in command
    assert "--python" in command
