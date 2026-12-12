# P11 多 Python 版本测试证据

> 历史记录：本文件是 P11 时点的测试矩阵，测试数量不再代表当前 main；
> 最新复验见 [`p15-release-audit.md`](p15-release-audit.md)。
>
> 验收日期：2026-12-12
> 分支：`p11-release-e2e`（基线 `main@4905f81`）
> 环境：Linux x86_64，uv 管理的隔离环境

## 全量测试矩阵

命令：

```bash
PLATOON_PENDING=xfail uv run --extra dev -p <版本> pytest tests/ -q
```

| Python | 解释器版本 | 结果 | 可追溯性 |
| --- | --- | --- | --- |
| 3.11 | 3.11.13 | `143 passed, 1 skipped` | `MVP 32/32` |
| 3.12 | 3.12.11 | `143 passed, 1 skipped` | `MVP 32/32` |
| 3.13 | 3.13.5 | `143 passed, 1 skipped` | `MVP 32/32` |

唯一的 skip 是 `tests/harness_selftest/test_harness.py` 中“`platoon.api` 不存在时才运行”的
用例；当前 `platoon.api` 已存在，因此按设计跳过，不是用 skip/xfail 绕过验收。

## CI 覆盖

[`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) 的 `test` 矩阵固定覆盖
`3.11` / `3.12` / `3.13`，每个版本执行：

```bash
pytest -rx --junitxml=report.xml
python tools/check_trace.py
```

另有 `release` 任务在 Python 3.12 上构建 sdist / wheel、在干净 venv 安装 wheel，并运行
`scripts/e2e_release.py`。
