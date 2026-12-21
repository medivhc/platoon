"""F-ORG-005 从内置模板生成组织声明。

模板命令是“先给可运行的起点，再改声明”的入口：`--list` 列出内置模板，
`platoon template software-team` 输出可直接校验/启动的组织声明，`--output` 写入文件，
已有文件默认不覆盖，需要 `--force`；`--json` 提供稳定的机器可读摘要。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from tests.support import assert_no_traceback, run_cli, write_text

pytestmark = [pytest.mark.feature("F-ORG-005"), pytest.mark.v2]


def _run(args: list[str], *, cwd: Path, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return run_cli(args, cwd=cwd, input_text=input_text, timeout=60)


def test_F_ORG_005_a_list_shows_builtin_software_team_template(tmp_path: Path) -> None:
    human = _run(["template", "--list"], cwd=tmp_path)
    assert human.returncode == 0, human.stderr
    assert human.stderr == ""
    assert "software-team" in human.stdout
    assert "软件小队" in human.stdout
    for role in ("pm", "dev", "qa"):
        assert role in human.stdout

    as_json = _run(["template", "--list", "--json"], cwd=tmp_path)
    assert as_json.returncode == 0, as_json.stderr
    assert as_json.stderr == ""
    payload = json.loads(as_json.stdout)
    assert set(payload) == {"templates"}
    entries = payload["templates"]
    names = [entry["name"] for entry in entries]
    assert names == sorted(names)
    software_team = next(entry for entry in entries if entry["name"] == "software-team")
    assert software_team["org"] == "software-team"
    assert software_team["roles"] == ["pm", "dev", "qa"]
    assert "软件小队" in software_team["description"]


def test_F_ORG_005_b_stdout_generation_is_valid_and_deterministic(tmp_path: Path) -> None:
    first = _run(["template", "software-team"], cwd=tmp_path)
    second = _run(["template", "software-team"], cwd=tmp_path)
    assert first.returncode == 0, first.stderr
    assert first.stderr == ""
    assert second.returncode == 0, second.stderr
    assert first.stdout == second.stdout
    assert first.stdout.endswith("\n")

    data = yaml.safe_load(first.stdout)
    assert data["org"] == "software-team"
    assert list(data["roles"]) == ["pm", "dev", "qa"]
    assert data["roles"]["pm"]["reports_to"] is None
    assert data["roles"]["dev"]["reports_to"] == "pm"
    assert data["roles"]["qa"]["reports_to"] == "pm"
    for role in data["roles"].values():
        assert role["model"] == "scripted"
        assert isinstance(role["budget"], int) and role["budget"] > 0
    assert set(data["roles"]["dev"]["tools"]) == {"read_file", "write_file", "run_tests"}
    assert set(data["roles"]["qa"]["tools"]) == {"read_file", "run_tests"}

    spec_path = write_text(tmp_path / "org.yaml", first.stdout)
    validated = _run(["validate", str(spec_path), "--json"], cwd=tmp_path)
    assert validated.returncode == 0, validated.stderr
    summary = json.loads(validated.stdout)
    assert summary["org"] == "software-team"
    assert summary["roles"] == ["pm", "dev", "qa"]
    assert summary["effective_models"] == {"pm": "scripted", "dev": "scripted", "qa": "scripted"}


def test_F_ORG_005_c_output_writes_file_and_requires_force_to_overwrite(tmp_path: Path) -> None:
    target = tmp_path / "org.yaml"
    written = _run(
        ["template", "software-team", "--output", str(target), "--json"],
        cwd=tmp_path,
    )
    assert written.returncode == 0, written.stderr
    assert written.stderr == ""
    payload = json.loads(written.stdout)
    assert payload["template"] == "software-team"
    assert payload["org"] == "software-team"
    assert payload["roles"] == ["pm", "dev", "qa"]
    assert payload["output"] == str(target)
    assert payload["content"] == target.read_text(encoding="utf-8")
    assert yaml.safe_load(target.read_text(encoding="utf-8"))["org"] == "software-team"

    marker = "org: my-edited-team\nroles:\n  solo:\n    reports_to: null\n    budget: 1\n    model: scripted\n"
    target.write_text(marker, encoding="utf-8")
    conflict = _run(["template", "software-team", "--output", str(target)], cwd=tmp_path)
    assert conflict.returncode == 1
    assert conflict.stdout == ""
    assert conflict.stderr.startswith("cli_error: ")
    assert "提示：" in conflict.stderr
    assert "--force" in conflict.stderr
    assert_no_traceback(conflict)
    assert target.read_text(encoding="utf-8") == marker

    forced = _run(
        ["template", "software-team", "--output", str(target), "--force"],
        cwd=tmp_path,
    )
    assert forced.returncode == 0, forced.stderr
    assert forced.stderr == ""
    assert str(target) in forced.stdout
    assert "已生成" in forced.stdout
    assert target.read_text(encoding="utf-8") == payload["content"]

    plain = tmp_path / "plain.yaml"
    plain_result = _run(
        ["template", "software-team", "--output", str(plain)],
        cwd=tmp_path,
    )
    assert plain_result.returncode == 0, plain_result.stderr
    assert plain_result.stderr == ""
    assert str(plain) in plain_result.stdout
    assert "已生成" in plain_result.stdout
    assert yaml.safe_load(plain.read_text(encoding="utf-8"))["org"] == "software-team"


def test_F_ORG_005_d_generated_spec_can_be_edited_and_run(tmp_path: Path) -> None:
    spec_path = tmp_path / "org.yaml"
    generated = _run(
        ["template", "software-team", "--output", str(spec_path)],
        cwd=tmp_path,
    )
    assert generated.returncode == 0, generated.stderr

    data = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    data["org"] = "my-software-team"
    data["roles"]["pm"]["budget"] = 12345
    spec_path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")

    validated = _run(["validate", str(spec_path), "--json"], cwd=tmp_path)
    assert validated.returncode == 0, validated.stderr
    summary = json.loads(validated.stdout)
    assert summary["org"] == "my-software-team"

    script = write_text(
        tmp_path / "turns.yaml",
        "pm:\n  - {action: deliver, status: success, artifact: ok.txt}\n",
    )
    recording = tmp_path / "run.json"
    ran = _run(
        [
            "run",
            str(spec_path),
            "--script",
            str(script),
            "--record-dir",
            str(tmp_path / "recordings"),
            "--submit",
            "交付一个小目标",
            "--acceptance",
            "可以验收",
            "--to",
            "pm",
            "--wait",
            "5",
            "--export",
            str(recording),
            "--json",
        ],
        cwd=tmp_path,
    )
    assert ran.returncode == 0, ran.stderr
    task = json.loads(ran.stdout)
    assert task["state"] == "succeeded"
    assert task["assignee"] == "pm"
    assert task["result"]["artifact"] == "ok.txt"

    replayed = _run(["replay", str(recording), "--json"], cwd=tmp_path)
    assert replayed.returncode == 0, replayed.stderr
    assert json.loads(replayed.stdout)["verified"] is True


@pytest.mark.parametrize(
    "args",
    [
        ["template"],
        ["template", "no-such-template"],
        ["template", "--list", "--output", "org.yaml"],
        ["template", "software-team", "--list"],
    ],
)
def test_F_ORG_005_e_invalid_invocations_are_parameter_errors(tmp_path: Path, args: list[str]) -> None:
    result = _run(args, cwd=tmp_path)

    assert result.returncode == 2, result.stderr
    assert result.stdout == ""
    assert "参数错误" in result.stderr
    assert "platoon template --help" in result.stderr
    assert "Traceback" not in result.stderr
    assert not (tmp_path / "org.yaml").exists()


def test_F_ORG_005_f_output_errors_are_actionable_local_errors(tmp_path: Path) -> None:
    directory = tmp_path / "directory"
    directory.mkdir()
    to_directory = _run(
        ["template", "software-team", "--output", str(directory)],
        cwd=tmp_path,
    )
    assert to_directory.returncode == 1
    assert to_directory.stdout == ""
    assert to_directory.stderr.startswith("cli_error: ")
    assert "提示：" in to_directory.stderr
    assert_no_traceback(to_directory)

    missing_parent = tmp_path / "missing" / "org.yaml"
    to_missing = _run(
        ["template", "software-team", "--output", str(missing_parent)],
        cwd=tmp_path,
    )
    assert to_missing.returncode == 1
    assert to_missing.stdout == ""
    assert to_missing.stderr.startswith("cli_error: ")
    assert "提示：" in to_missing.stderr
    assert_no_traceback(to_missing)
    assert not missing_parent.exists()


def test_F_ORG_005_g_json_generation_reports_summary_and_content(tmp_path: Path) -> None:
    result = _run(["template", "software-team", "--json"], cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert set(payload) == {"template", "org", "roles", "output", "content"}
    assert payload["template"] == "software-team"
    assert payload["org"] == "software-team"
    assert payload["roles"] == ["pm", "dev", "qa"]
    assert payload["output"] is None
    assert yaml.safe_load(payload["content"])["org"] == "software-team"
