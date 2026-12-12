"""工作区的跨平台 shell 声明：解析、校验与默认值。"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from platoon.errors import ERR_INVALID_ORG_SPEC, PlatoonError
from platoon.spec import parse_spec


def _repo(path: Path) -> Path:
    path.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.email", "t@t"], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.name", "t"], check=True)
    (path / "README.md").write_text("demo\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(path), "commit", "-q", "-m", "init"], check=True)
    return path


def _spec(repo: Path, *, shell: str | None = None) -> dict[str, object]:
    workspace: dict[str, str] = {"repo": str(repo), "test": "python -m pytest"}
    if shell is not None:
        workspace["shell"] = shell
    return {
        "org": "platform",
        "roles": {"pm": {"reports_to": None, "budget": 100, "model": "scripted"}},
        "workspace": workspace,
    }


def test_workspace_shell_defaults_to_auto_and_is_not_repeated_in_to_dict(tmp_path: Path) -> None:
    spec = parse_spec(_spec(_repo(tmp_path / "repo")))

    assert spec.workspace is not None
    assert spec.workspace.shell == "auto"
    assert "shell" not in spec.to_dict()["workspace"]


def test_workspace_shell_can_select_powershell_or_cmd(tmp_path: Path) -> None:
    repo = _repo(tmp_path / "repo")
    spec = parse_spec(_spec(repo, shell="PowerShell"))

    assert spec.workspace is not None
    assert spec.workspace.shell == "powershell"
    assert spec.to_dict()["workspace"]["shell"] == "powershell"


def test_unknown_workspace_shell_is_an_invalid_org_spec(tmp_path: Path) -> None:
    with pytest.raises(PlatoonError) as caught:
        parse_spec(_spec(_repo(tmp_path / "repo"), shell="fish"))

    assert caught.value.code == ERR_INVALID_ORG_SPEC
    assert caught.value.location == "workspace.shell"
