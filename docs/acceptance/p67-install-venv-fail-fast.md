# P67 验收：安装前置探测与 venv fail-fast（issue #52）

- 分支：`main-dev`
- 基线：`origin/main@d36f106`（P65 API 验收已合入，`678 passed, 4 skipped`）
- 日期：2026-12-14
- 范围：`install.sh` 的 venv/ensurepip 前置探测、发行版错误提示、2 条回归测试与文档同步

## 1. 问题

Debian/Ubuntu 最小系统常把 `venv` / `ensurepip` 拆到独立的 `python3-venv` 包。缺少该包时，
原 `install.sh` 的 `python3 -m venv --without-pip` 失败会触发通用 ERR trap，输出：

```text
错误：安装失败（退出码 1）。请检查网络、Python 3.11+ 与 pip；修复后可重试 ./install.sh。
```

真实根因是系统包缺失，与网络无关。用户按提示排查网络会浪费大量时间。

## 2. 修复

1. 创建 venv 前探测解释器的 `venv` 与 `ensurepip` 模块：
   - 缺 `venv`：在创建目录前退出；
   - 缺 `ensurepip`：保留 `--without-pip` 路径，继续由 `bootstrap_pip.sh` 引导 pip。
2. `python -m venv --without-pip` 返回非 0 或没有生成 venv Python 时立即中止，不再进入
   网络导向的通用错误提示。
3. 新增 `_venv_failure_hint`，按 `/etc/os-release` 与 `uname` 给出可直接执行的命令：
   - Debian/Ubuntu：版本化 `python3.X-venv` 与 `python3-venv` 元包；
   - Fedora/RHEL/CentOS：`dnf install python3 python3-pip`；
   - Alpine：`apk add python3 py3-pip`；
   - Arch：`pacman -S python`；
   - openSUSE：`zypper install python3`；
   - macOS：`brew install python` 或 `xcode-select --install`；
   - 其它系统：提示安装发行版对应的 venv 包。
4. 错误信息包含解释器、修复命令与 `--reuse` 提示，不自动调用 `sudo`、不修改系统包管理器。

## 3. 回归测试

在 `tests/release/test_install_release.py` 新增 2 条：

1. `test_install_script_fails_fast_when_venv_module_is_missing`
   - 伪 Python 在 `import venv` 与 `-m venv` 时模拟 `ModuleNotFoundError`；
   - 断言退出码非 0、venv 目录未创建、stderr 含 `python3-venv` / `apt install`；
   - 断言不出现 `请检查网络` 与 `Traceback`。
2. `test_install_script_reports_venv_command_failure_without_network_hint`
   - 前置探测通过，但 `python -m venv` 返回 1；
   - 断言立即中止，stderr 含发行版安装命令，且不出现 `请检查网络`。

两条用例都只依赖伪解释器与 `install.sh` 本身，不需要真的卸载系统 `python3-venv`。

## 4. 验收命令

| 检查项 | 命令 | 结果 |
| --- | --- | --- |
| Shell 语法 | `bash -n install.sh` | 通过 |
| 安装器回归 | `pytest tests/release/test_install_release.py -q` | `21 passed` |
| HTTP 契约 | `pytest tests/cli/test_http_api.py -q` | `18 passed` |
| 全量测试 | `python -m pytest -q` | `683 passed, 4 skipped` |
| Lint | `ruff check .` | All checks passed |
| 格式 | `ruff format --check .` | `272 files already formatted` |
| 类型 | `mypy` | Success: no issues found in 49 source files |
| 可追溯性 | `python tools/check_trace.py` | 功能点 84，MVP 50/50 |
| 文档一致性 | `python tools/check_docs.py --verify-count` | `683 passed / 4 skipped` |
| CLI 示例 | `python tools/check_cli_examples.py` | 15 个子命令，27 + 6 条示例通过 |
| 构建 | `python -m build` + `scripts/verify_artifact.py` | 见发布前复验 |

跳过项仍为 3 条 Windows / PowerShell 专用用例与 1 条 `platoon.api` 已存在的自检。

## 5. 边界

- 只探测 `/etc/os-release` 与 `uname`；无法识别的发行版给通用 venv 包提示，不猜测包名。
- 不自动安装系统包，也不会因为缺 `ensurepip` 中断：`--without-pip` + `bootstrap_pip.sh`
  仍是受支持路径。
- 不改变 `install.ps1` 的 Windows 逻辑；issue #52 针对 POSIX `install.sh`。
- 不创建 tag、不直接修改 `main`。
