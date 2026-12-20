"""P101 CLI 参考文档：生成内容必须与解析器、错误码目录逐项一致。"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "tools" / "cli_reference.py"


@pytest.fixture(scope="module")
def reference() -> ModuleType:
    spec = importlib.util.spec_from_file_location("cli_reference", TOOL)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_repository_reference_matches_parser(reference: ModuleType) -> None:
    assert reference.check(REPO, REPO / "docs" / "CLI-REFERENCE.md") == []


def test_reference_lists_every_subcommand_and_option(reference: ModuleType) -> None:
    _, sub, _ = reference._load(REPO)
    text = reference.render(REPO)

    for name, parser in sub.choices.items():
        assert f"## `{name}`" in text
        for action in parser._actions:
            if not action.option_strings or action.dest == "help":
                continue
            for flag in action.option_strings:
                assert f"`{flag}`" in text, f"{name} 缺少 {flag}"


def test_reference_renders_choices_and_defaults(reference: ModuleType) -> None:
    text = reference.render(REPO)

    assert "`owner` / `admin` / `member`" in text
    assert "`http://127.0.0.1:8080`" in text
    assert "`recordings`" in text


def test_reference_exit_codes_come_from_error_catalog(reference: ModuleType) -> None:
    _, _, errors = reference._load(REPO)
    text = reference.render(REPO)
    expected = {spec.exit_code for spec in errors.ERROR_CATALOG}

    for code in expected:
        assert f"| `{code}` |" in text
    assert "| `0` |" in text


def test_drift_is_reported_with_line_number(reference: ModuleType, tmp_path: Path) -> None:
    doc = tmp_path / "CLI-REFERENCE.md"
    lines = reference.render(REPO).splitlines()
    lines[3] = "本文件被手改过"
    doc.write_text("\n".join(lines) + "\n", encoding="utf-8")

    problems = reference.check(REPO, doc)

    assert problems
    assert "第 4 行" in problems[0]
    assert "tools/cli_reference.py --write" in problems[1]


def test_missing_reference_is_reported(reference: ModuleType, tmp_path: Path) -> None:
    problems = reference.check(REPO, tmp_path / "missing.md")

    assert problems == [f"缺少 CLI 参考：{tmp_path / 'missing.md'}"]


def test_write_then_check_round_trips(reference: ModuleType, tmp_path: Path) -> None:
    doc = tmp_path / "nested" / "CLI-REFERENCE.md"

    assert reference.main(["--write", "--root", str(REPO), "--doc", str(doc)]) == 0
    assert doc.exists()
    assert reference.check(REPO, doc) == []


def test_check_mode_fails_on_drift(
    reference: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    doc = tmp_path / "CLI-REFERENCE.md"
    doc.write_text("# 手写的过时参考\n", encoding="utf-8")

    assert reference.main(["--check", "--root", str(REPO), "--doc", str(doc)]) == 1
    assert "CLI 参考校验失败" in capsys.readouterr().out


def test_cells_are_escaped_for_markdown_tables(reference: ModuleType) -> None:
    assert reference._cell("a | b\nc") == "a \\| b c"
