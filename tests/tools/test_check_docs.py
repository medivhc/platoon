"""P43 文档一致性检查：用户旅程、命令覆盖、测试计数与相对链接。"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "tools" / "check_docs.py"


@pytest.fixture(scope="module")
def check_docs() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_docs", TOOL)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_journey_requires_first_run_section(check_docs: ModuleType) -> None:
    problems = check_docs._journey_problems("## 1. 安装\n## 3. 核心场景\n")

    assert any("2. 首次运行" in problem for problem in problems)


def test_journey_reports_wrong_order(check_docs: ModuleType) -> None:
    problems = check_docs._journey_problems("\n".join(reversed(check_docs.JOURNEY)))

    assert any("顺序" in problem for problem in problems)


def test_command_table_reports_missing_rows(check_docs: ModuleType) -> None:
    text = "## CLI 命令速查\n\n| `validate` | ... |\n\n## 4. 故障排查\n"

    problems = check_docs._command_table_problems(text, ["validate", "run"])

    assert problems == ["README 命令表缺少子命令：run"]


def test_counts_must_agree(check_docs: ModuleType) -> None:
    problems = check_docs._count_problems(
        {
            "README.md": "`475 passed, 4 skipped`",
            "docs/USER-GUIDE.md": "`435 passed, 4 skipped`",
        }
    )

    assert any("测试计数不一致" in problem for problem in problems)


def test_relative_links_must_exist(check_docs: ModuleType, tmp_path: Path) -> None:
    problems = check_docs._link_problems(tmp_path, "README.md", "[缺失](docs/missing.md)")

    assert problems == ["README.md 链接不存在：docs/missing.md"]


def test_repository_docs_pass_static_checks(
    check_docs: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    assert check_docs.main([]) == 0
    assert "文档一致性通过" in capsys.readouterr().out
