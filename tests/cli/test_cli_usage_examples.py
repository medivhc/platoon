"""P48 CLI 子命令示例：可解析、引用真实文件，核心示例可实际执行。"""

from __future__ import annotations

import json
import os
import shlex
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from tools import check_cli_examples

pytestmark = pytest.mark.feature("F-CLI-009")

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"


def _run(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    return subprocess.run(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )


def _example(command: str, index: int = 0) -> list[str]:
    line = check_cli_examples.examples()[command][index]
    tokens = shlex.split(line)
    assert tokens[:2] == ["platoon", command]
    return tokens[2:]


def _replace(args: list[str], mapping: dict[str, str]) -> list[str]:
    return [mapping.get(token, token) for token in args]


def _cmd(
    command: str,
    *,
    index: int = 0,
    mapping: dict[str, str] | None = None,
    extra: tuple[str, ...] = (),
) -> list[str]:
    args = _example(command, index)
    if mapping:
        args = _replace(args, mapping)
    return [command, *args, *extra]


def test_every_subcommand_has_help_examples() -> None:
    examples = check_cli_examples.examples()
    _, sub = check_cli_examples._parsers(REPO)

    assert set(examples) == set(sub.choices)
    assert all(lines for lines in examples.values())
    assert sum(len(lines) for lines in examples.values()) >= 24


def test_help_examples_are_parseable_and_reference_existing_files() -> None:
    assert check_cli_examples.problems(REPO) == []


def test_top_level_help_examples_are_parseable_and_reference_existing_files() -> None:
    examples = check_cli_examples.top_level_examples(REPO)
    _, sub = check_cli_examples._parsers(REPO)

    assert examples
    assert all(line.startswith("platoon ") for line in examples)
    assert all(check_cli_examples._check_top_level_line(line, sub, REPO) == [] for line in examples)
    assert any("examples/demo/org.yaml" in line for line in examples)


def test_run_example_executes_end_to_end(tmp_path: Path) -> None:
    mapping = {
        "examples/demo/org.yaml": str(REPO / "examples/demo/org.yaml"),
        "examples/demo/turns.yaml": str(REPO / "examples/demo/turns.yaml"),
    }
    record_dir = tmp_path / "recordings"
    recording = tmp_path / "run.json"
    args = _cmd(
        "run",
        mapping=mapping,
        extra=("--record-dir", str(record_dir), "--export", str(recording)),
    )

    result = _run(args, cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    assert "state: succeeded" in result.stdout
    assert recording.exists()

    replay = _run(["replay", str(recording), "--task", "t1", "--json"], cwd=tmp_path)
    assert replay.returncode == 0, replay.stderr
    assert '"verified": true' in replay.stdout


def test_readonly_examples_execute(tmp_path: Path) -> None:
    validate_demo = _run(_cmd("validate"), cwd=REPO)
    assert validate_demo.returncode == 0, validate_demo.stderr
    assert "demo" in validate_demo.stdout

    validate = _run(_cmd("validate", index=1), cwd=REPO)
    assert validate.returncode == 0, validate.stderr
    assert '"org": "hello"' in validate.stdout

    replay = _run(_cmd("replay"), cwd=REPO)
    assert replay.returncode == 0, replay.stderr
    assert '"verified": true' in replay.stdout

    replay_task = _run(_cmd("replay", index=1), cwd=REPO)
    assert replay_task.returncode == 0, replay_task.stderr
    assert "t1" in replay_task.stdout

    compare = _run(_cmd("compare"), cwd=REPO)
    assert compare.returncode == 0, compare.stderr
    assert '"changed": false' in compare.stdout

    compare_org = _run(_cmd("compare", index=1), cwd=REPO)
    assert compare_org.returncode == 0, compare_org.stderr
    assert '"changed": false' in compare_org.stdout

    permissions = _run(
        _cmd("permissions", extra=("--record-dir", str(tmp_path / "recordings"))),
        cwd=REPO,
    )
    assert permissions.returncode == 0, permissions.stderr
    assert "owner" in permissions.stdout


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_serve_example_executes(tmp_path: Path) -> None:
    """serve 是前台阻塞进程，用临时端口启动后探测 /health，再终止。"""
    port = _free_port()
    mapping = {
        "examples/demo/org.yaml": str(REPO / "examples/demo/org.yaml"),
        "examples/demo/turns.yaml": str(REPO / "examples/demo/turns.yaml"),
        "8080": str(port),
    }
    args = _cmd(
        "serve",
        mapping=mapping,
        extra=("--record-dir", str(tmp_path / "recordings")),
    )
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")

    proc = subprocess.Popen(
        [sys.executable, "-m", "platoon", *args],
        cwd=tmp_path,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        health: dict[str, object] | None = None
        deadline = time.monotonic() + 15
        last_error: OSError | None = None
        while time.monotonic() < deadline and proc.poll() is None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as response:
                    health = json.loads(response.read())
                break
            except OSError as exc:
                last_error = exc
                time.sleep(0.1)

        if health is None:
            detail = ""
            if proc.poll() is not None:
                detail = f"; stderr={proc.stderr.read() if proc.stderr is not None else ''}"
            raise AssertionError(f"serve 示例未启动：{last_error}{detail}")
        assert health["ok"] is True
        assert health["org"] == "demo"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()


def test_member_examples_execute_in_sequence(tmp_path: Path) -> None:
    record_dir = tmp_path / "recordings"
    spec = str(REPO / "examples/demo/team-org.yaml")
    mapping = {"examples/demo/team-org.yaml": spec}

    members = _run(
        _cmd("members", index=2, mapping=mapping, extra=("--record-dir", str(record_dir))),
        cwd=tmp_path,
    )
    assert members.returncode == 0, members.stderr
    assert '"alice"' in members.stdout

    members_plain = _run(
        _cmd("members", mapping=mapping, extra=("--record-dir", str(record_dir))),
        cwd=tmp_path,
    )
    assert members_plain.returncode == 0, members_plain.stderr
    assert "name: alice" in members_plain.stdout

    members_admin = _run(
        _cmd("members", index=1, mapping=mapping, extra=("--record-dir", str(record_dir))),
        cwd=tmp_path,
    )
    assert members_admin.returncode == 0, members_admin.stderr
    assert '"bob"' in members_admin.stdout

    invite = _run(
        _cmd("invite", mapping=mapping, extra=("--record-dir", str(record_dir), "--json")),
        cwd=tmp_path,
    )
    assert invite.returncode == 0, invite.stderr
    token = json.loads(invite.stdout)["token"]

    invitations = _run(
        _cmd("invitations", mapping=mapping, extra=("--record-dir", str(record_dir))),
        cwd=tmp_path,
    )
    assert invitations.returncode == 0, invitations.stderr
    assert "dave" in invitations.stdout

    invitations_json = _run(
        _cmd("invitations", index=1, mapping=mapping, extra=("--record-dir", str(record_dir))),
        cwd=tmp_path,
    )
    assert invitations_json.returncode == 0, invitations_json.stderr
    assert "dave" in invitations_json.stdout

    accept = _run(
        _cmd(
            "accept",
            mapping={
                **mapping,
                "inv_xxx": token,
                "recordings": str(record_dir),
            },
        ),
        cwd=tmp_path,
    )
    assert accept.returncode == 0, accept.stderr
    assert "name: dave" in accept.stdout

    role = _run(
        _cmd("role", mapping=mapping, extra=("--record-dir", str(record_dir), "--json")),
        cwd=tmp_path,
    )
    assert role.returncode == 0, role.stderr
    assert '"role": "admin"' in role.stdout

    audit = _run(
        _cmd("audit", mapping=mapping, extra=("--record-dir", str(record_dir), "--json")),
        cwd=tmp_path,
    )
    assert audit.returncode == 0, audit.stderr
    assert "member.role" in audit.stdout

    audit_filtered = _run(
        _cmd("audit", index=1, mapping=mapping, extra=("--record-dir", str(record_dir), "--json")),
        cwd=tmp_path,
    )
    assert audit_filtered.returncode == 0, audit_filtered.stderr
    assert "member.role" in audit_filtered.stdout

    second = _run(
        _cmd(
            "invite",
            index=1,
            mapping={**mapping, "recordings": str(record_dir), "dave": "erin"},
            extra=("--as", "alice"),
        ),
        cwd=tmp_path,
    )
    assert second.returncode == 0, second.stderr
    second_token = json.loads(second.stdout)["token"]

    revoke = _run(
        _cmd(
            "revoke",
            mapping={**mapping, "inv_xxx": second_token},
            extra=("--record-dir", str(record_dir), "--json"),
        ),
        cwd=tmp_path,
    )
    assert revoke.returncode == 0, revoke.stderr
    assert '"status": "revoked"' in revoke.stdout

    remove = _run(
        _cmd("remove", mapping=mapping, extra=("--record-dir", str(record_dir), "--json")),
        cwd=tmp_path,
    )
    assert remove.returncode == 0, remove.stderr
    assert '"name": "dave"' in remove.stdout
