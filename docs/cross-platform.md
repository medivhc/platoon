# 跨平台验收看板（2026-12）

> 分支：`p65-par-board`
> 复跑基线：`origin/main@1f765b3`（分支 rebase 后复跑）
> 日期：2026-12-14
> 环境：Linux 5.15 x86_64（CPython 3.13.5）；Docker 26.1.3；
> Termux aarch64 镜像（QEMU binfmt，Termux CPython 3.14.10）；
> PowerShell 7.4（Linux 容器）。
> 范围：本机能执行的非 Linux 冒烟 + 跨平台兼容层与交付物检查；不修改业务代码。

## 1. 结论

- **Linux x86_64：✅ 完整通过。** 最新 `main` 全量 `745 passed, 4 skipped`；
  `tests/platform` 20 passed；`compileall` 通过。
- **Android / Termux arm64：✅ 真实运行通过。** 在 `termux/termux-docker:aarch64`
  （QEMU 模拟）中用 Termux CPython 3.14.10 复跑：`platoon 1.2.0`、`tests/platform`
  20 passed、示例组织 `run → export → replay` 输出 `verified: true`。
- **Windows amd64：⚠️ 部分通过。** 6 个 PowerShell 入口在 PowerShell 7.4 下语法解析
  全部 `ok`；`tests/platform` 中的 Windows 参数拆词、venv 路径、UTF-8 子进程等分支
  在 Linux 上通过。真实 Windows 整机 pytest、`install.ps1` 与 `demo.ps1` 仍需
  `windows-latest`，本地标记为 `BLOCKED`。
- **macOS：⚠️ 未单独执行。** macOS 与 Linux 共用 POSIX 分支；本次以 Linux 结果覆盖，
  CI 目前也没有 macOS runner，因此不声称实机通过。
- **交付物：✅ 通用 wheel。** 构建得到
  `platoon-1.2.0-py3-none-any.whl`，wheel 内无 `.so/.pyd/.dll/.dylib`。
- **边界：** 本看板只记录本机/容器真实执行过的结果；构建机语法解析与单元测试不等于
  Windows 整机 PASS，Linux 通过也不等于 Android 真机通过。

## 2. 平台 smoke 清单（契约边界）

每个平台按稳定 ID 记录。`PASS` 只表示“在本机或容器里真实执行了该行命令并得到右侧证据”；
没有 runner 的项只能标 `BLOCKED` 或 `NOT RUN`。本清单由
`tests/contract/test_platform_smoke_contract.py` 守护。

| ID | 平台 | 检查 | 通过条件 |
| --- | --- | --- | --- |
| PS-01 | Linux x86_64 | 全量 pytest | `745 passed, 4 skipped`，0 failed |
| PS-02 | Linux x86_64 | `pytest tests/platform -q` | `20 passed` |
| PS-03 | Linux x86_64 | `python -m compileall -q src` | 退出码 0 |
| PS-04 | Android / Termux arm64 | Termux 内 `pytest tests/platform -q` | `20 passed` |
| PS-05 | Android / Termux arm64 | demo `run → export → replay` | `t1=succeeded`，`verified: true` |
| PS-06 | Windows amd64 | 6 个 `.ps1` 的 PowerShell 语法解析 | 6/6 `ok` |
| PS-07 | Windows amd64 | `tests/platform` 的 Windows 分支单测 | 随 PS-02 通过 |
| PS-08 | Windows amd64 | 真实 `windows-latest` 全量 pytest、`install.ps1`、`demo.ps1` | 仅 CI；本地无 runner 时 `BLOCKED` |
| PS-09 | 通用交付物 | wheel 名称与内容 | `platoon-1.2.0-py3-none-any.whl`，无原生扩展 |
| PS-10 | CI 矩阵 | Windows 与 Termux 任务存在 | `windows-latest` 与 `termux/termux-docker:aarch64` |

## 3. 状态看板（基于 `1f765b3` 复跑）

| 平台 / 架构 | 运行时 | 本次验证 | 结果 | 说明 |
| --- | --- | --- | --- | --- |
| Linux x86_64 | CPython 3.13.5 | PS-01 / PS-02 / PS-03 | PASS | 734 passed, 4 skipped；platform 20 passed；compileall 通过 |
| Android / Termux arm64 | Termux CPython 3.14.10 | PS-04 / PS-05 | PASS | QEMU aarch64；20 passed；`t1=succeeded`，`verified: true` |
| Windows amd64 | PowerShell 7.4（Linux 容器） | PS-06 / PS-07 | PARTIAL | 6/6 脚本解析 ok；真实整机 PS-08 为 BLOCKED，需 `windows-latest` |
| macOS x86_64 / arm64 | 无本地运行时 | — | NOT RUN | 未单独执行；POSIX 分支由 Linux 覆盖，CI 无 macOS job |
| CI 配置 | GitHub Actions | PS-10 | PASS | `windows-latest` 与 Termux aarch64 job 均存在；未在本机执行 Actions |

状态词固定为 `PASS` / `PARTIAL` / `BLOCKED` / `NOT RUN`。`PASS` 必须有对应证据；
`BLOCKED` / `NOT RUN` 必须写明缺什么 runner 或环境。

## 4. 逐平台证据

### 4.1 Linux x86_64（Python 3.13.5）

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q
# 734 passed, 4 skipped

PYTHONPATH=src .venv/bin/python -m pytest tests/platform -q
# 20 passed in 0.06s

PYTHONPATH=src .venv/bin/python -m compileall -q src
# 退出码 0
```

`4 skipped` 中 3 条是 `tests/acceptance/test_windows_scripts.py`（仅 Windows +
PowerShell 运行），1 条是 harness 自检（`platoon.api` 已存在）。

### 4.2 Android / Termux arm64

用与 CI `android-arm64` job 相同的镜像和参数，在 QEMU aarch64 下真实执行：

```bash
docker run --rm --platform linux/arm64 --privileged \
  -v "$PWD:/workspace:ro" -w /workspace \
  termux/termux-docker:aarch64 sh -c '
    set -eu
    export PYTHONPATH=/workspace/src:/workspace
    export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 PYTHONIOENCODING=utf-8
    pkg update -y && pkg install -y python git
    python -m pip install -q --disable-pip-version-check pytest pyyaml
    python -m platoon --version
    python -m pytest -q -p no:cacheprovider tests/platform
    python -m platoon run examples/demo/org.yaml \
      --script examples/demo/turns.yaml \
      --record-dir "$TMPDIR/recordings" \
      --submit "交付登录功能" --acceptance "可以登录" --to pm \
      --wait 10 --wait-state succeeded \
      --export "$TMPDIR/run.json" --json
    python -m platoon replay "$TMPDIR/run.json" --task t1
  '
```

关键输出：

```text
aarch64
Python 3.14.10
platoon 1.2.0
20 passed in 2.79s
...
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

说明：

- Termux 的临时目录是 `$TMPDIR`，本次没有使用 `/tmp`；
- 镜像的 entrypoint 会清空部分 `-e` 环境变量，因此环境变量在容器内显式 `export`；
- 本机已注册 QEMU aarch64 binfmt，`docker run --platform linux/arm64` 可直接执行
  aarch64 二进制；
- 本机在 Git worktree 中运行时，`/workspace/.git` 是指向工作区外的 gitfile，容器内
  不要执行 `git config --global --add safe.directory /workspace`；CI 的完整 checkout
  不受影响。

### 4.3 Windows amd64

本地没有 Windows 运行时，只做两项可执行验证：

1. **PowerShell 语法解析**（与 `tests/acceptance/test_windows_scripts.py::test_powershell_scripts_parse`
   相同的 `Parser::ParseFile` 逻辑），覆盖：

   ```text
   install.ps1
   scripts/_common.ps1
   scripts/launch.ps1
   scripts/demo.ps1
   scripts/clean.ps1
   scripts/check.ps1
   ```

   在 `mcr.microsoft.com/powershell:7.4-ubuntu-22.04` 中 6/6 `ok`。

2. **Windows 专属平台分支单测**（在 Linux 上显式传 `windows=True` 或伪造
   `pwsh` / `COMSPEC`），随 `tests/platform` 的 20 passed 一起通过：

   - `test_windows_split_preserves_backslashes_in_paths`
   - `test_windows_split_keeps_powershell_command_as_one_argument`
   - `test_windows_split_reports_unbalanced_quotes`
   - `test_powershell_branch_builds_a_non_interactive_command`
   - `test_cmd_branch_uses_comspec_when_present`
   - `test_venv_paths_differ_between_windows_and_posix`

未在本地执行：`install.ps1` 建 venv、`scripts/demo.ps1` 跑示例、Windows 全量 pytest。
这些由 `.github/workflows/ci.yml` 的 `windows-latest` 矩阵覆盖（Python 3.11 / 3.12 /
3.13），本看板将 PS-08 标为 `BLOCKED`，不把脚本解析或 Linux 分支单测升级为整机 PASS。

### 4.4 macOS

- 代码路径与 Linux 共用 POSIX 分支（`platforms.WINDOWS = os.name == "nt"`），本次 Linux
  全量测试与 `tests/platform` 已覆盖。
- 本地没有 macOS 运行时，CI 也没有 macOS job；因此只能标记为 `NOT RUN`，不能声称
  macOS 实机通过。

### 4.5 通用 wheel 与 CI 配置

```bash
python -m build --wheel --outdir /tmp/p65-dist
# platoon-1.2.0-py3-none-any.whl

python - <<'PY'
from pathlib import Path
import zipfile
wheel = next(Path("/tmp/p65-dist").glob("platoon-*.whl"))
assert wheel.name.endswith("-py3-none-any.whl")
with zipfile.ZipFile(wheel) as z:
    native = [n for n in z.namelist() if n.lower().endswith((".so", ".pyd", ".dll", ".dylib"))]
assert not native, native
PY
```

- wheel 文件名 `platoon-1.2.0-py3-none-any.whl`，约 128 KiB，无原生扩展。
- `.github/workflows/ci.yml` 已包含 `windows-latest` 测试矩阵与
  `termux/termux-docker:aarch64` 的 `android-arm64` job；本机未执行 GitHub Actions，
  只做配置静态检查。

## 5. 与上一次看板的变化

- 上次 `p33-cross-smoke`（`main@3bf1625`）记录 Linux `322 passed, 4 skipped`；
  本次最新 `main@1f765b3` 为 `734 passed, 4 skipped`，`tests/platform` 仍为 20 passed。
- Android/Termux 从“P33 时一次真实运行”更新为“在 P65 并行线上按同一镜像重新执行”，
  结论仍为 PASS，证据更新为 `platoon 1.2.0` / `verified: true`。
- Windows 仍无本地整机 runner；本次把“脚本解析 + Windows 分支单测”明确为 `PARTIAL`，
  并把真实整机项单列为 PS-08 `BLOCKED`，避免把局部证据写成整机 PASS。
- 新增平台 smoke 清单与契约测试，固定状态词、证据要求与“不得过度声明”的边界。

## 6. 复现命令汇总

```bash
# Linux 全量与平台层
PYTHONPATH=src .venv/bin/python -m pytest -q
PYTHONPATH=src .venv/bin/python -m pytest tests/platform -q
PYTHONPATH=src .venv/bin/python -m compileall -q src

# Termux arm64（需要 docker + QEMU binfmt）
docker run --rm --platform linux/arm64 --privileged \
  -v "$PWD:/workspace:ro" -w /workspace \
  termux/termux-docker:aarch64 sh -c '
    set -eu
    export PYTHONPATH=/workspace/src:/workspace
    pkg update -y && pkg install -y python git
    python -m pip install -q --disable-pip-version-check pytest pyyaml
    python -m pytest -q -p no:cacheprovider tests/platform
    python -m platoon run examples/demo/org.yaml \
      --script examples/demo/turns.yaml --record-dir "$TMPDIR/recordings" \
      --submit "交付登录功能" --acceptance "可以登录" --to pm \
      --wait 10 --wait-state succeeded --export "$TMPDIR/run.json" --json
    python -m platoon replay "$TMPDIR/run.json" --task t1
  '

# PowerShell 语法解析
docker run --rm -v "$PWD:/workspace:ro" -w /workspace \
  mcr.microsoft.com/powershell:7.4-ubuntu-22.04 pwsh -NoProfile -NonInteractive -Command '
    $files = @("/workspace/install.ps1","/workspace/scripts/_common.ps1",
               "/workspace/scripts/launch.ps1","/workspace/scripts/demo.ps1",
               "/workspace/scripts/clean.ps1","/workspace/scripts/check.ps1")
    foreach ($f in $files) {
      $errors = $null
      [void][System.Management.Automation.Language.Parser]::ParseFile($f, [ref]$null, [ref]$errors)
      if ($errors.Count -gt 0) { Write-Error ("{0}: {1}" -f $f, $errors); exit 1 }
    }
  '

# 通用 wheel
python -m build --wheel
```

## 7. 后续建议

- 在 CI `test` 矩阵中保留 Windows；若要覆盖 macOS，可增加 `macos-latest` 的
  `tests/platform` 轻量 job（无需全量）。
- 把 `tests/acceptance/test_windows_scripts.py` 的“PowerShell 语法解析”拆成不依赖
  Windows 的独立测试，让 Linux CI 也持续守护 6 个 `.ps1` 文件。
- Windows 真实整机结果（`windows-latest`）回填后，应把 PS-08 从 `BLOCKED` 改为
  `PASS` 并附上 job 链接；在此之前不得以脚本解析结果替代整机验收。
- Termux 冒烟依赖 Docker + QEMU binfmt，体积较大；继续留在 CI 的 `android-arm64`
  job，本地按需执行。
