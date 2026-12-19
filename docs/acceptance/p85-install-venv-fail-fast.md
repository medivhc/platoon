# P85 验收：安装前置探测与 venv fail-fast（issue #52）

- 分支：`p85-install-venv`（基于 `origin/main@aebb40d`，独立 worktree）
- 日期：2026-12-19
- 对应 issue：`medivhc/platoon#52`（`install.sh: 缺 python3-venv 时应 fail-fast 并给出明确指引`）
- 范围：`install.sh` 的 venv/ensurepip 前置探测、发行版错误提示、2 条回归测试、文档同步与主线测试支撑恢复

## 1. 问题

Debian/Ubuntu 最小系统常把 `venv` / `ensurepip` 拆到独立的 `python3-venv` 包。缺少该包时，
原 `install.sh` 的 `python3 -m venv --without-pip` 失败会触发通用 ERR trap，输出：

```text
错误：安装失败（退出码 1）。请检查网络、Python 3.11+ 与 pip；修复后可重试 ./install.sh。
```

真实根因是系统包缺失，与网络无关；用户按提示排查网络会浪费时间。issue #52 期望缺
`python3-venv` 时立即中止，并给出对应系统的安装提示。

## 2. 修复

1. 创建 venv 前探测解释器的 `venv` 与 `ensurepip` 模块：
   - 缺 `venv`：在创建目录前退出，不留下半成品 venv；
   - 缺 `ensurepip`：保留 `--without-pip` 路径，继续由 `bootstrap_pip.sh` 引导 pip。
2. `python -m venv --without-pip` 返回非 0 或没有生成 venv Python 时立即中止，不再进入
   网络导向的通用错误提示。
3. 新增 `_venv_failure_hint`，按 `/etc/os-release` 与 `uname` 给出可直接执行的命令：
   - Debian/Ubuntu：版本化 `python3.X-venv` 与 `python3-venv` 元包；
   - Fedora/RHEL/CentOS：`dnf install python3 python3-pip python3-devel`；
   - Alpine：`apk add python3 py3-pip`；
   - Arch：`pacman -S python`；
   - openSUSE：`zypper install python3`；
   - macOS：`brew install python` 或 `xcode-select --install`；
   - 其它系统：提示安装发行版对应的 venv 包。
4. 错误信息包含解释器、修复命令与 `--reuse` 提示，不自动调用 `sudo`、不修改系统包管理器。
5. 同一分支恢复主线合并后 `tests/support/cli.py` 缺失的 `process_env` / `cli_env` /
   `run_cli` 导出，使测试夹具可正常收集；不改变产品行为。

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
| 全量测试 | `PYTHONPATH=src python -m pytest -q` | `820 passed, 5 skipped` |
| Lint | `ruff check .` | All checks passed |
| 格式 | `ruff format --check .` | 通过 |
| 类型 | `mypy` | Success: no issues found in 63 source files |
| 可追溯性 | `python tools/check_trace.py` | 功能点 89，MVP 51/51 |
| 文档一致性 | `python tools/check_docs.py --verify-count` | `820 passed / 5 skipped` |
| 模块健康度 | `python tools/check_health.py` | 通过（最大 `httpapi.py` 954 行，上限 1000） |
| CLI 示例 | `python tools/check_cli_examples.py` | 通过 |

## 5. 边界

- 不改变 `--without-pip` 与 `bootstrap_pip.sh` 的 pip 引导策略；缺少 `ensurepip` 的系统仍可
  通过 `uv pip` 或 `get-pip.py` 完成安装。
- 不自动调用 `sudo` 或修改系统包管理器；脚本只输出命令并退出。
- 不改变任务状态机、HTTP 路由、录制格式、错误码语义与版本号；不创建 tag、不直接修改或
  推送 `main`。
