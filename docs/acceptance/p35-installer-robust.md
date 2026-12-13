# P35 安装器 pip 引导加固验收

- 分支：`p35-installer-robust`（基线 `origin/main@a686aef`，含 P34）
- 日期：2026-12-13
- 环境：Linux x86_64；uv 0.8.2；Python 3.12.11（uv 管理）；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。install.sh 绕过 ensurepip，pip 引导改为 uv pip 优先、get-pip.py 回退；
  `389 passed, 4 skipped`，ruff / format / mypy 全绿。

## 1. 问题

部分 uv 管理的 Python 3.12 环境里，venv 内的 `python -m ensurepip` 会直接退出 1。原
`install.sh` 用 `python -m venv` 创建环境，而 venv 默认在内部调用 ensurepip；失败时 `set -e`
触发 ERR trap，安装还没开始 pip 安装就中断，只留下底层 ensurepip 报错。

复现路径（故障环境）：

```bash
uv venv --python 3.12 /tmp/platoon-venv
/tmp/platoon-venv/bin/python -m ensurepip
# exit 1
./install.sh
# 安装中断
```

## 2. 改动

| 文件 | 改动 |
| --- | --- |
| `install.sh` | 用 `python -m venv --without-pip` 创建 venv，避免 ensurepip；venv 缺少 pip 时调用引导脚本，JSON 模式下引导日志走 stderr |
| `scripts/bootstrap_pip.sh` | 新增 pip 引导：已有 pip 直接返回；有 uv 时 `uv pip install --python <venv-python> pip`；uv 不可用或失败时下载并执行 `get-pip.py` |
| `tests/release/test_install_release.py` | 新增 4 条 bootstrap 守护；首次安装用例改用“普通 `-m venv` 必失败、只有 `--without-pip` 可用”的解释器模拟 uv ensurepip 故障 |
| `CHANGELOG.md` / `docs/RELEASE.md` | 记录 P35 修复与安装流程 |

引导顺序：

1. `venv/bin/python -m pip --version` 成功 → 跳过；
2. `uv pip install --python <venv-python> pip` 成功 → 跳过；
3. 下载 `get-pip.py` 并执行；失败时返回非零，提示检查网络、安装 uv 或手动安装 pip。

`PLATOON_GET_PIP_URL` 可覆盖 `get-pip.py` 地址，测试用 `file://` 指向本地假脚本。

## 3. 守护用例

| 用例 | 覆盖点 |
| --- | --- |
| `test_install_script_is_executable_and_wires_venv_pip_entry_and_smoke` | install.sh 必须包含 `-m venv --without-pip` 与 `scripts/bootstrap_pip.sh` |
| `test_pip_bootstrap_script_is_executable_and_requires_a_venv_python` | 脚本可执行、`bash -n` 通过、缺少参数返回 2 |
| `test_pip_bootstrap_prefers_uv_and_does_not_need_ensurepip` | 无 pip 的 venv + 假 uv → 只走 uv 路径，pip 可用 |
| `test_pip_bootstrap_falls_back_to_get_pip_when_uv_fails` | 假 uv 失败 + 本地 get-pip.py → 回退并成功 |
| `test_pip_bootstrap_reports_an_actionable_error_when_all_paths_fail` | uv 与下载都失败 → 非零退出、可读提示、无 traceback |
| `test_install_script_reuses_an_existing_venv_without_reinstalling` | 模拟 ensurepip 故障的首次安装仍成功，并出现“引导 pip”；随后 `--reuse` 跳过 pip |

## 4. 验证

```bash
uv run --extra dev -p 3.12 pytest tests/release/test_install_release.py -q
# 11 passed

PYTHONPATH=src uv run --extra dev -p 3.12 pytest tests -q
# 389 passed, 4 skipped

uv run --extra dev -p 3.12 ruff check .
uv run --extra dev -p 3.12 ruff format --check .
uv run --extra dev -p 3.12 mypy

scripts/release-drill.sh --profile full --python .venv/bin/python --report /tmp/p35-release-drill-full.md
# version / trace / lint / format / types / tests / build / wheel / smoke / install / e2e
# 11/11 通过
```

真实 uv 3.12 安装：

```bash
PY=/home/appen/.local/share/uv/python/cpython-3.12.11-linux-x86_64-gnu/bin/python3.12
./install.sh --python "$PY" --venv /tmp/p35-final-install --no-smoke --json
```

输出关键行：

```text
==> 创建 venv（Python 3.12.11）
==> 引导 pip（uv pip 优先，get-pip.py 回退）
==> 使用 uv pip 引导 pip（跳过 ensurepip）
==> pip install .
{"ok":true,"version":"1.0.0","venv":"/tmp/p35-final-install","smoke":false,"reuse":false}
```

## 5. 边界

- 全新安装需要网络或 uv 缓存；完全离线时请使用 `./install.sh --reuse` 复用已有 venv。
- `install.ps1` 保持原有 `python -m venv` 路径；本分支只处理 POSIX `install.sh` 报告的
  uv/ensurepip 故障，Windows 等价加固留待后续任务。
- `get-pip.py` 默认从 `https://bootstrap.pypa.io/get-pip.py` 获取，可用
  `PLATOON_GET_PIP_URL` 指向内网镜像。
