# P19 文档迭代验收

> 验收日期：2026-12-12
> 分支：`p19-docs-iteration`（基线 `main@e4bf87d`，不修改 `main`）
> 环境：Linux x86_64；Python 3.13.5（仓库 `.venv`）；uv 0.13.14；pytest 9.x
> 结论：**通过**。以新用户身份从 README → QUICKSTART → tutorial 逐条执行，修复了 7 处
> 可复制性断点；修改后 `pytest -q` 仍为 `223 passed, 1 skipped`，无产品行为改动。

## 1. 验收范围

- 只读用户文档：`README.md`、`docs/QUICKSTART.md`、`docs/tutorial/01-install.md`、
  `docs/tutorial/02-first-task.md`、`docs/tutorial/03-acceptance-loop.md` 与 `docs/tutorial/FAQ.md`。
- 按文档原样复制命令执行，不依赖开发者记忆或仓库外的环境。
- 记录每条命令的缺口（文件不存在、变量为空、鉴权缺失、参数语义错误），做最小文档修复。
- 修改后重跑测试，确认没有回归。

不在本轮范围：新增 CLI 功能、修改 `src/`、重写用户指南的完整字段说明。

## 2. 新手路径逐步复验

| # | 文档位置 | 命令 / 操作 | 期望 | 实际 | 结果 |
| --- | --- | --- | --- | --- | --- |
| 1 | README / QUICKSTART | `python3 --version`、`command -v python3.13 ...` | 能判断解释器是否 3.11+ | 系统 `python3` 3.8.10；仓库 `.venv` 为 3.13.5 | 通过（需指定解释器） |
| 2 | README / tutorial 01 | `./install.sh` | 创建 `.venv`、安装、跑 smoke | 仓库已有 `.venv`（3.13.5），本轮复用并验证入口：`.venv/bin/platoon --version` = `platoon 1.0.0`；干净安装路径由 W18/P15 验收覆盖 | 通过（复用现有 venv） |
| 3 | tutorial 01 | `platoon validate examples/demo/org.yaml` | 输出 org/roles/knowledge/workspace | `org: demo`、`roles: pm/dev/qa`、`knowledge: - policy/code-style` | 通过 |
| 4 | README / QUICKSTART | `./scripts/demo.sh` | `t1=succeeded`，回放 `verified: true` | 退出码 0；`verified: true`；`children=[t2,t3]` | 通过 |
| 5 | tutorial 02 | `platoon run examples/tutorial/hello-org.yaml ... --to dev` | `t1=succeeded`，`result.artifact=hello.txt` | 与文档 JSON 完全一致；`progress` 含一条汇报 | 通过 |
| 6 | tutorial 02 | 交互式 `submit --to dev ... / task t1 / quit` | 能提交并查询任务 | 输出 `task: t1` 与完整快照 | 通过 |
| 7 | tutorial 03 | `platoon run examples/tutorial/rework-org.yaml ...` | `t1=succeeded`，`children=[t2]` | 退出码 0；`t1.result.artifact=login_v2.py` | 通过 |
| 8 | tutorial 03 | `platoon replay ... --task t2` | `verified: true`，`rejections: 1`，两条 progress | 与文档输出一致 | 通过 |
| 9 | tutorial 03 | `platoon replay examples/demo/run.json --task t1` | 无需先跑组织即可回放 | `verified: true`，`model_calls: 10` | 通过 |
| 10 | QUICKSTART §5 | 管道执行 `submit → cancel → export → quit`，再回放 | `t1=cancelled`，回放 `verified: true` | 退出码 0；回放 `state: cancelled`、`verified: true` | 通过 |
| 11 | QUICKSTART §6 | `platoon validate /tmp/does-not-exist.yaml`、`platoon replay` 损坏 JSON | 稳定错误码、无 traceback | `invalid_org_spec` / `invalid_recording`，退出码 2 | 通过 |
| 12 | README / QUICKSTART §4.1 | 设置令牌启动 `serve`，用 `curl` 调 `/health`、`/tasks`、`/tasks/t1`、`/usage` | `/health` 200；其余带令牌 200/202；不带令牌 401 | `/health=200`、`POST /tasks=202`、`/tasks/t1=200`、`/usage=200`；无令牌 401 | 通过 |

## 3. 发现的新用户断点与修复

| # | 断点 | 影响 | 修复 |
| --- | --- | --- | --- |
| 1 | README / QUICKSTART / tutorial 01 只说“把 `python3` 换成 3.13”，但 `.venv` 创建后没有回退路径 | 系统 Python 太旧时，用户不知道 `install.sh` 支持指定解释器，容易用 3.8 建出坏环境 | 三处统一改为 `./install.sh --python python3.13`（或 `PLATOON_PYTHON`），并保留 pyenv/uv 方案 |
| 2 | README 的 HTTP 示例先执行 `platoon serve ... --token "$PLATOON_API_TOKEN"`，但从未设置该变量 | 变量为空会启用空令牌鉴权，后续 `curl` 全部 401，新手会误以为服务没启动 | 改为 `PLATOON_API_TOKEN=secret platoon serve ...`，curl 统一使用同一个 `secret` 令牌 |
| 3 | README 的 `curl /tasks/t1` 与 `/usage` 没带鉴权头 | 启用令牌后必然 401 | 补齐 `Authorization: Bearer secret`，与 QUICKSTART 保持一致 |
| 4 | README 的“命令行最快闭环”使用不存在的 `org.yaml`、`demo-turns.yaml`、`candidate.yaml` | 复制即报文件不存在 | 改用仓库自带的 `examples/tutorial/*.yaml` 与 `examples/demo` 示例 |
| 5 | README 的“1.0 发布与验收”命令需要 `build`/测试工具，但快速上手只装了运行时依赖 | `python -m build` 报 `No module named build` | 补充前置：先 `./install.sh --dev` 或 `pip install -e ".[dev]"`，并把示例改为 `./install.sh --dev` |
| 6 | tutorial 02 把 `--wait` 说成“默认等到终态”，实际默认 5 秒，超时退出码 3 | 用户误判超时行为，或不知道可以调大 `--wait` | 改为“默认 5 秒，超时以退出码 3 返回当前快照” |
| 7 | README / QUICKSTART 的 HTTP 段落没说明“不鉴权时不要传空令牌” | 用户照抄空变量会得到 401 | 增加说明：不鉴权时不要设置 `PLATOON_API_TOKEN`，也不要传 `--token ""` |

对应文件：

- `README.md`：解释器选择、HTTP 鉴权示例、发布前置、tutorial 快速闭环、P19 验收入口。
- `docs/QUICKSTART.md`：解释器选择、`/tasks/<id>` 鉴权、空令牌说明。
- `docs/tutorial/01-install.md`：解释器选择。
- `docs/tutorial/02-first-task.md`：`--wait` 语义。

tutorial 03、FAQ 与 QUICKSTART 其余步骤按原样执行通过，未做改动。

## 4. 修改后回归

```bash
uv run --extra test pytest -q
```

结果：

```text
223 passed, 1 skipped
```

基线（修改前）同为 `223 passed, 1 skipped`；唯一跳过项是
`tests/harness_selftest/test_harness.py:88` 的“`platoon.api` 已存在”自检，属于预期跳过。

其他校验：

```text
python tools/check_trace.py   → 功能点 78 个，MVP 44 个；MVP 覆盖 44/44
python tools/check_version.py → version: 1.0.0，三处来源一致
platoon --version             → platoon 1.0.0
```

本轮只改 Markdown，没有修改 `src/`、测试或脚本，因此不需要新的失败测试红绿周期。

## 5. 结论

新用户从 README 的 5 分钟路径出发，可以一路执行到 tutorial 03 的返工验收和 QUICKSTART 的
取消/错误路径；所有命令均可在仓库根目录直接复制执行，HTTP 示例在启用令牌后可直接跑通。
文档断点已修复，测试基线未回归。
