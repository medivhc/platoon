# P64-par-docs · 新用户上手路径与文档一致性验收

**分支**：`p64-par-docs`
**基线**：`origin/main@46817c9`（v1.2.0 之后，已合入 P66）
**日期**：2026-12-14
**范围**：只按 README、`docs/QUICKSTART.md`、`docs/tutorial/` 与用户指南的公开说明，
从全新 venv 安装开始走通首跑、验收闭环、成员、审批、回放/对比与 HTTP 渠道，并核对
命令行帮助、示例输出和文档承诺是否一致。

## 1. 方法与证据

走查使用真实 CLI 子进程、真实 `serve` 进程和 HTTP 请求，不 import `platoon` 内部模块：

- 安装：临时可编辑 venv `/tmp/p64par-venv`，Python 3.12.16；
- 运行：`PATH=/tmp/p64par-venv/bin:$PATH`，所有命令从仓库根目录执行；
- 证据：原始输出保存在 `/tmp/p64par-walk/`，录制保存在 `/tmp/p64par-*`；
- 测试环境：`PYTHONPATH=src /tmp/p50-venv/bin/python -m pytest`。

严重度沿用既有验收约定：

| 级别 | 定义 |
| --- | --- |
| P0 | 数据丢失、越权、默认配置不可恢复的阻塞 |
| P1 | 核心路径无法完成或结果错误，必须修复 |
| P2 | 会误导用户或产生静默错误，但有绕过方式 |
| P3 | 文案、帮助、可发现性与一致性打磨 |

本轮结论：**P0 = 0，P1 = 0，P2 = 3，P3 = 5；8 项均已在分支内修复或对齐。**

## 2. 上手路径矩阵

| # | 用户步骤 | 实际结果 | 结论 |
| --- | --- | --- | --- |
| 1 | `./install.sh --reuse --report ... --json` | `ok: true`，版本 `1.2.0`，安装后 smoke `init → turn → task → replay` 4/4 | 通过 |
| 2 | `./scripts/demo.sh` | `t1=succeeded`，`children=[t2,t3]`；回放 `verified=true`、`model_calls=10`、`task_event_count=11` | 通过 |
| 3 | 教程第 2 篇 hello 任务 | `t1=succeeded`，`progress` 有汇报，回放 `verified=true`、`model_calls=2` | 通过 |
| 4 | 教程第 3 篇打回/返工 | `t1.result=login_v2.py`，`t2.rejections=1`，回放 `verified=true`、`task_event_count=9` | 通过 |
| 5 | 教程第 4 篇成员/邀请/审计 | 3 个种子成员；`invite → accept → role → audit` 均返回预期 JSON；`members_e2e.py --source --json` 8/8 阶段通过 | 通过 |
| 6 | 教程第 4 篇人工审批 | 进入 `awaiting_human`，`approvals` 输出 3 个 actions；`takeover continue` 后 `t2=succeeded`，回放 `verified=true` | 通过 |
| 7 | `takeover deliver` 两种写法 | 加单引号得到 `{"artifact":"manual.zip"}`；不加引号被包成 `{"value":"{artifact:manual.zip}"}` | 通过（已补文档说明） |
| 8 | 教程第 5 篇回放/对比 | 原配置 `changed=false`；换脚本 `changed=true` 且差异定位到 `t1`/`t2.result` | 通过 |
| 9 | HTTP 渠道 | `/health` 200；无令牌 401；`POST /tasks` 202；`GET /tasks/t1` 200；`PUT /tasks` 405 + `Allow: POST`；未知任务 404 | 通过 |
| 10 | 取消与退出 | `cancel` 录制可回放；修复后 `stop` / `quit` / EOF 都导出 `cancelled/org_stopped` | 通过 |
| 11 | 错误路径 | 缺失声明退出 2；损坏录制退出 2；缺失录制退出 1；均无 traceback | 通过 |

### 2.1 安装与首跑

```text
$ ./install.sh --reuse --report /tmp/p64par-install-smoke.md --json
{"ok": true, "version": "1.2.0", ..., "phases": [
  {"name": "init", "ok": true},
  {"name": "turn", "ok": true},
  {"name": "task", "ok": true},
  {"name": "replay", "ok": true}
]}
```

`demo.sh` 与 hello 教程的输出和 README / QUICKSTART 描述一致。`run --json` 的 stdout 只有
任务快照，`recording: ...` 写 stderr，因此可以直接 `| jq`。

### 2.2 验收闭环与回放

```text
$ platoon replay recordings/tutorial-replay/run.json --json
verified: true
model_calls: 10
message_count: 5
task_event_count: 9
human_action_count: 1
t2: succeeded / rejections=1 / login_v2.py
```

### 2.3 成员、审批与 HTTP

成员脚本 8/8 阶段：prepare / serve / invite / accept / role / paging / states / stop。CLI 侧
邀请、接受、改角色、审计与分页筛选的输出与教程一致；HTTP 侧接受页返回 200 HTML、
`Cache-Control: no-store`，表单接受返回 303。

审批走查的原始录制回放：

```text
$ platoon replay /tmp/p64par-approval-run.json --task t2 --json
verified: true
model_calls: 11
message_count: 7
task_event_count: 13
human_action_count: 2
t2: succeeded / rejections=2 / login_v3.py
```

HTTP 方法分派与错误信封：

```text
POST /tasks -> 202
PUT  /tasks -> 405, Allow: POST, {"error":"method_not_allowed","status":405}
GET  /approvals -> 200
GET  /tasks/t999 -> 404, unknown_task
```

## 3. 问题清单与修复

### P2

| ID | 问题 | 证据 | 修复 |
| --- | --- | --- | --- |
| P64D-01 | README 让用户直接运行 `./scripts/launch.sh` 后 `submit`，但 `launch.sh` 默认不加载回合脚本，任务会停在 `running` | `./scripts/launch.sh` + `submit --to pm ...` → `t1.state=running`；显式传 `--script examples/demo/turns.yaml` 后 `t1.succeeded` | README 改为显式传 `--script`，并说明默认 launch 只启动组织；QUICKSTART / 教程第 1 篇同步提示 |
| P64D-02 | 教程第 3 篇写“`stop` / `quit` 都取消未结束任务”，但 `quit` 在导出后才停止组织，录制的任务是 `running/null` | `stop` → `cancelled/org_stopped`；`quit` → `running/null` | `_cmd_run` 在 shell 退出后先 `org.stop()` 再导出；新增 `test_shell_quit_exports_unfinished_tasks_as_cancelled` |
| P64D-03 | 教程与 FAQ 写 `takeover <id> deliver <JSON>`，但没有提示交互式 shell 需要单引号 | 不加引号 → `{"value":"{artifact:manual.zip}"}`；加引号 → `{"artifact":"manual.zip"}` | 教程第 3/4 篇与 FAQ 补单引号示例和错误结果说明 |

### P3

| ID | 问题 | 证据 | 修复 |
| --- | --- | --- | --- |
| P64D-04 | `platoon --help` 的“命令分组”缺少成员管理命令，与扁平命令表和用户指南不一致 | 修复前分组只有组织/回放/渠道/契约；成员命令只在扁平列表 | 新增“成员管理”分组，并更新用户指南描述 |
| P64D-05 | `platoon run --help` 没有显示 `--wait` 默认 5 秒，而用户指南和教程都写默认 5 秒 | 修复前 help 只有“等待任务的秒数”；实际未传时等待 5 秒 | help 改为“默认 5 秒，必须是有限非负数”，并在 CLI UX 用例中守住 |
| P64D-06 | 顶层帮助示例 `platoon run ... --wait 10` 没有 `--submit`，`--wait` 实际不生效 | 修复前示例只是进入交互 shell；非交互管道下立即退出 0 | 示例补 `--submit ... --to pm`，并断言示例包含 `--submit` |
| P64D-07 | QUICKSTART 检查单在 `demo.sh` 后回放 `examples/demo/run.json`，与刚生成的 `recordings/demo/run.json` 混用 | 两个文件都可回放，但检查单容易让人误以为 demo 没有写出录制 | 检查单改为 `recordings/demo/run.json`；随包录制仍由第 3 节单独覆盖 |
| P64D-08 | 教程第 4 篇成员/审计 JSON 示例省略了实际存在的 `joined_at`、`at`、`seq`，未标明是节选 | 实际 `members --role admin` 与 `accept` 输出含 `joined_at`；审计条目含 `at`/`seq` | 示例标注“节选，实际还包含 …”，避免用户误判字段缺失 |

### 未修复 / 边界

- 本轮不验证真实 LLM、外部网络、工作区工具链与 Windows/PowerShell；仅使用确定性 `scripted` 模型。
- P65 已记录的 P2（Python/HTTP takeover payload 校验不一致、`stop()` 后 `submit()` 抛
  `InternalError`、公开示例缺少 `next_turn` 协议、`export_recording`/`load_recording` 边界）
  不在本轮范围，仍保留为后续契约改进项。
- 本轮不建立性能基线，不做绝对性能承诺。

## 4. 变更清单

| 文件 | 变更 |
| --- | --- |
| `README.md` | 交互式 shell 示例显式加载 demo 回合；测试计数与验收索引同步 |
| `docs/QUICKSTART.md` | 说明默认 launch 不加载回合；检查单回放路径改为 `recordings/demo/run.json` |
| `docs/tutorial/01-install.md` | 补充默认 launch 行为说明 |
| `docs/tutorial/03-acceptance-loop.md` | 补充 `takeover deliver` JSON 引号说明 |
| `docs/tutorial/04-members-and-approval.md` | 补充 JSON 引号示例；成员/审计示例标注节选 |
| `docs/tutorial/FAQ.md` | 补充 `deliver` JSON 引号提示 |
| `docs/USER-GUIDE.md` | help 分组、shell 退出语义与测试计数同步 |
| `src/platoon/cli.py` | shell 退出后先停止组织再导出录制 |
| `src/platoon/cli_parser.py` | help 增加成员分组、`--wait` 默认值与可执行顶层示例 |
| `tests/cli/test_cli.py` | 新增 quit 自动导出取消状态的回归 |
| `tests/cli/test_cli_ux.py` | 守住成员分组、顶层示例与 `--wait` 默认值 |
| `tests/acceptance/test_user_journey_pack.py` | 人工接管旅程按“quit 先 stop”更新人类操作序列断言 |
| `docs/ROADMAP.md` / `CHANGELOG.md` | 回填本轮目标、结果与测试计数 |

## 5. 验证

```text
$ PYTHONPATH=src python -m pytest -q
681 passed, 4 skipped

$ PYTHONPATH=src python -m pytest tests/acceptance -q
34 passed, 3 skipped

$ ruff check .
All checks passed!

$ ruff format --check .
272 files already formatted

$ mypy
Success: no issues found

$ python tools/check_docs.py --verify-count
文档一致性通过：15 个子命令，测试计数 681 passed / 4 skipped

$ python tools/check_trace.py
功能点 84 个，其中 MVP 50 个；已有测试覆盖的 MVP：50/50

$ python tools/check_version.py
1.2.0

$ python tools/check_cli_examples.py
15 个子命令，27 条子命令示例，6 条顶层示例
```

跳过项仍为 3 条 Windows/PowerShell 专用脚本用例与 1 条 `platoon.api` 已存在的自检。

## 6. 复现命令

```bash
# 1) 安装与 smoke（复用临时 venv）
./install.sh --reuse --report /tmp/p64par-install-smoke.md --json

# 2) 首跑与回放
PLATOON_DEMO_OUT=/tmp/p64par-demo ./scripts/demo.sh
platoon run examples/tutorial/hello-org.yaml \
  --script examples/tutorial/hello-turns.yaml \
  --submit "写一份 hello.txt" --acceptance "文件内容为 hello" --to dev \
  --wait 5 --export /tmp/p64par-hello/run.json --json
platoon replay /tmp/p64par-hello/run.json --json

# 3) 验收闭环
platoon run examples/tutorial/rework-org.yaml \
  --script examples/tutorial/rework-turns.yaml \
  --submit "交付登录功能" --acceptance "可以登录" --to pm \
  --wait 5 --wait-state succeeded \
  --export /tmp/p64par-rework/run.json --json
platoon compare /tmp/p64par-rework/run.json --script examples/tutorial/replay-alt-turns.yaml --json

# 4) 成员与审批（所有成员命令共用同一个 --record-dir）
platoon members examples/demo/team-org.yaml --record-dir /tmp/p64par-members --json
platoon invite examples/demo/team-org.yaml dave --role member --as alice \
  --record-dir /tmp/p64par-members --json
printf 'submit --to pm --acceptance 可以登录 交付登录功能\n' > /tmp/p64par-approval.in
printf 'approvals\ntakeover t2 continue 补上错误处理再提交\nexport /tmp/p64par-approval/run.json\nquit\n' \
  >> /tmp/p64par-approval.in
platoon run examples/tutorial/approval-org.yaml \
  --script examples/tutorial/approval-turns.yaml \
  --record-dir /tmp/p64par-approval < /tmp/p64par-approval.in

# 5) HTTP
PLATOON_API_TOKEN=secret platoon serve examples/demo/org.yaml \
  --script examples/demo/turns.yaml --port 0 --json
```

## 7. 结论

新用户从安装到首跑、验收、成员、审批、回放与 HTTP 的主路径均可按文档走通；本轮没有发现
P0/P1。修复的 3 个 P2 都集中在“照文档操作会得到静默错误结果”的场景：默认 launch 不加载
回合、`quit` 录制状态与 `stop` 不一致、`deliver` JSON 未提示引号。5 个 P3 已同步到帮助文本、
QUICKSTART 与教程示例，并由现有或新增回归守住。
