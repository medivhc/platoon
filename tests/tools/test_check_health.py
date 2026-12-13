"""P75 模块健康度检查：行数统计、超限报告与仓库护栏。"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "tools" / "check_health.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_health", TOOL)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_module_line_counts_skip_vendor_and_cache(tmp_path: Path) -> None:
    check_health = _load()
    source = tmp_path / "pkg"
    (source / "_vendor").mkdir(parents=True)
    (source / "__pycache__").mkdir()
    (source / "core.py").write_text("one\ntwo\n", encoding="utf-8")
    (source / "_vendor" / "sdk.py").write_text("ignored\n", encoding="utf-8")
    (source / "__pycache__" / "core.py").write_text("ignored\n", encoding="utf-8")

    assert check_health.module_line_counts(source) == {"core.py": 2}


def test_oversized_modules_reports_only_over_limit_sorted(tmp_path: Path) -> None:
    check_health = _load()
    counts = {"small.py": 10, "large.py": 1201, "medium.py": 1000}

    assert check_health.oversized_modules(counts, 1000) == ["large.py: 1201 行（上限 1000）"]


def test_check_reports_empty_source(tmp_path: Path) -> None:
    check_health = _load()
    source = tmp_path / "empty"
    source.mkdir()

    assert check_health.check(source, max_lines=1000) == [f"没有找到可检查的模块：{source}"]


def test_repository_modules_stay_under_health_limit() -> None:
    check_health = _load()
    source = REPO / "src" / "platoon"

    assert check_health.check(source, max_lines=check_health.DEFAULT_MAX_LINES) == []
