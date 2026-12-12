# W18 真实干净环境安装与发布后验收

> 验收日期：2026-12-12
> 分支：`w18-post-release`（基于 `origin/main@b70c64f`，即 W17 合入后的主线）
> 结论：**通过**。在全新虚拟环境中从仓库源码安装 `platoon 1.0.0`，入口校验与
> `init → turn → task → replay` smoke 全部通过；安装后的 HTTP 渠道、令牌鉴权、任务提交、
> 用量明细也在同一环境真实验证。
> 相关证据：[W17 发布验收](w17-release.md) · [安装后 smoke 生成器](../../scripts/smoke_e2e.py)

## 1. 环境

| 项目 | 值 |
| --- | --- |
| 操作系统 | Linux 5.15.0-139-generic x86_64 |
| Python | 3.13.7（pyenv） |
| 虚拟环境 | `/tmp/opencode/platoon-w18-clean-venv`（安装前不存在） |
| 安装方式 | `install.sh` 默认源码非可编辑安装（`pip install .`） |
| 仓库 | `/home/appen/repos/platoon-w18` |

## 2. 一键安装与安装后 smoke

安装前先删除目标 venv 与旧报告，保证是干净环境：

```bash
rm -rf /tmp/opencode/platoon-w18-clean-venv /tmp/opencode/w18-install-smoke.md
./install.sh \
  --python /home/appen/.pyenv/shims/python3 \
  --venv /tmp/opencode/platoon-w18-clean-venv \
  --report /tmp/opencode/w18-install-smoke.md \
  --json
```

真实输出摘要：

```text
==> 创建 venv（Python 3.13.7）
==> 升级 pip
==> pip install .
==> 验证控制台入口与模块入口
    platoon 1.0.0
    platoon 1.0.0
==> 安装后 smoke：init → turn → task → replay
{"ok": true, "version": "1.0.0", ...}
```

| 阶段 | 检查 | 结果 | 详情 |
| --- | --- | --- | --- |
| init | 组织声明、控制台入口与模块入口可用 | 通过 | `version=1.0.0；org=demo；roles=pm/dev/qa` |
| turn | pm / dev / qa 的 scripted 回合执行并导出录制 | 通过 | `scripted 回合=10；录制=run.json` |
| task | 根任务成功交付 | 通过 | `t1=succeeded；children=[t2, t3]；result={"artifact": "release-1"}` |
| replay | 确定性回放与单任务过滤 | 通过 | `verified=true；model_calls=10；tasks=[t1]` |

结论：`4/4` 通过。安装后的 venv 中 `platoon --version` 与
`python -m platoon --version` 都输出 `platoon 1.0.0`。

## 3. 安装后 HTTP 渠道验证

用同一个干净 venv 中的 `platoon serve` 启动 HTTP 服务，并通过标准库 HTTP 客户端验证：

```text
health       200  {"ok": true}
usage 无令牌 401  {"error": "unauthorized"}
POST /tasks  202  task=t1
GET /tasks/t1 200 state=succeeded result={"artifact": "clean-http"}
GET /usage   200 used=25 spend=25 remaining=975 model_calls=2
```

该验证覆盖：可选共享令牌、`POST /tasks` 下发任务、`GET /tasks/<id>` 跟踪到终态、
`GET /usage?agent=pm` 的预算/用量明细。HTTP 错误码与路由细节见
[`docs/USER-GUIDE.md` 8.2](../USER-GUIDE.md#82-http--webhook-渠道已实现)。

## 4. 新功能与测试

| 功能点 | 实现 | 测试 |
| --- | --- | --- |
| F-COMM-004 HTTP / webhook 触发任务 | `platoon serve` + `src/platoon/httpapi.py` | `tests/cli/test_http_api.py`（4 个用例） |
| F-BUDGET-004 预算与用量明细 | `Org.usage()`、CLI `usage`、HTTP `GET /usage` | `tests/e2e/test_usage.py`（3 个用例） |
| 兼容性 | `Org.budget()` / CLI `budget` 仍返回 `{used, limit}` | 既有预算测试继续通过 |

## 5. 质量门槛

在仓库开发 venv（Python 3.13.7）执行：

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 全量测试 | `.venv/bin/python -m pytest -q` | `162 passed, 1 skipped` |
| Lint | `.venv/bin/python -m ruff check .` | `All checks passed!` |
| 格式 | `.venv/bin/python -m ruff format --check .` | `137 files already formatted` |
| 类型检查 | `.venv/bin/python -m mypy` | `Success: no issues found in 36 source files` |
| 可追溯性 | `.venv/bin/python tools/check_trace.py` | `功能点 69 个，其中 MVP 35 个；已有测试覆盖的 MVP：35/35` |
| 版本一致性 | `.venv/bin/python tools/check_version.py` | `version: 1.0.0` |

唯一跳过项是 `tests/harness_selftest/test_harness.py` 中“`platoon.api` 尚不存在”的预期自检；
`platoon.api` 已存在，因此该自检按设计跳过，不是失败。

## 6. 结论

W18 的安装路径、渠道接入与用量统计均已在真实干净环境中验证，满足“新功能有测试、全量 pytest
通过、README 更新”的验收条件。安装产物、HTTP 服务与记录文件均可由上述命令复现。
