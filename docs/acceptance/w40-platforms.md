# W-40 跨平台支持验收记录

> 验收日期：2026-12-12
> 分支：`w40-cross`（基线 `main@971ab21`）
> 环境：Linux x86_64，Python 3.13.5（仓库内 `.venv`）

## 1. 交付范围

| 关注点 | 交付 |
| --- | --- |
| 平台兼容层 | `src/platoon/platforms.py`：平台名、命令拆词、shell 选择、venv 路径、UTF-8 子进程环境、只读文件清理 |
| 工作区 shell 分支 | `workspace.shell`（`auto`/`direct`/`sh`/`bash`/`powershell`/`pwsh`/`cmd`），经 `validate_spec` 校验 |
| Windows 单命令脚本 | `install.ps1`、`scripts/_common.ps1`、`launch.ps1`、`demo.ps1`、`clean.ps1`、`check.ps1` |
| POSIX 脚本适配 | `install.sh` / `scripts/_common.sh` 兼容 Termux 与 Git Bash 的 venv 路径（`bin` / `Scripts`） |
| 文档 | `docs/PLATFORMS.md`：安装、限制、与 Linux 的差异；README / 安装教程 / DESIGN / FEATURES / CHANGELOG 同步 |
| CI | `.github/workflows/ci.yml`：`windows-latest` 测试矩阵 + QEMU 下的 Termux `aarch64` 任务 + 通用 wheel 校验 |
| 测试 | `tests/platform/`：兼容层、工作区 shell 声明、文档/CI/纯 Python 产物守护；Windows/PowerShell 脚本用例 |

## 2. 本地验证命令与结果

```bash
.venv/bin/ruff check .                 # All checks passed!
.venv/bin/ruff format --check .        # 160 files already formatted
.venv/bin/mypy                         # Success: no issues found in 39 source files
.venv/bin/python -m pytest -q          # 239 passed, 4 skipped
.venv/bin/python tools/check_trace.py  # MVP 44/44
.venv/bin/python -m compileall -q src  # OK
```

4 个 skip 全部有明确原因：

- `tests/acceptance/test_windows_scripts.py` ×3：只在 Windows + PowerShell 环境运行，
  Linux 由 `tests/acceptance/test_user_journey.py` 覆盖；
- `tests/harness_selftest/test_harness.py`：`platoon.api` 已存在时的既有设计性跳过。

## 3. 平台矩阵在 CI 中如何验证

| 任务 | Runner | 执行的命令 |
| --- | --- | --- |
| `test` | `ubuntu-latest` / `windows-latest`，Python 3.11/3.12/3.13 | `pytest -rx --junitxml=report.xml` + `tools/check_trace.py` |
| `android-arm64` | `ubuntu-latest` + `docker/setup-qemu-action` + `termux/termux-docker:aarch64` | `tests/platform` + `platoon run` 示例 + `platoon replay` |
| `package` | `ubuntu-latest` | 构建并校验 `platoon-*-py3-none-any.whl`，确认零原生扩展 |

Windows 与 Android/Termux 无法在本机（Linux）真实执行，因此本次交付的边界是：Linux 全量
测试通过、跨平台逻辑有单元测试覆盖，Windows/Android 行为由上述 CI 任务把关。CI 结果以
工作流运行为准。

## 4. 已知边界

- 滚动升级脚本依赖符号链接与 `/bin/sh`，只在 Linux/macOS 提供；Windows/Termux 通过重新安装升级。
- Windows 的 `SIGTERM` 不可捕获，优雅退出使用 Ctrl+C / Ctrl+Break。
- Android/Termux 定位为轻量 worker：不做后台常驻与系统级服务管理，端口使用 1024 以上。

详见 [`docs/PLATFORMS.md`](../PLATFORMS.md)。
