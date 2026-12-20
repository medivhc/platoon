"""P101 验收矩阵：字段解析、漂移检测与真实仓库护栏。"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "tools" / "acceptance_matrix.py"

RECORD = """\
# P900 · 示例验收（`p900-demo`）

- 分支：`p900-demo`（基于 `origin/main@abcdef1`，独立 worktree）
- 日期：2026-12-20
- 类型：示例记录的验收类型
- 相关测试：`tests/unit/test_demo.py`
"""


@pytest.fixture(scope="module")
def matrix() -> ModuleType:
    spec = importlib.util.spec_from_file_location("acceptance_matrix", TOOL)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    directory = tmp_path / "docs" / "acceptance"
    directory.mkdir(parents=True)
    for name, text in files.items():
        (directory / name).write_text(text, encoding="utf-8")
    return tmp_path


def test_entry_parses_header_fields(matrix: ModuleType, tmp_path: Path) -> None:
    root = _repo(tmp_path, {"p900-demo.md": RECORD})

    row = matrix.entry(root / "docs" / "acceptance" / "p900-demo.md")

    assert row["file"] == "p900-demo.md"
    assert row["title"] == "P900 · 示例验收（`p900-demo`）"
    assert row["branch"] == "p900-demo"
    assert row["base"] == "abcdef1"
    assert row["date"] == "2026-12-20"
    assert row["summary"] == "示例记录的验收类型"


def test_entry_ignores_body_tables(matrix: ModuleType, tmp_path: Path) -> None:
    text = RECORD + "\n## 1. 明细\n\n| 日期 | 2026-01-01 |\n| --- | --- |\n"
    root = _repo(tmp_path, {"p900-demo.md": text})

    row = matrix.entry(root / "docs" / "acceptance" / "p900-demo.md")

    assert row["date"] == "2026-12-20"


def test_render_lists_every_record_in_name_order(matrix: ModuleType, tmp_path: Path) -> None:
    root = _repo(tmp_path, {"b.md": RECORD, "a.md": RECORD})

    text = matrix.render(root)

    assert text.index("[`a.md`](a.md)") < text.index("[`b.md`](b.md)")
    assert "当前共 **2** 篇记录" in text


def test_render_skips_index_itself(matrix: ModuleType, tmp_path: Path) -> None:
    root = _repo(tmp_path, {"a.md": RECORD, "INDEX.md": "# 旧矩阵\n"})

    assert "INDEX.md" not in matrix.render(root).split("| --- | --- |")[1]


def test_problems_reports_missing_index(matrix: ModuleType, tmp_path: Path) -> None:
    root = _repo(tmp_path, {"a.md": RECORD})

    assert matrix.problems(root) == ["缺少验收矩阵：docs/acceptance/INDEX.md"]


def test_problems_report_stale_index(matrix: ModuleType, tmp_path: Path) -> None:
    root = _repo(tmp_path, {"a.md": RECORD})
    (root / "docs" / "acceptance" / "INDEX.md").write_text("# 手写矩阵\n", encoding="utf-8")

    problems = matrix.problems(root)

    assert problems == ["验收矩阵与记录不一致：运行 python tools/acceptance_matrix.py --write"]


def test_write_then_check_round_trips(matrix: ModuleType, tmp_path: Path) -> None:
    root = _repo(tmp_path, {"a.md": RECORD, "b.md": RECORD.replace("P900", "P901")})

    assert matrix.main(["--write", "--root", str(root)]) == 0
    assert matrix.problems(root) == []
    assert matrix.main(["--check", "--root", str(root)]) == 0


def test_check_fails_on_stale_index(
    matrix: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _repo(tmp_path, {"a.md": RECORD})
    (root / "docs" / "acceptance" / "INDEX.md").write_text("# 手写矩阵\n", encoding="utf-8")

    assert matrix.main(["--check", "--root", str(root)]) == 1
    assert "验收矩阵校验失败" in capsys.readouterr().out


def test_empty_directory_is_reported(matrix: ModuleType, tmp_path: Path) -> None:
    root = _repo(tmp_path, {})

    assert matrix.problems(root) == ["docs/acceptance 下没有验收记录"]


def test_repository_matrix_matches_records(matrix: ModuleType) -> None:
    assert matrix.problems(REPO) == []
    rows = matrix.entries(REPO)
    assert len(rows) > 100
    assert all(row["title"] for row in rows)


def test_repository_matrix_links_every_record(matrix: ModuleType) -> None:
    text = (REPO / "docs" / "acceptance" / "INDEX.md").read_text(encoding="utf-8")
    missing = [row["file"] for row in matrix.entries(REPO) if f"]({row['file']})" not in text]

    assert missing == []
