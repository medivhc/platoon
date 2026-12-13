# P56 发布运维补齐（升级/回滚边界、发布物校验、CHANGELOG）

- 分支：`p56-release-ops`
- 基线：`origin/main@b3308fe`（含 P52 稳定性、P54 CLI 拆分与 P55 基准复跑）
- 日期：2026-12-13
- 环境：Linux x86_64 / Python 3.12（uv 管理）
- 结论：**通过**。升级/回滚新增 4 条边界回归，新增 sdist 校验脚本与 12 条用例，
  近三次迭代 CHANGELOG 记录核对完成；全量测试 `558 passed, 4 skipped`。

## 1. 升级/回滚边界回归

`tests/release/test_rolling_upgrade.py` 原有 2 条（完整升级 + 手动回滚、健康检查失败
自动回滚），本轮新增 4 条：

| 用例 | 边界 | 断言 |
| --- | --- | --- |
| `test_F_REL_001_c_...` | 首次上线，没有 `previous` | 升级成功且不创建 `previous`；`rollback` 返回 1 并提示“没有可回滚的 previous”，`current` 保持不变 |
| `test_F_REL_001_d_...` | 第二个节点缺少暂存版本目录 | 整体返回 1；已切换的第一个节点回滚到旧版本，其 `previous` 保留新版本便于排查 |
| `test_F_REL_001_e_...` | `current` 指向已删除的版本目录 | `status` 返回 1、`ok=false`、节点 `healthy=false`，detail 说明健康检查无法执行，且无 traceback |
| `test_F_REL_001_f_...` | 多节点回滚，部分节点没有 `previous` | 可回滚节点完成回滚，失败节点保持原 `current`，整体返回 1 并列出失败节点 |

这些用例只驱动现有 `scripts/rolling_upgrade.py`，没有修改脚本行为；发现的行为均符合
“失败不静默、已切换节点尽量回滚”的既有约定。

## 2. 发布物校验脚本

新增 `scripts/verify_artifact.py`，默认在 `dist/` 查找
`platoon-<pyproject 版本>.tar.gz`，也可用 `--artifact` 指定。检查项：

1. **完整性**：gzip/tar 可完整读取（读取全部成员触发 CRC 校验），空归档失败；
2. **路径安全**：拒绝绝对路径、Windows 盘符、`..` 成员与符号链接等非普通文件；
3. **布局**：只有一个顶层目录，且必须等于 `platoon-<version>`，不允许散落文件；
4. **版本一致性**：文件名、`PKG-INFO`（`Name` / `Version`）、归档内 `pyproject.toml`、
   `src/platoon/__init__.py::__version__` 四处一致；
5. **可选校验和**：`--sha256 <hex>` 与产物实际 SHA-256 比较。

退出码：`0` 通过、`1` 校验失败、`2` 找不到产物（用法错误）。`--json` 输出
`ok / version / artifact / sha256 / files / checks`。

### 用例

`tests/release/test_release_artifact.py` 共 12 条：合法 sdist 通过并回报 SHA-256、
产物缺失、gzip 损坏、三类归档内版本不一致（`PKG-INFO` / `pyproject.toml` /
`__version__`）、文件名版本不符、顶层目录不符、多个顶层条目、`..` 路径成员、
`--sha256` 匹配与不匹配、默认 `dist` 查找失败提示。

本轮还把 `artifact` 步骤接入 `scripts/rehearse_release.py` 的 standard / full 计划，
位置在 `build` 之后、`wheel` 之前，并新增 1 条断言计划顺序与命令的用例；发布演练会
自动校验刚构建的 sdist，再进入干净 venv 安装。

### 真实产物验证

```bash
python -m build --sdist --outdir /tmp/p56-dist
PYTHONPATH=src python scripts/verify_artifact.py --dist /tmp/p56-dist --json
# ok=true, version=1.1.0, files=262,
# sha256=a546e3c8de8ffba877ccd65f06ef7ff1356190231c8b6e0c8de11852a410144e
```

## 3. CHANGELOG 核对

`origin/main` 上最近三次已合入迭代与本轮记录：

| 迭代 | CHANGELOG 条目 | 验收链接 |
| --- | --- | --- |
| P52 回放稳定性扩展 | 已有（修复） | `docs/acceptance/p52-stability-iter.md` |
| P54 CLI 最大模块拆分 | 已有（变更） | `docs/acceptance/p54-refactor-iter.md` |
| P55 性能基准 3×5 复跑 | 已有（变更） | `docs/acceptance/p55-bench-refresh.md` |
| P56 发布运维补齐 | 本轮新增（新增） | `docs/acceptance/p56-release-ops.md` |

说明：P53 的 Android 预检与 E2E 回归属于 `medivhc/tun-cake` 仓库，未合入本仓库 `main`，
因此不在本仓库 CHANGELOG 中记录。测试计数已同步为 `558 passed, 4 skipped`。

## 4. 文档与发布清单

- `docs/RELEASE.md` 第 4 节改为“发布物校验与干净环境安装验证”，加入 4.1 sdist 校验命令、
  检查项与退出码；第 8 节发布前清单新增 `verify_artifact.py` 一项。
- `README.md`、`docs/USER-GUIDE.md`、`docs/ROADMAP.md` 同步测试计数与 P56 记录。

## 5. 验证

```bash
PLATOON_PENDING=xfail PYTHONPATH=src pytest tests -q
# 558 passed, 4 skipped

ruff check .
ruff format --check .
mypy
python tools/check_trace.py
python tools/check_version.py
python tools/check_docs.py --verify-count
python tools/check_cli_examples.py
```

跳过项为 3 条 Windows/PowerShell 专用用例与 1 条 `platoon.api` 自检。
