# P65 并行平台验收看板：Windows / Android（`p65-par-board`）

- 分支：`p65-par-board`
- 基线：`origin/main@1f765b3`（分支 rebase 后复跑）
- 日期：2026-12-14
- 环境：Linux 5.15 x86_64（CPython 3.13.5）；Docker 26.1.3；
  Termux aarch64 镜像（QEMU binfmt；Termux CPython 3.14.10）；
  PowerShell 7.4（Linux 容器）
- 结论：**通过（带边界）**。Linux 与 Android/Termux 完成真实验证；Windows 只完成
  脚本解析与分支单测，真实整机保持 `BLOCKED`；macOS `NOT RUN`。

## 1. 范围与方法

本轮只刷新平台验收看板，不修改平台实现、任务状态机、发布脚本或数据面：

1. 在最新 `main` 上复跑 Linux 全量测试、`tests/platform` 与字节编译；
2. 用与 CI 相同的 Termux aarch64 镜像复跑平台测试和 demo `run → export → replay`；
3. 用 PowerShell 7.4 容器解析 6 个 Windows 入口脚本，并保留 Windows 分支单测结果；
4. 把结果写入 [`docs/cross-platform.md`](../cross-platform.md) 的 PS-01 ～ PS-10 清单与状态看板；
5. 新增契约测试固定清单 ID、状态词、证据要求与“无 runner 不得标 PASS”的边界。

## 2. 平台 smoke 清单

| ID | 平台 | 本次结果 | 证据 |
| --- | --- | --- | --- |
| PS-01 | Linux x86_64 | PASS | `734 passed, 4 skipped` |
| PS-02 | Linux x86_64 | PASS | `tests/platform` `20 passed` |
| PS-03 | Linux x86_64 | PASS | `compileall` 退出码 0 |
| PS-04 | Android/Termux arm64 | PASS | Termux CPython 3.14.10，`20 passed` |
| PS-05 | Android/Termux arm64 | PASS | `t1=succeeded`，`verified: true` |
| PS-06 | Windows amd64 | PASS（仅语法） | 6/6 `.ps1` 解析 `ok` |
| PS-07 | Windows amd64 | PASS（Linux 分支单测） | 随 `tests/platform` 20 passed |
| PS-08 | Windows amd64 | BLOCKED | 无 Windows 运行时；需 `windows-latest` 全量 pytest / `install.ps1` / `demo.ps1` |
| PS-09 | 通用 wheel | PASS | `platoon-1.2.0-py3-none-any.whl`，无原生扩展 |
| PS-10 | CI 配置 | PASS（静态） | `windows-latest` 与 `termux/termux-docker:aarch64` 均存在 |

## 3. 逐平台证据

### 3.1 Linux

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q
# 734 passed, 4 skipped

PYTHONPATH=src .venv/bin/python -m pytest tests/platform -q
# 20 passed in 0.06s

PYTHONPATH=src .venv/bin/python -m compileall -q src
# 退出码 0
```

### 3.2 Android / Termux arm64

在 `termux/termux-docker:aarch64`（QEMU aarch64）中执行，容器返回码 0：

```text
aarch64
Python 3.14.10
platoon 1.2.0
20 passed in 2.79s
org: demo
verified: true
model_calls: 10
message_count: 5
task_event_count: 11
human_action_count: 1
tasks:
  t1:
    state: succeeded
    children:
    - t2
    - t3
```

说明：worktree 的 `/workspace/.git` 是 gitfile，容器内不执行 `git config ... safe.directory`；
CI 的完整 checkout 不受影响。该本地 runbook 已写入看板第 4.2 节。

### 3.3 Windows amd64

- 在 `mcr.microsoft.com/powershell:7.4-ubuntu-22.04` 中解析
  `install.ps1`、`scripts/_common.ps1`、`launch.ps1`、`demo.ps1`、`clean.ps1`、`check.ps1`，
  6/6 `ok`。
- Windows 参数拆词、PowerShell / cmd 分支、venv 路径、UTF-8 子进程等单测随
  `tests/platform` 20 passed。
- **未执行**：真实 Windows 全量 pytest、`install.ps1` 建 venv、`scripts/demo.ps1`。
  PS-08 标 `BLOCKED`，不能把脚本解析或 Linux 分支单测升级为整机 PASS。

### 3.4 macOS

无本地运行时，CI 也没有 macOS job；POSIX 分支由 Linux 覆盖，但看板标 `NOT RUN`，不声称
macOS 实机通过。

### 3.5 通用 wheel 与 CI

```bash
python -m build --wheel --outdir /tmp/p65-dist
# platoon-1.2.0-py3-none-any.whl

python - <<'PY'
from pathlib import Path
import zipfile
wheel = next(Path("/tmp/p65-dist").glob("platoon-*.whl"))
assert wheel.name.endswith("-py3-none-any.whl")
with zipfile.ZipFile(wheel) as z:
    assert not [n for n in z.namelist() if n.lower().endswith((".so", ".pyd", ".dll", ".dylib"))]
PY
```

wheel 约 128 KiB，无原生扩展。CI 配置静态检查通过；本机未执行 GitHub Actions。

## 4. 契约测试

新增 `tests/contract/test_platform_smoke_contract.py`（8 条用例），固定：

- PS-01 ～ PS-10 清单 ID、平台、检查与通过条件必须存在且不重复；
- 状态词只能是 `PASS` / `PARTIAL` / `BLOCKED` / `NOT RUN`；
- Windows 无整机 runner 时不得标 `PASS`，PARTIAL 必须指向 PS-08 / BLOCKED；
- Android 标 `PASS` 必须同时有 `Termux`、`20 passed` 与 `verified: true` 证据；
- 看板必须引用 `origin/main@<sha>` 基线，Linux 计数不得高于 README 当前计数；
- `docs/PLATFORMS.md` 必须链接看板并保留“Windows 本地仅脚本解析”的边界。

负向用例分别删除清单项、制造重复 ID、把 Windows 改成 PASS、删除 Android 证据、
删除 main 基线、使用未知状态词，确认校验会拒绝这些过度声明。

## 5. 验证

- `pytest tests/contract/test_platform_smoke_contract.py -q`：8 passed；
- 全量 `pytest -q`：`734 passed, 4 skipped`；
- `ruff check .`、`ruff format --check .`、`mypy` 通过；
- `tools/check_trace.py`、`tools/check_docs.py --verify-count`、`tools/check_cli_examples.py`
  通过。

## 6. 边界

- 本看板记录的是本机/容器真实执行结果；Windows 整机与 macOS 仍未验证。
- Termux 结果来自 QEMU aarch64 模拟，不等同于 Android 真机或 CI 的最终结果；CI
  `android-arm64` job 仍以工作流运行为准。
- 平台 smoke 契约只守护文档与状态词，不替代真实 runner 上的安装、demo 与全量测试。
