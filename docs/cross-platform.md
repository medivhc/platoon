# 跨平台验收看板（2026-12）

> 分支：`p83-xplat-macos`
> 复跑基线：`origin/main@b396c6a`（P83 刷新）
> 日期：2026-12-19
> 环境：Linux 5.15 x86_64（CPython 3.13.5）；Docker 26.1.3；
> Termux aarch64 镜像（QEMU binfmt，Termux CPython 3.14.10）；
> PowerShell 7.4（Linux 容器）。
> 范围：本机能执行的非 Linux 冒烟 + 跨平台兼容层与交付物检查；不修改业务代码。
> 后续基线：P89 完成 I5 真实服务边界探针后当前全量计数为
> `846 passed, 6 skipped`（见 [README](../README.md)）；本页保留 P83 复跑证据原样。
> `843 passed, 6 skipped`（见 [README](../README.md)）；本页保留 P83 复跑证据原样。

## 1. 结论

- **Linux x86_64：✅ 完整通过。** 最新 `main` 全量 `811 passed, 5 skipped`；
  `tests/platform` 22 passed, 1 skipped；`compileall` 通过。
- **Android / Termux arm64：✅ 真实运行通过。** 在 `termux/termux-docker:aarch64`
  （QEMU 模拟）中用 Termux CPython 3.14.10 复跑：`platoon 1.2.1`、`tests/platform`
  22 passed, 1 skipped、示例组织 `run → export → replay` 输出 `verified: true`。
- **Windows amd64：⚠️ 部分通过。** 6 个 PowerShell 入口在 PowerShell 7.4 下语法解析
  全部 `ok`；`tests/platform` 中的 Windows 参数拆词、venv 路径、UTF-8 子进程等分支
  在 Linux 上通过。真实 Windows 整机 pytest、`install.ps1` 与 `demo.ps1` 仍需
  `windows-latest`，本地标记为 `BLOCKED`。
- **macOS：⚠️ CI 已接入，本地未单独执行。** `ci.yml` 的 `test` 矩阵已加入
  `macos-latest`；新增 `platform_name() == "macos"` 与 POSIX bash 分支单测，以及可在任意
  带 `pwsh` 环境运行的 PowerShell 语法解析用例。本地没有 macOS runner，看板仍标
  `NOT RUN`，不声称实机通过。
- **交付物：✅ 通用 wheel。** 构建得到
  `platoon-1.2.1-py3-none-any.whl`，wheel 内无 `.so/.pyd/.dll/.dylib`。
- **边界：** 本看板只记录本机/容器真实执行过的结果；构建机语法解析与单元测试不等于
  Windows 整机 PASS，Linux 通过也不等于 Android 真机通过。

## 2. 平台 smoke 清单（契约边界）

每个平台按稳定 ID 记录。`PASS` 只表示“在本机或容器里真实执行了该行命令并得到右侧证据”；
没有 runner 的项只能标 `BLOCKED` 或 `NOT RUN`。本清单由
`tests/contract/test_platform_smoke_contract.py` 守护。

| ID | 平台 | 检查 | 通过条件 |
| --- | --- | --- | --- |
| PS-01 | Linux x86_64 | 全量 pytest | `811 passed, 5 skipped`，0 failed |
| PS-02 | Linux x86_64 | `pytest tests/platform -q` | `22 passed, 1 skipped` |
| PS-03 | Linux x86_64 | `python -m compileall -q src` | 退出码 0 |
| PS-04 | Android / Termux arm64 | Termux 内 `pytest tests/platform -q` | `22 passed, 1 skipped` |
| PS-05 | Android / Termux arm64 | demo `run → export → replay` | `t1=succeeded`，`verified: true` |
| PS-06 | Windows amd64 | 6 个 `.ps1` 的 PowerShell 语法解析 | 6/6 `ok` |
| PS-07 | Windows amd64 | `tests/platform` 的 Windows 分支单测 | 随 PS-02 通过 |
| PS-08 | Windows amd64 | 真实 `windows-latest` 全量 pytest、`install.ps1`、`demo.ps1` | 仅 CI；本地无 runner 时 `BLOCKED` |
| PS-09 | 通用交付物 | wheel 名称与内容 | `platoon-1.2.1-py3-none-any.whl`，无原生扩展 |
| PS-10 | CI 矩阵 | Windows 与 Termux 任务存在 | `windows-latest` 与 `termux/termux-docker:aarch64` |
| PS-11 | macOS x86_64 / arm64 | CI `macos-latest` 的 `tests/platform` 与全量 pytest | 仅 `macos-latest`；本地无 runner 时 `NOT RUN` |

## 3. 状态看板（基于 `b396c6a` 复跑）

| 平台 / 架构 | 运行时 | 本次验证 | 结果 | 说明 |
| --- | --- | --- | --- | --- |
| Linux x86_64 | CPython 3.13.5 | PS-01 / PS-02 / PS-03 | PASS | 811 passed, 5 skipped；platform 22 passed, 1 skipped；compileall 通过 |
| Android / Termux arm64 | Termux CPython 3.14.10 | PS-04 / PS-05 | PASS | QEMU aarch64；22 passed, 1 skipped；`t1=succeeded`，`verified: true` |
| Windows amd64 | PowerShell 7.4（Linux 容器） | PS-06 / PS-07 | PARTIAL | 6/6 脚本解析 ok；真实整机 PS-08 为 BLOCKED，需 `windows-latest` |
| macOS x86_64 / arm64 | 无本地 runner；CI `macos-latest` | PS-11 | NOT RUN | CI 矩阵已加入 `macos-latest`；本地无 macOS runner，POSIX 分支由 Linux 覆盖 |
| CI 配置 | GitHub Actions | PS-10 / PS-11 | PASS | `windows-latest`、`macos-latest` 与 Termux aarch64 job 均存在；未在本机执行 Actions |

状态词固定为 `PASS` / `PARTIAL` / `BLOCKED` / `NOT RUN`。`PASS` 必须有对应证据；
`BLOCKED` / `NOT RUN` 必须写明缺什么 runner 或环境。

## 4. 逐平台证据

### 4.1 Linux x86_64（Python 3.13.5）

```bash
PYTHONPATH=src .venv/bin/python -m pytest -q
# 811 passed, 5 skipped

PYTHONPATH=src .venv/bin/python -m pytest tests/platform -q
# 22 passed, 1 skipped

PYTHONPATH=src .venv/bin/python -m compileall -q src
# 退出码 0
```

`5 skipped` 中 3 条是 `tests/acceptance/test_windows_scripts.py`（仅 Windows +
PowerShell 运行），1 条是 harness 自检（`platoon.api` 已存在），1 条是
`tests/platform/test_powershell_syntax.py`（本机没有 `pwsh` / `powershell` 时跳过）。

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
platoon 1.2.1
22 passed, 1 skipped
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
   `pwsh` / `COMSPEC`），随 `tests/platform` 的 22 passed 一起通过；其中
   `tests/platform/test_powershell_syntax.py` 在任意装有 `pwsh` / `powershell` 的
   平台运行，无 PowerShell 时跳过：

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

- 代码路径与 Linux 共用 POSIX 分支（`platforms.WINDOWS = os.name == "nt"`）；P83 新增
  `platform_name()` 的 `darwin → macos` 分支与 POSIX `bash` shell 分支单测，随
  `tests/platform` 一起通过。
- `.github/workflows/ci.yml` 的 `test` 矩阵已加入 `macos-latest`（Python 3.11 / 3.12 /
  3.13），覆盖真实 macOS 整机 pytest；本地没有 macOS runner，因此看板仍标
  `NOT RUN`，待 Actions 返回后再回填实机证据，不声称本地通过。

### 4.5 通用 wheel 与 CI 配置

```bash
python -m build --wheel --outdir /tmp/p65-dist
# platoon-1.2.1-py3-none-any.whl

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

- wheel 文件名 `platoon-1.2.1-py3-none-any.whl`，无原生扩展。
- `.github/workflows/ci.yml` 已包含 `ubuntu-latest` / `windows-latest` / `macos-latest`
  测试矩阵与 `termux/termux-docker:aarch64` 的 `android-arm64` job；本机未执行 GitHub
  Actions，只做配置静态检查。

## 5. 与上一次看板的变化

- 本次 `p83-xplat-macos` 基线为 `origin/main@b396c6a`：Linux 全量 `811 passed, 5 skipped`，
  `tests/platform` 22 passed, 1 skipped；Android/Termux 按同一镜像重新执行，结论为 PASS，
  证据更新为 `platoon 1.2.1` / `verified: true`。
- macOS 从“CI 无 job”推进为 `macos-latest` 进入 `test` 矩阵，并新增 PS-11 清单行；
  本地仍无 macOS runner，状态保持 `NOT RUN`。
- PowerShell 语法解析拆出为跨平台用例 `tests/platform/test_powershell_syntax.py`，
  Linux/macOS 只要装有 `pwsh` 即可持续守护 6 个 `.ps1` 文件。
- 历史记录：P65 看板曾基于 `main@1f765b3` 记录 Linux `734 passed, 4 skipped`、Windows
  `PARTIAL`（PS-08 `BLOCKED`）与 macOS `NOT RUN`。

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

- `macos-latest` 已加入 CI `test` 矩阵；Actions 首次运行后应把 PS-11 的本地 `NOT RUN`
  回填为实机结果并附 job 链接。
- Windows 真实整机结果（`windows-latest`）回填后，应把 PS-08 从 `BLOCKED` 改为
  `PASS` 并附上 job 链接；在此之前不得以脚本解析结果替代整机验收。
- Termux 冒烟依赖 Docker + QEMU binfmt，体积较大；继续留在 CI 的 `android-arm64`
  job，本地按需执行。
