# P65-par-ux · 新用户图文教程与文档一致性验收

**分支**：`p65-par-ux`
**基线**：`origin/main@c22f7d9`（已合入 P67 顶层远程审批 CLI、P64-par-docs 与 P64 并行线）
**日期**：2026-12-14
**范围**：对照最新 `main`，按 README、QUICKSTART 与五篇新手教程从全新 venv 复走安装、首跑、
验收闭环、成员/审批、回放/对比和 HTTP 渠道；重点复核 P67 新增的顶层 `platoon approvals` /
`platoon takeover`，修正教程与帮助漂移，并加强 `tools/check_docs.py`。

## 1. 方法与证据

- 安装：`/tmp/p65par-venv`（Python 3.12.16），`python -m pip install -e .` 后
  `platoon --version` 为 `1.2.0`；
- 安装后 smoke：`./install.sh --venv /tmp/p65par-venv --reuse --report ... --json`，4/4 通过；
- 所有教程命令使用真实 `platoon` 入口执行，录制写到 `/tmp/p65par-*`；
- 测试与静态检查：`PYTHONPATH=src /tmp/p50-venv/bin/python -m pytest`、`ruff`、`mypy`；
- 严重度沿用既有约定：P0 数据丢失/越权，P1 核心路径不可完成，P2 会误导或静默错误，
  P3 文案与可发现性。

本轮结论：**P0 = 0，P1 = 0，P2 = 3，P3 = 3；6 项均已在分支内修复。**

## 2. 上手路径矩阵

| # | 教程步骤 | 实际结果 | 结论 |
| --- | --- | --- | --- |
| 1 | `./install.sh --reuse` | `ok: true`，`init → turn → task → replay` 4/4；`t1=succeeded release-1` | 通过 |
| 2 | `./scripts/demo.sh` | `t1=succeeded`、`children=[t2,t3]`；回放 `verified=true`、`model_calls=10` | 通过 |
| 3 | 教程 2 hello 首跑 | `t1=succeeded`、`progress=[正在生成 hello.txt]`、`result.artifact=hello.txt` | 通过 |
| 4 | 教程 3 打回/返工 | `t1=succeeded`、`children=[t2]`、`login_v2.py`；回放 `verified=true`、`t2.rejections=1` | 通过 |
| 5 | 教程 3 `/compare` 换脚本 | `changed=true`，差异 2 条，定位到 `t1.result` / `t2.result` | 通过 |
| 6 | 教程 4 成员筛选 | `--role admin` 返回 bob，含 `joined_at`，与教程“节选”说明一致 | 通过 |
| 7 | 教程 4 shell 审批 | `t2=awaiting_human`、`rejections=2`；`takeover continue` 后 `t2=succeeded login_v3.py`，回放 `verified=true` | 通过 |
| 8 | 教程 4 顶层远程审批 | `POST /tasks` 202；`platoon approvals` 列出 t2；`platoon takeover t2 continue` 后 `t2` 与 `t1` 均 `succeeded` | 通过 |
| 9 | 教程 5 回放/对比 | 原配置无差异；换 `replay-alt-turns.yaml` 后 `changed=true` | 通过 |
| 10 | 错误路径 | 缺失声明退出 2；损坏录制退出 2；缺失录制退出 1；无 traceback | 通过 |

### 2.1 顶层远程审批复现

```text
$ platoon serve examples/tutorial/approval-org.yaml \
    --script examples/tutorial/approval-turns.yaml --port 0 --json
{"event":"listening","url":"http://127.0.0.1:40381",...}

$ curl -X POST .../tasks -d '{"goal":"交付登录功能","acceptance":"可以登录","to":"pm"}'
202 {"task":"t1","state":"running","children":["t2"],...}

$ platoon approvals --url http://127.0.0.1:40381 --token secret
- id: t2
  state: awaiting_human
  rejections: 2
  reason: 连续打回 2 次（上限 1），最近一次：仍然缺少错误处理
  actions: continue / deliver / cancel

$ platoon takeover t2 continue "补上错误处理再提交" --url ... --token secret
已接管 t2（continue）：succeeded
结果：{"artifact": "login_v3.py"}

$ GET /tasks/t1
{"state":"succeeded","result":{"artifact":"login_v3.py"}}
```

## 3. 问题清单与修复

### P2

| ID | 问题 | 证据 | 修复 |
| --- | --- | --- | --- |
| P65U-01 | `platoon --help` 丢失“远程审批”分组：P67 已新增，P64-par-docs 合入时被覆盖，用户指南却仍写“`approvals` / `takeover` 需要在交互式 shell 中执行” | 修复前帮助分组只有组织/回放/渠道/成员/契约；P67 验收记录要求远程审批分组 | 恢复 `远程审批` 分组（`approvals` / `takeover`）；用户指南改为“shell 内或顶层远程命令”；CLI UX 用例同时守住两个分组 |
| P65U-02 | 教程 4 的远程审批示例无法照抄完成：`PLATOON_API_TOKEN=secret` 只作用于 `serve` 进程，另开终端 `$PLATOON_API_TOKEN` 为空；且示例没有先提交任务，`approvals` 只会是空列表 | 照原示例另开终端执行会返回 `401`；只启动 serve 不提交任务时 `GET /approvals` 的 `total=0` | 示例改为显式 `--token secret`，补 `POST /tasks` 提交步骤与端口占用提示；按修正后的步骤实测通过 |
| P65U-03 | 当前基线计数与 MVP 覆盖漂移：README / 用户指南 / 路线图仍写 `681 passed`、`50/50`，实际为 `719 passed, 4 skipped`、`51/51` | `pytest -q` 输出 `719 passed, 4 skipped`；`check_trace.py` 输出 MVP `51/51`；`check_docs --verify-count` 在修复前直接失败 | 同步四份文档的当前基线计数；新增“当前基线计数必须一致”的检查，历史计数不受影响 |

### P3

| ID | 问题 | 证据 | 修复 |
| --- | --- | --- | --- |
| P65U-04 | README / QUICKSTART / 用户指南的远程审批示例混用行内环境变量与 `$PLATOON_API_TOKEN`，容易在第二个终端得到 `401` | 行内赋值只对 `serve` 进程生效；8080 被占用时示例也没有提示 | 统一改为显式 `--token`，补充“另开终端先 export”与 `--port 0` 提示 |
| P65U-05 | 教程索引、教程 3 与 FAQ 仍只描述 shell 内 `approvals` / `takeover`，没有提到 P67 的顶层命令 | 教程 4 已补，但相邻入口没有交叉引用 | 教程索引、教程 3 与 FAQ Q13 补充顶层远程审批命令与教程链接 |
| P65U-06 | `tools/check_docs.py` 只检查 README / 用户指南的链接与全部计数，无法发现帮助分组被覆盖、教程命令引用不存在或教程索引漏页 | 本轮 P65U-01 就是合并后无人发现的漂移 | 扩展为：帮助分组完整性、用户文档 `platoon <命令>` 引用、教程索引、当前基线计数、全部用户文档相对链接；新增 5 条单元测试 |

### 未修复 / 边界

- 不验证真实 LLM、外部网络、工作区工具链与 Windows/PowerShell；示例仍使用确定性 `scripted` 模型。
- 不改变任务状态机、HTTP 路由、成员权限或错误码语义。
- 远程审批仍要求组织由 `platoon serve` 托管；`run --submit --wait` 退出后不保留进程内任务。

## 4. 变更清单

| 文件 | 变更 |
| --- | --- |
| `src/platoon/cli_parser.py` | 恢复 `platoon --help` 的“远程审批”分组 |
| `tests/cli/test_cli_ux.py` | 同时断言“远程审批”与“成员管理”分组及命令名 |
| `tools/check_docs.py` | 新增帮助分组、命令引用、教程索引、当前基线计数与全部用户文档链接检查 |
| `tests/tools/test_check_docs.py` | 新增 5 条检查器回归 |
| `README.md` | 当前计数与 MVP 覆盖、远程审批令牌示例、P67 / P65-par-ux 验收索引 |
| `docs/USER-GUIDE.md` | 帮助分组、shell/远程审批语义、令牌作用域、测试计数与 MVP 覆盖 |
| `docs/QUICKSTART.md` | 顶层远程审批入口、令牌作用域与端口占用提示 |
| `docs/tutorial/README.md` | 教程 4 说明补充顶层远程审批入口 |
| `docs/tutorial/03-acceptance-loop.md` | shell 接管段落补充 serve 场景的顶层命令 |
| `docs/tutorial/04-members-and-approval.md` | 远程审批示例补 HTTP 提交、显式令牌与端口提示 |
| `docs/tutorial/FAQ.md` | Q13 补充顶层 `platoon approvals` / `platoon takeover` |
| `docs/ROADMAP.md` / `CHANGELOG.md` | 回填本轮目标、结果与当前计数 |

## 5. 验证

```text
$ PYTHONPATH=src python -m pytest -q
719 passed, 4 skipped

$ PYTHONPATH=src python -m pytest tests/acceptance -q
34 passed, 3 skipped

$ ruff check .
All checks passed!

$ ruff format --check .
278 files already formatted

$ mypy
Success: no issues found in 50 source files

$ python tools/check_docs.py --verify-count
文档一致性通过：17 个子命令，测试计数 719 passed / 4 skipped

$ python tools/check_trace.py
功能点 85 个，其中 MVP 51 个；已有测试覆盖的 MVP：51/51

$ python tools/check_version.py
version: 1.2.0

$ python tools/check_cli_examples.py
CLI 示例检查通过：17 个子命令，32 条子命令示例，8 条顶层示例
```

跳过项仍为 3 条 Windows/PowerShell 专用脚本用例与 1 条 `platoon.api` 已存在的自检。

## 6. 复现命令

```bash
# 1) 安装与 smoke
./install.sh --venv /tmp/p65par-venv --reuse --report /tmp/p65par-install-smoke.md --json

# 2) demo、首跑、验收与回放
PLATOON_DEMO_OUT=/tmp/p65par-demo ./scripts/demo.sh
platoon run examples/tutorial/hello-org.yaml \
  --script examples/tutorial/hello-turns.yaml \
  --submit "写一份 hello.txt" --acceptance "文件内容为 hello" --to dev \
  --wait 5 --export /tmp/p65par-hello/run.json --json
platoon run examples/tutorial/rework-org.yaml \
  --script examples/tutorial/rework-turns.yaml \
  --submit "交付登录功能" --acceptance "可以登录" --to pm \
  --wait 5 --wait-state succeeded --export /tmp/p65par-rework/run.json --json
platoon replay /tmp/p65par-rework/run.json --task t2 --json
platoon compare /tmp/p65par-rework/run.json \
  --script examples/tutorial/replay-alt-turns.yaml --json

# 3) shell 内人工审批
printf 'submit --to pm --acceptance 可以登录 交付登录功能\n' > /tmp/p65par-approval.in
printf 'approvals\ntakeover t2 continue 补上错误处理再提交\nexport /tmp/p65par-approval/run.json\nstop\n' \
  >> /tmp/p65par-approval.in
platoon run examples/tutorial/approval-org.yaml \
  --script examples/tutorial/approval-turns.yaml \
  --record-dir /tmp/p65par-approval < /tmp/p65par-approval.in

# 4) 顶层远程审批
PLATOON_API_TOKEN=secret platoon serve examples/tutorial/approval-org.yaml \
  --script examples/tutorial/approval-turns.yaml --port 0 --json
curl -s -X POST http://127.0.0.1:<port>/tasks \
  -H "Authorization: Bearer secret" -H 'Content-Type: application/json' \
  -d '{"goal":"交付登录功能","acceptance":"可以登录","to":"pm"}'
platoon approvals --url http://127.0.0.1:<port> --token secret
platoon takeover t2 continue "补上错误处理再提交" \
  --url http://127.0.0.1:<port> --token secret

# 5) 文档检查
python tools/check_docs.py --verify-count
python tools/check_cli_examples.py
python tools/check_trace.py
```

## 7. 结论

最新 `main` 已经提供顶层远程审批，但合并后帮助分组被覆盖、教程示例缺少提交步骤且令牌作用域
不清，新用户照抄会得到 `401` 或空审批列表。本轮恢复并守住帮助分组，补齐可执行的远程审批
闭环，同时把测试计数与 MVP 覆盖校准到实际值。`check_docs.py` 从“两份文档”扩展到全部用户
文档，并新增帮助分组、命令引用与教程索引检查，能在 CI 中提前发现本轮这类漂移。
