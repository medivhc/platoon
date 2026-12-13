# P48 产品验收迭代：完整用户旅程与验收脚本边界

- 分支：`p48-acceptance-iter`
- 基线：`origin/main@c983b3b`（含 P45/P46/P47）
- 日期：2026-12-13
- 视角：产品验收（安装 → 配置 → 运行 → 报告），只通过真实 CLI 子进程与验收脚本工作

## 1. 验收路径

| 阶段 | 命令 | 结果 | 证据 |
| --- | --- | --- | --- |
| 安装 | `python scripts/journey_e2e.py`（内部执行 `install.sh`） | 通过 | 临时 venv 安装成功，版本 `1.0.0`，安装后 smoke 通过 |
| 配置 | 手写 `org.yaml` + `turns.yaml`，`platoon validate` | 通过 | `org=journey`，`roles=pm/dev` |
| 运行 | `platoon run --submit ... --export ...` | 通过 | `t1=succeeded`，`children=['t2']`，产物 `hello-v2` |
| 审批 | PM 打回 → dev 返工 → PM 验收 | 通过 | `t2.rejections=1`，最终 `succeeded` |
| 报告 | `python scripts/journey_e2e.py --report ...` | 通过 | 5/5 阶段，`replay.verified=true` |

补充产品验收：

- `scripts/smoke_e2e.py --source --report ...`：4/4 阶段（init → turn → task → replay）。
- `scripts/members_e2e.py --source --report ...`：8/8 阶段（邀请 → 接受页 → 角色审计 → 分页 → 过期/撤销 → 日志脱敏）。

## 2. 发现的断点与修复

### 断点 1：安装失败时用户旅程直接 traceback，且不产出报告

复现：

```bash
python scripts/journey_e2e.py --python /nonexistent/python --report /tmp/journey.md --json
```

修复前：`install.sh` 失败后继续调用不存在的 `<venv>/bin/platoon`，抛出
`FileNotFoundError` traceback，进程退出 1，但 `--report` 未生成，用户无法从报告里看到失败阶段。

修复：

- `scripts/journey_e2e.py` 的 `_run()` 统一捕获 `TimeoutExpired` 与 `OSError`，返回带诊断信息的
  `CompletedProcess`（退出码 124/127），让上层阶段正常记录失败。
- `--platoon` 指向不存在的文件时，`install` 阶段标记为失败并给出路径，而不是假装“复用成功”。

修复后：退出码 1，stderr 无 traceback，标准输出仍是可解析 JSON，报告写明
`结论：**失败**（0/5）`，并保留 install/org 的具体错误。

### 断点 2：安装后 smoke 的 CLI 路径失效时同样 traceback

复现：

```bash
python scripts/smoke_e2e.py --platoon /nonexistent/platoon --report /tmp/smoke.md --json
```

修复前：`init` 阶段直接抛 `FileNotFoundError`，没有报告，四个阶段的失败信息丢失。

修复：`scripts/smoke_e2e.py` 的 `_run()` 在原有超时处理外增加 `OSError` 分支，返回退出码 127
与错误文本。修复后：退出码 1，4/4 阶段均标记失败，报告写明 `结论：**失败**（0/4）`。

## 3. 新增边界用例

新增 `tests/acceptance/test_acceptance_script_edges.py`：

1. `test_journey_e2e_writes_report_when_install_fails`：安装解释器不存在 → 退出 1、无 traceback、
   JSON 阶段全部失败、报告落盘且包含“找不到 Python”。
2. `test_smoke_e2e_reports_missing_platoon_without_traceback`：`--platoon` 不存在 → 退出 1、
   无 traceback、init/turn/task/replay 全部失败、报告落盘。

这两条用例守住的是“验收工具自身也要失败得可读”，避免安装/入口问题被 traceback 吞掉。

## 4. 最终验证

```bash
PLATOON_PENDING=xfail pytest tests -q
# 523 passed, 4 skipped

pytest tests -q
# 523 passed, 4 skipped

pytest tests/acceptance -q
# 全部通过（含新增 2 条边界用例）

ruff check src tests
# All checks passed!

ruff format --check src tests
# 全部已格式化

mypy
# Success: no issues found

python tools/check_trace.py
# MVP 49/49

python tools/check_version.py
# version: 1.0.0

python tools/check_docs.py --verify-count
# 测试计数 523 passed / 4 skipped
```

## 5. 边界与说明

- 不改 `main`，不改变既有 CLI/API 契约；只增强验收脚本的失败路径与边界测试。
- 正常路径（完整安装、smoke、成员流）均保持通过，修复只影响异常输入。
- `journey_e2e.py` 仍在 POSIX 上通过 `install.sh` 验收；Windows 由
  `tests/acceptance/test_windows_scripts.py` 覆盖，因此安装失败用例在 Windows 上跳过。
