# P36 CLI 错误旅程验收

- 分支：`p36-error-journey`（基线 `origin/main@a686aef`，含 P34 错误提示覆盖）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.12.16；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。从产品视角走查缺参数、非法输入、文件/脚本与网络失败路径，修复 3 组问题；
  `PLATOON_PENDING=xfail pytest tests/` 为 `410 passed, 4 skipped`。

## 1. 审阅范围

以普通用户身份直接运行 `python -m platoon`，覆盖：

- **缺参数**：`run` / `validate` / `replay` / `compare` / `serve` / `invite` 缺少位置参数或选项值。
- **非法输入**：非法 YAML/JSON、目录冒充文件、`--wait` / `--ttl` / `--limit` / `--port` 的
  `nan` / `inf` / 负数 / 越界值。
- **网络失败**：`serve` 端口被占用、端口越界、主机名无法解析、启动失败后的资源清理。

审阅发现的问题先登记为 issue，再在 `p36-error-journey` 分支修复。

## 2. 问题清单

| Issue | 严重度 | 问题 |
| --- | --- | --- |
| [#49](https://github.com/medivhc/platoon/issues/49) | 高 | `serve --port 70000/-1/65536` 抛 `OverflowError` traceback；端口占用/主机解析失败只有通用 `--help` 提示；绑定失败未停止已启动的组织 |
| [#50](https://github.com/medivhc/platoon/issues/50) | 高 | `--wait inf` 永久等待；`--wait nan/-1` 静默跳过等待；`--ttl inf` traceback；`--ttl nan` 通用错误；`--ttl -1` / `--limit -1` 复用 HTTP 的 `invalid_request` 提示 |
| [#51](https://github.com/medivhc/platoon/issues/51) | 中 | 脚本 YAML 语法错误输出 PyYAML 多行长文；`replay <目录>`、`--record-dir` 指向文件只有通用提示；`--script` 缺失提示指向录制导出 |

## 3. 修复

| 文件 | 改动 |
| --- | --- |
| `src/platoon/cli.py` | 新增 `_finite_float` / `_non_negative_seconds` / `_positive_seconds` / `_positive_int` / `_port_number`，在 argparse 层校验数值 |
| `src/platoon/cli.py` | `serve` 绑定失败时先 `org.stop()`，再输出 `cli_error` 并返回 1 |
| `src/platoon/cli.py` | 脚本读取失败转换为 `无法读取脚本文件 ...`；YAML 语法错误压缩为 `第 X 行第 Y 列` + problem |
| `src/platoon/cli.py` | `cli_error` 提示按原因细分：端口占用、主机解析、权限、目录、`File exists`、脚本路径、YAML 语法 |
| `tests/cli/test_cli_error_journey.py` | 新增 25 条用例覆盖上述失败路径 |
| `docs/USER-GUIDE.md` | 6.3 增加数值参数范围；6.5 增加参数/文件/网络失败提示表 |
| `FEATURES.md` | F-CLI-009 补充数值校验与网络/脚本错误体验 |
| `CHANGELOG.md` | Unreleased / 改进记录 P36 |

## 4. 行为变化

### 4.1 数值参数

| 参数 | 约束 | 非法值行为 |
| --- | --- | --- |
| `--wait` | 有限且 >= 0 | 退出码 2，`参数错误：... 非负秒数 / 有限数字` |
| `--ttl` | 有限且 > 0 | 退出码 2，不再落到 HTTP 的 `invalid_request` |
| `--limit` | 正整数 | 退出码 2，不再落到 HTTP 的 `invalid_request` |
| `--port` | 0-65535 | 退出码 2，不再抛 `OverflowError` |

所有参数错误都在启动组织、创建录制目录之前失败。

### 4.2 网络与文件失败

- 端口占用：`cli_error: ... Address already in use` + `端口已被占用；换一个 --port，或用 --port 0`。
- 主机无法解析：`Name or service not known` + `检查 --host...默认 127.0.0.1`。
- 绑定失败先停止组织，避免后台线程泄漏。
- 脚本 YAML 语法错误：`脚本 YAML 解析失败（第 X 行第 Y 列）：<problem>` + 缩进/冒号/括号建议。
- 路径是目录 / `--record-dir` 是文件 / 脚本不存在：分别给出具体提示。

## 5. 测试覆盖

`tests/cli/test_cli_error_journey.py`（25 条）：

- 缺参数：5 个命令参数化。
- `--port` 越界：`-1` / `65536` / `70000`。
- `--wait` 非法：`inf` / `nan` / `-1`；边界 `0` 正常。
- `--ttl` 非法：`-1` / `0` / `nan` / `inf`。
- `--limit` 非法：`-1` / `0`。
- 网络失败：端口占用、主机无法解析、`serve` 启动失败停止组织。
- 文件/脚本：YAML 语法错误、脚本缺失、record-dir 是文件、回放路径是目录。
- 所有子进程用例均断言 stderr 不含 `Traceback`。

## 6. 验证

```bash
PLATOON_PENDING=xfail pytest tests/ -q
# 410 passed, 4 skipped in 31.19s

pytest tests/cli/test_cli_error_journey.py -q
# 25 passed

ruff check .                 # All checks passed!
ruff format --check .        # 190 files already formatted
mypy                         # Success: no issues found in 40 source files
python tools/check_trace.py  # 83 个功能点，MVP 49/49
python tools/check_version.py# version: 1.0.0
python -m build && python scripts/verify_release.py  # exit 0
```

4 个跳过项仍为 3 条 Windows/PowerShell 专用用例与 1 条“`platoon.api` 已存在”的自检。

## 7. 边界

- 未改变稳定错误码、退出码与 `--json` 输出结构。
- `invalid_request` 仍是 HTTP 渠道错误码；CLI 的 `--ttl` / `--limit` 参数错误改在 argparse 阶段报告。
- `serve` 绑定失败返回退出码 1（本地/IO 错误），参数越界返回 2（参数错误）。
- 提示文案不承诺稳定；脚本应匹配第一行的错误码。
