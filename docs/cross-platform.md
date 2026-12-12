# 跨平台冒烟（2026-12）

> 分支：`p33-cross-smoke`（基线 `main@3bf1625`）
> 日期：2026-12-13
> 环境：Linux x86_64（Python 3.13.5 / 3.11.13 / 3.12.11）；Docker 26.1.3；
> Termux aarch64 镜像（QEMU binfmt）；PowerShell 7.4（Linux 容器）。
> 范围：本机能执行的非 Linux 冒烟 + 跨平台兼容层与交付物检查；不修改业务代码。

## 1. 结论

- **Linux x86_64：✅ 完整通过。** 全量 `322 passed, 4 skipped`；`tests/platform`
  20 passed；Python 3.11 / 3.12 / 3.13 均可字节编译。
- **Android / Termux arm64：✅ 真实运行通过。** 在 `termux/termux-docker:aarch64`
  （QEMU 模拟）中安装 Python 3.14.10，`tests/platform` 20 passed，示例组织
  `run → export → replay` 输出 `verified: true`。
- **Windows amd64：⚠️ 脚本与平台分支已验证，整机测试仍需 CI。** 6 个
  PowerShell 入口在 PowerShell 7.4 下语法解析全部通过；Windows 专属参数拆词、
  venv 路径、只读文件清理等分支由 `tests/platform` 覆盖并通过。真实 Windows
  全量测试由 CI 的 `windows-latest` 矩阵执行，本地无 Windows 运行时。
- **macOS：⚠️ 未单独执行。** macOS 与 Linux 共用 POSIX 分支；本次以 Linux 结果
  覆盖，CI 目前也没有 macOS runner。
- **交付物：✅ 通用 wheel。** 构建得到
  `platoon-1.0.0-py3-none-any.whl`，wheel 内无 `.so/.pyd/.dll/.dylib`；在全新
  Python 3.12 venv 中安装后可运行 `platoon --version` 与 `platoon validate`。

## 2. 状态表

| 平台 / 架构 | 运行时 | 本次验证 | 结果 | 说明 |
| --- | --- | --- | --- | --- |
| Linux x86_64 | CPython 3.13.5 | 全量 pytest、`tests/platform`、`compileall`、wheel | ✅ | 322 passed / 4 skipped；平台测试 20 passed |
| Linux x86_64 | CPython 3.11.13 | `tests/platform`、`compileall` | ✅ | 20 passed；源码可字节编译 |
| Linux x86_64 | CPython 3.12.11 | `tests/platform`、`compileall`、wheel 安装 | ✅ | 20 passed；wheel 安装后 CLI 可用 |
| Android / Termux arm64 | Termux CPython 3.14.10 | `tests/platform`、demo `run`/`export`/`replay` | ✅ | QEMU aarch64；`verified: true` |
| Windows amd64 | PowerShell 7.4（Linux 解析器） | 6 个 `.ps1` 语法解析、Windows 分支单测 | ⚠️ | 整机全量测试需 `windows-latest` |
| macOS x86_64 / arm64 | 无本地运行时 | POSIX 分支由 Linux 覆盖 | ⚠️ | 未单独执行；CI 暂无 macOS job |

“≥3 类事件”等 tracekit 相关内容不在本任务范围；本表只覆盖跨平台能力与交付物。

## 3. 逐平台证据

### 3.1 Linux x86_64（Python 3.11 / 3.12 / 3.13）

```bash
# 全量（当前分支基线）
PLATOON_PENDING=xfail .venv/bin/python -m pytest tests/ -q
# 322 passed, 4 skipped

# 跨平台兼容层与文档守护
PLATOON_PENDING=xfail .venv/bin/python -m pytest tests/platform -q
# 20 passed

# Python 3.11 / 3.12 的同一组测试
PYTHONPATH=src:. /tmp/w81-venv311/bin/python -m pytest tests/platform -q   # 20 passed
PYTHONPATH=src:. /tmp/w81-venv312/bin/python -m pytest tests/platform -q   # 20 passed

# 三个解释器都能字节编译源码
for py in .venv/bin/python /tmp/w81-venv311/bin/python /tmp/w81-venv312/bin/python; do
  "$py" -m compileall -q src
done
```

`4 skipped` 中 3 条是 `tests/acceptance/test_windows_scripts.py`（仅 Windows +
PowerShell 运行），1 条是 harness 自检（`platoon.api` 已存在）。

wheel 检查：

```bash
.venv/bin/python -m build --wheel
# Successfully built platoon-1.0.0-py3-none-any.whl

python - <<'PY'
import zipfile
from pathlib import Path
wheel = next(Path("dist").glob("platoon-*.whl"))
assert wheel.name.endswith("-py3-none-any.whl")
with zipfile.ZipFile(wheel) as z:
    native = [n for n in z.namelist() if n.lower().endswith((".so", ".pyd", ".dll", ".dylib"))]
assert not native, native
PY

# 全新 venv 安装（Python 3.12）
python -m venv /tmp/p33-wheel312
/tmp/p33-wheel312/bin/pip install dist/platoon-1.0.0-py3-none-any.whl
/tmp/p33-wheel312/bin/platoon --version        # platoon 1.0.0
/tmp/p33-wheel312/bin/platoon validate examples/demo/org.yaml --json
```

### 3.2 Android / Termux arm64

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
platoon 1.0.0
20 passed
...
org: demo
verified: true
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
- 本机首次运行需要 QEMU binfmt（`tonistiigi/binfmt --install arm64`），之后
  `docker run --platform linux/arm64` 才能执行 aarch64 二进制。

### 3.3 Windows amd64

本地没有 Windows 运行时，做了两项可执行验证：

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

   在 `mcr.microsoft.com/powershell:7.4-ubuntu-22.04` 中全部 `ok`。

2. **Windows 专属平台分支单测**（在 Linux 上显式传 `windows=True` 或伪造
   `pwsh` / `COMSPEC`）：

   - `test_windows_split_preserves_backslashes_in_paths`
   - `test_windows_split_keeps_powershell_command_as_one_argument`
   - `test_windows_split_reports_unbalanced_quotes`
   - `test_powershell_branch_builds_a_non_interactive_command`
   - `test_cmd_branch_uses_comspec_when_present`
   - `test_venv_paths_differ_between_windows_and_posix`

   均随 `tests/platform` 的 20 passed 一起通过。

未在本地执行：`install.ps1` 建 venv、`scripts/demo.ps1` 跑示例、Windows 全量
pytest。这些由 `.github/workflows/ci.yml` 的 `windows-latest` 矩阵覆盖
（Python 3.11 / 3.12 / 3.13）。

### 3.4 macOS

- 代码路径与 Linux 共用 POSIX 分支（`platforms.WINDOWS = os.name == "nt"`），
  本次 Linux 全量测试与 `tests/platform` 已覆盖。
- 本地没有 macOS 运行时，CI 也没有 macOS job；因此本次只能标记为
  “未单独执行”，不能声称 macOS 实机通过。

## 4. 关于 “build tag”

Platoon 是纯 Python 项目，没有 Go 式 build tag。等价的平台选择与验证手段是：

- 运行时分支：`os.name`、`sys.platform`、`platforms.is_android()`；
- 测试标记：`skipif` / 显式 `windows=True` 参数（`tests/platform`）；
- 交付物：一个 `py3-none-any` wheel，不按平台拆分二进制。

因此“能用构建标签验证的都跑”在本项目中落为：在 Linux 上跑 Windows / Android
分支单测、在 Termux arm64 上跑真实解释器、在 Linux PowerShell 中解析全部
Windows 脚本；真实 Windows 与 macOS 仍需要对应 runner。

## 5. 复现命令汇总

```bash
# Linux 全量与平台层
PLATOON_PENDING=xfail .venv/bin/python -m pytest tests/ -q
PLATOON_PENDING=xfail .venv/bin/python -m pytest tests/platform -q

# 多解释器字节编译
for py in .venv/bin/python /tmp/w81-venv311/bin/python /tmp/w81-venv312/bin/python; do
  "$py" -m compileall -q src
done

# wheel
.venv/bin/python -m build --wheel
python - <<'PY'
from pathlib import Path
import zipfile
wheel = next(Path("dist").glob("platoon-*.whl"))
assert wheel.name.endswith("-py3-none-any.whl")
with zipfile.ZipFile(wheel) as z:
    assert not [n for n in z.namelist() if n.lower().endswith((".so", ".pyd", ".dll", ".dylib"))]
PY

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
```

## 6. 后续建议

- 在 CI `test` 矩阵中保留 Windows；若要覆盖 macOS，可增加
  `macos-latest` 的 `tests/platform` 轻量 job（无需全量）。
- `tests/acceptance/test_windows_scripts.py` 目前只在 `os.name == "nt"` 时运行；
  可把“PowerShell 语法解析”拆成不依赖 Windows 的独立测试，让 Linux CI 也持续
  守护 6 个 `.ps1` 文件。
- Termux 冒烟依赖 Docker + QEMU binfmt，体积较大；建议继续留在 CI 的
  `android-arm64` job，本地按需执行。
