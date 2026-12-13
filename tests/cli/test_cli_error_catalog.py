"""F-CLI-010 错误码目录：稳定字段、分类筛选与文档一致性。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import platoon
import platoon.cli as cli
import platoon.errors as errors
from platoon.errors import (
    CONTRACT_ERROR_CODES,
    ERROR_CATALOG,
    ERROR_CATEGORIES,
    EXIT_CONTRACT_ERROR,
    EXIT_INTERRUPTED,
    EXIT_LOCAL_ERROR,
    EXIT_OK,
    EXIT_TIMEOUT,
    exit_code_for,
    http_status_for,
)

pytestmark = pytest.mark.feature("F-CLI-010")

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"
GUIDE = REPO / "docs" / "USER-GUIDE.md"

_CODE_ROW = re.compile(r"^\|\s*`([a-z][a-z_]*)`\s*\|\s*`([a-z]+)`\s*\|\s*(\d+)\s*\|\s*([^|]+?)\s*\|")


def _run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    return subprocess.run(
        [sys.executable, "-m", "platoon", *args],
        cwd=cwd or REPO,
        env=env,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )


def _expected_rows() -> dict[str, tuple[str, int, int | None]]:
    return {spec.code: (spec.category, spec.exit_code, spec.http_status) for spec in ERROR_CATALOG}


def _guide_rows() -> dict[str, tuple[str, int, int | None]]:
    text = GUIDE.read_text(encoding="utf-8")
    heading = "### 6.6 错误码目录"
    start = text.find(heading)
    assert start >= 0, f"用户指南缺少章节：{heading}"
    end = text.find("\n## ", start)
    section = text[start : end if end >= 0 else len(text)]
    rows: dict[str, tuple[str, int, int | None]] = {}
    for line in section.splitlines():
        match = _CODE_ROW.match(line)
        if match is None:
            continue
        code, category, exit_text, http_text = match.groups()
        http_status = None if http_text in {"-", ""} else int(http_text)
        rows[code] = (category, int(exit_text), http_status)
    return rows


def test_F_CLI_010_a_catalog_lists_every_error_constant() -> None:
    declared = {
        value for name, value in vars(errors).items() if name.startswith("ERR_") and isinstance(value, str)
    }
    assert declared
    assert declared == CONTRACT_ERROR_CODES
    assert declared <= {spec.code for spec in ERROR_CATALOG}


def test_F_CLI_010_a_catalog_entries_are_complete_and_stable() -> None:
    codes = [spec.code for spec in ERROR_CATALOG]
    assert len(codes) == len(set(codes)), "错误码不能重复"
    expected = sorted(
        codes,
        key=lambda code: (ERROR_CATEGORIES.index(errors.ERROR_SPECS[code].category), code),
    )
    assert codes == expected

    seen_categories: list[str] = []
    for spec in ERROR_CATALOG:
        assert spec.code
        assert spec.category in ERROR_CATEGORIES
        assert spec.scope in {"contract", "cli"}
        assert spec.summary.strip()
        assert spec.exit_code in {EXIT_LOCAL_ERROR, EXIT_CONTRACT_ERROR, EXIT_TIMEOUT, EXIT_INTERRUPTED}
        assert spec.http_status is None or 100 <= spec.http_status <= 599
        if not seen_categories or seen_categories[-1] != spec.category:
            seen_categories.append(spec.category)
    assert len(seen_categories) == len(set(seen_categories)), "目录必须按分类分组"


def test_F_CLI_010_a_contract_codes_use_contract_exit_codes() -> None:
    cli_codes = {spec.code: spec.exit_code for spec in ERROR_CATALOG if spec.scope == "cli"}
    assert cli_codes == {"cli_error": 1, "interrupted": 130, "timeout": 3}
    for spec in ERROR_CATALOG:
        if spec.scope == "contract":
            assert spec.exit_code in {EXIT_LOCAL_ERROR, EXIT_CONTRACT_ERROR}, spec.code
    assert exit_code_for("file_not_found") == EXIT_LOCAL_ERROR
    assert exit_code_for("invalid_org_spec") == EXIT_CONTRACT_ERROR
    assert exit_code_for("timeout") == EXIT_TIMEOUT
    assert exit_code_for("interrupted") == EXIT_INTERRUPTED
    assert exit_code_for("not_a_real_code") == EXIT_CONTRACT_ERROR


def test_F_CLI_010_a_http_statuses_come_from_the_catalog() -> None:
    from platoon.httpapi import _status_for_code

    for spec in ERROR_CATALOG:
        expected = spec.http_status if spec.http_status is not None else 400
        assert int(_status_for_code(spec.code)) == expected, spec.code
        assert http_status_for(spec.code) == spec.http_status
    assert http_status_for("rate_limited") == 429
    assert http_status_for("invitation_expired") == 410
    assert http_status_for("invalid_recording") is None


def test_F_CLI_010_a_every_catalog_code_has_a_hint() -> None:
    for spec in ERROR_CATALOG:
        hint = cli._hint_for(spec.code, "reason")
        assert hint is not None, spec.code
        assert hint.strip(), spec.code


def test_F_CLI_010_a_errors_command_lists_every_code() -> None:
    result = _run("errors")

    assert result.returncode == EXIT_OK, result.stderr
    assert result.stderr == ""
    assert "错误码目录" in result.stdout
    for spec in ERROR_CATALOG:
        assert spec.code in result.stdout


def test_F_CLI_010_b_errors_json_has_a_stable_shape() -> None:
    result = _run("errors", "--json")

    assert result.returncode == EXIT_OK, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert set(payload) == {"version", "total", "errors"}
    assert payload["version"] == platoon.__version__
    assert payload["total"] == len(ERROR_CATALOG)
    assert [entry["code"] for entry in payload["errors"]] == [spec.code for spec in ERROR_CATALOG]
    for entry, spec in zip(payload["errors"], ERROR_CATALOG, strict=True):
        assert set(entry) == {"code", "category", "exit_code", "http_status", "scope", "summary"}
        assert entry["category"] == spec.category
        assert entry["exit_code"] == spec.exit_code
        assert entry["http_status"] == spec.http_status
        assert entry["scope"] == spec.scope
        assert entry["summary"] == spec.summary


def test_F_CLI_010_c_category_filter_matches_json() -> None:
    expected = {spec.code for spec in ERROR_CATALOG if spec.category == "member"}
    assert expected

    text = _run("errors", "--category", "member")
    payload = _run("errors", "--category", "member", "--json")

    assert text.returncode == EXIT_OK, text.stderr
    assert payload.returncode == EXIT_OK, payload.stderr
    for code in expected:
        assert code in text.stdout
    filtered = json.loads(payload.stdout)
    assert {entry["code"] for entry in filtered["errors"]} == expected
    assert all(entry["category"] == "member" for entry in filtered["errors"])
    assert filtered["total"] == len(expected)


def test_F_CLI_010_d_unknown_category_is_a_parameter_error() -> None:
    result = _run("errors", "--category", "nope")

    assert result.returncode == EXIT_CONTRACT_ERROR
    assert "参数错误" in result.stderr
    assert "platoon errors --help" in result.stderr
    assert "Traceback" not in result.stderr


def test_F_CLI_010_e_user_guide_catalog_matches_registry() -> None:
    assert _guide_rows() == _expected_rows()


def test_F_CLI_010_e_errors_command_is_discoverable() -> None:
    top_level = _run("--help")
    subcommand = _run("errors", "--help")

    assert top_level.returncode == EXIT_OK
    assert "errors" in top_level.stdout
    assert subcommand.returncode == EXIT_OK
    assert "platoon errors --json" in subcommand.stdout
