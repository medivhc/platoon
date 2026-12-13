# P37 稳健性迭代验收

- 分支：`p37-robustness-iter`（基线 `origin/main@1c73ee6`，含 P35 安装器与 P36 CLI 错误旅程）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.12.11；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。新增 15 条回归用例覆盖安装器与 CLI 错误旅程边界；README 快速开始与
  实际行为对齐；全量 `429 passed, 4 skipped`，ruff / format / mypy 全绿。

## 1. 目标

P35 修复了安装器 pip 引导，P36 修复了 CLI 参数、文件与网络错误路径。本轮不再扩展功能，
只做产品回归：

1. 为已合入的安装器与 CLI 错误旅程补充边界用例；
2. 以普通用户视角核对 README 快速开始，修正与 `install.sh` / `demo.sh` 实际行为不一致之处。

## 2. 新增回归

### 2.1 安装器（8 条）

| 用例 | 边界 |
| --- | --- |
| `test_install_script_reuse_rejects_a_venv_without_the_platoon_entry` | `--reuse` 指向只有 python、没有 `platoon` 入口的半成品 venv |
| `test_install_script_requires_a_value_for_path_options` | `--venv` / `--python` / `--wheel` / `--report` 缺少值（4 条参数化） |
| `test_install_script_rejects_conflicting_wheel_options` | `--wheel` 与 `--dev` / `--reuse` 冲突（2 条参数化） |
| `test_install_script_rejects_a_missing_wheel_path` | wheel 路径不存在 |

这些用例均断言退出码非 0、提示可操作，且 stderr 不出现 `Traceback`。

### 2.2 CLI 错误旅程（7 条）

| 用例 | 边界 |
| --- | --- |
| `test_script_directory_has_a_directory_specific_hint` | `--script` 指向目录，应提示换具体文件路径 |
| `test_empty_script_file_reports_the_mapping_shape` | 空 YAML 解析为 `None`，提示角色 → 回合列表格式 |
| `test_numeric_options_reject_non_numeric_text` | `--port` / `--ttl` / `--limit` / `--wait` 传非数字文本（4 条参数化） |
| `test_audit_limit_one_is_a_valid_boundary` | `--limit 1` 是合法正向边界 |

`--script` 指向目录时，原来的提示顺序会先匹配“无法读取脚本文件”，只给出“检查路径是否可读”；
本轮把“Is a directory”判断提前，使其与 `replay <目录>` 一样给出目录专用提示。

## 3. README 快速开始核对

以 `README.md` 第 15-60 行为准逐项执行：

| 检查项 | 实际行为 | 修正 |
| --- | --- | --- |
| 测试计数 | 基线为 `414 passed, 4 skipped`，P37 后为 `429 passed, 4 skipped` | README 与 USER-GUIDE 的 `410` 同步为 `429` |
| `./install.sh` | 创建 venv、安装、校验入口并跑 init → turn → task → replay smoke | 一致 |
| `./install.sh --reuse` | 跳过 pip；离线可复用已安装 venv | 一致 |
| `./scripts/demo.sh` | 根任务 `t1` 为 `succeeded`，回放输出 `verified: true` | 一致 |
| 手动安装步骤 | 只写 `python3 -m venv .venv` 后直接 `python -m pip ...`，未激活 venv 会装到系统 Python | 补上 `source .venv/bin/activate` |
| pip 引导 | P35 后 fresh install 走 `--without-pip` + uv pip / get-pip.py | 增加网络/uv 缓存与离线 `--reuse` 说明 |

`install.sh --help` 的选项说明与 README 中的 `--python` / `--reuse` 用法一致；`demo.sh` 实际输出
与 README 描述的 `verified: true` 一致。

## 4. 验证

```bash
PYTHONPATH=src uv run --extra dev -p 3.12 pytest tests -q
# 429 passed, 4 skipped

PYTHONPATH=src uv run --extra dev -p 3.12 pytest \
  tests/cli/test_cli_error_journey.py tests/release/test_install_release.py -q
# 51 passed

uv run --extra dev -p 3.12 ruff check .
uv run --extra dev -p 3.12 ruff format --check .
uv run --extra dev -p 3.12 mypy

scripts/release-drill.sh --profile full --python .venv/bin/python \
  --report /tmp/p37-release-drill-full.md
# version / trace / lint / format / types / tests / build / wheel / smoke / install / e2e
# 11/11 通过
```

安装器新增用例显式传入 `--python sys.executable`，不依赖测试进程 PATH 中 `python3` 的版本；
这样 `uv run pytest` 与直接 `.venv/bin/python -m pytest` 结果一致。

## 5. 边界

- 未改变稳定错误码与退出码契约；只调整 `cli_error` 提示的匹配顺序。
- 未修改 `origin/main`，所有变更在 `p37-robustness-iter` 分支。
- Windows/PowerShell 专用用例仍按原条件跳过；本分支未改 `install.ps1`。
