# P43：P36 健壮性回归验收

- 分支：`p43-p36-robustness`（基线 `origin/main@17bd9d5`，含 P42 CLI 契约）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.12.11；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。复验 issue #49 / #50 / #51，在 P36 主路径修复之上补齐 5 个剩余边界；
  新增 15 条回归用例；全量 `490 passed, 4 skipped`，ruff / format / mypy 全绿。

## 1. 背景

P36 已在 `origin/main` 修掉 #49 / #50 / #51 的主路径：端口范围、`nan` / `inf` / 负值、
端口占用与主机解析提示、脚本 YAML 压缩、常见文件错误提示，以及绑定失败后停止组织。
P43 复验三个 issue 的边界，发现以下仍然不可操作或会留下 traceback 的路径：

| Issue | 剩余问题 | 严重度 |
| --- | --- | --- |
| #49 | `create_server` 抛出 `OSError` 之外的异常时，已启动的 `Org` 不会被 `stop()`，异常直接冒泡为 traceback | 高 |
| #50 | `--ttl 1e18` 返回 `cli_error: [Errno 75]` 和通用 `--help`；`--ttl 1e308` 直接 traceback；`--ttl 1e12` 提示 `year ... out of range`；`audit --since nonsense` 返回 HTTP 渠道的 `invalid_request` 与 `platoon serve --help` 提示 | 高 |
| #51 | `replay <目录>` / `compare <目录>` / `--export <目录>` 的提示只举例 `--script turns.yaml`；`--record-dir` 的上级是普通文件时退回通用 `platoon --help` | 中 |

## 2. 修复

| 文件 | 改动 |
| --- | --- |
| `src/platoon/cli.py` | `_cmd_serve` 捕获创建服务的任意 `Exception`，先 `org.stop()` 再输出一行错误与建议 |
| `src/platoon/cli.py` | 新增 `_ttl_seconds`：在有限正数之外检查换算后的时间戳可被 `datetime` 表示，极端值在 argparse 阶段退出 2 |
| `src/platoon/cli.py` | `audit --since` 改用 `_iso_time`，在 argparse 阶段校验 ISO 8601，不再触发 `invalid_request` |
| `src/platoon/cli.py` | 目录提示同时给出 `--script`、`--export` 与 `replay recordings/run.json` 示例；新增 `Not a directory` 专用提示，点名 `--record-dir` / `--script` / `--export` 的上级路径 |
| `tests/cli/test_p43_p36_regressions.py` | 新增 15 条回归，覆盖上述边界；所有子进程用例断言 stderr 不含 `Traceback` |
| `docs/USER-GUIDE.md`、`FEATURES.md`、`CHANGELOG.md` | 同步参数范围、`--since` 校验与错误提示说明 |

## 3. 行为变化

### 3.1 issue #49：serve 启动失败

- 端口越界仍是 argparse 错误，退出码 2，指向 `platoon serve --help`。
- 端口占用 / 主机解析失败仍是退出码 1，附换端口、`--port 0` 或使用默认 `127.0.0.1` 的建议。
- 创建服务的任何其他异常（解析器、平台层等）同样先停止已启动的组织，输出
  `cli_error: 无法启动 HTTP 服务：...`，不再泄漏后台线程或 traceback。

### 3.2 issue #50：数值与时间参数

| 参数 | 约束 | 非法值行为 |
| --- | --- | --- |
| `--wait` | 有限且 >= 0 | 退出码 2；`inf` / `-inf` / `Infinity` / `nan` / `-1` 都在启动组织前失败 |
| `--ttl` | 有限且 > 0，且可被 `datetime` 表示 | `0` / 负数 / `nan` / `inf` 与 `1e18` / `1e308` 均为退出码 2；极端值提示“有效期过长” |
| `--limit` | 正整数 | `0` / 负数 / `1e309` 退出码 2 |
| `--since` | ISO 8601（允许 `Z`） | 非 ISO 文本退出码 2，指向 `platoon audit --help`，不再出现 `invalid_request` |

### 3.3 issue #51：文件与目录提示

- `replay <目录>` / `compare <目录>`：提示录制文件示例 `platoon replay recordings/run.json`。
- `--export <目录>`：提示 `--export run.json`。
- `--script <目录>`：仍提示具体脚本文件路径。
- `--record-dir` 的上级是普通文件：提示检查 `--record-dir` / `--script` / `--export` 的上级路径。
- 脚本 YAML 语法错误仍压缩为一行，带行列与“检查缩进、冒号、括号”的建议。

## 4. 回归测试

`tests/cli/test_p43_p36_regressions.py`（15 条）：

- #49：非 `OSError` 创建失败后停止组织且无 traceback（1 条）；端口 0 / 65535 合法、越界拒绝（1 条）。
- #50：`--wait` / `--ttl` / `--limit` / `--since` 极端值参数化（7 条）；合法 ISO 时间（1 条）；
  合理 `--ttl 3600`（1 条）。
- #51：`replay` / `compare` / `--export` 目录提示（3 条）；`--record-dir` 上级为文件（1 条）。

P36 原有 `tests/cli/test_cli_error_journey.py` 的 32 条用例保持通过，未修改测试预期。

## 5. 验证

```bash
PLATOON_PENDING=xfail pytest tests -q
# 490 passed, 4 skipped

pytest tests -q
# 490 passed, 4 skipped

pytest tests/cli/test_p43_p36_regressions.py \
       tests/cli/test_cli_error_journey.py \
       tests/cli/test_cli_exit_contract.py -q
# 87 passed

ruff check src tests                    # All checks passed!
ruff format --check src tests           # 97 files already formatted
mypy                                    # Success: no issues found in 40 source files
python tools/check_trace.py             # MVP 49/49
python tools/check_version.py           # version: 1.0.0
```

4 个跳过项仍是 3 条 Windows/PowerShell 专用用例与 1 条“`platoon.api` 已存在”的自检。

## 6. 边界

- 未改变稳定错误码与退出码契约：参数/范围问题仍是退出码 2，本地 IO/网络失败仍是 1。
- `invalid_request` 仍是 HTTP 渠道错误码；CLI 的 `--since` 参数错误改在 argparse 阶段报告。
- `--ttl` 的可表示范围由 `datetime` 决定，不引入新的业务上限；正常小时/天级有效期不受影响。
- 未修改 `origin/main`，所有变更在 `p43-p36-robustness` 分支。
