# W-40 / P83 跨平台矩阵补齐验收记录

- 分支：`p83-xplat-macos`
- 基线：`origin/main@b396c6a`
- 日期：2026-12-19
- 环境：Linux 5.15 x86_64（CPython 3.13.5）；Docker 26.1.3；
  Termux aarch64 镜像（QEMU binfmt，Termux CPython 3.14.10）
- 结论：**通过（本地边界不变）**。Linux 与 Android/Termux 重跑通过；macOS 进入 CI 测试
  矩阵并获得跨平台分支单测覆盖，但本地无 macOS runner，看板仍标 `NOT RUN`；Windows
  真实整机仍需 `windows-latest`，保持 `PARTIAL` / PS-08 `BLOCKED`。

## 1. 交付范围

| 关注点 | 交付 |
| --- | --- |
| CI 矩阵 | `.github/workflows/ci.yml` 的 `test` 任务加入 `macos-latest`（Python 3.11/3.12/3.13） |
| 平台兼容层测试 | `tests/platform/test_platform_compat.py` 新增 `platform_name()` 的 windows/macos/linux/android 分支断言与 macOS POSIX `bin` + `bash` 分支断言 |
| PowerShell 跨平台守护 | 新增 `tests/platform/test_powershell_syntax.py`：任何带 `pwsh` / `powershell` 的机器解析 6 个入口 `.ps1`，无 PowerShell 时跳过；Windows 整机行为仍由 `tests/acceptance/test_windows_scripts.py` 覆盖 |
| 看板与契约 | `docs/cross-platform.md` 刷新到 `b396c6a` 基线并新增 PS-11（macOS / `macos-latest`）；`tests/contract/test_platform_smoke_contract.py` 扩展为 PS-01 ～ PS-11 与 macOS 边界 |
| 文档 | `docs/PLATFORMS.md` 同步 macOS CI 与计数；README / USER-GUIDE / ROADMAP / CHANGELOG 同步当前基线与入口 |
| 测试工具回归修复 | 修复 P70 测试工具重构遗留的 `free_port` 共享、`run_cli` 参数、`threading` / `wait_for_approval` 导入与 `record_dir` 缺失，使全量套件可收集并全绿 |

## 2. 本地验证结果

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q
# 811 passed, 5 skipped

PYTHONPATH=src .venv/bin/python -m pytest tests/platform -q
# 22 passed, 1 skipped

PYTHONPATH=src .venv/bin/python -m compileall -q src
# 退出码 0

.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy
.venv/bin/python tools/check_version.py
.venv/bin/python tools/check_trace.py
.venv/bin/python tools/check_docs.py --verify-count
```

`5 skipped`：3 条 Windows 专用脚本用例、1 条 harness 自检（`platoon.api` 已存在）、
1 条 `test_powershell_syntax.py`（本机没有 `pwsh` / `powershell`）。

## 3. Android / Termux arm64 重跑

在 `termux/termux-docker:aarch64`（QEMU）中复跑 `tests/platform` 与示例组织
`run → export → replay`：`platoon 1.2.1`、`tests/platform` `22 passed, 1 skipped`、
`t1=succeeded`、`verified: true`。复现命令见
[`docs/cross-platform.md`](../cross-platform.md) 第 6 节。

## 4. 边界与后续

- 本地没有 macOS 运行时与 Windows 整机：macOS 在看板保持 `NOT RUN`，Windows 保持
  `PARTIAL` 且 PS-08 为 `BLOCKED`；不把语法解析或 Linux 分支单测升级为整机 PASS。
- `macos-latest` 与 `windows-latest` 的真实 job 结果需在 Actions 首次运行后回填看板并附
  job 链接。
- PowerShell 容器语法解析 6/6 `ok` 的证据沿用 `docs/cross-platform.md` 第 4.3 节记录。
