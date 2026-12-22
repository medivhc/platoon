# P110 · CLI / HTTP / 生命周期 / 协作请求全链路外部验收（`p110-par-acceptance`）

- 分支：`p110-par-acceptance`（基于 `origin/main@3370c8d`，独立 worktree `/work/wt-w02`，不直接修改 `main`）
- 日期：2026-12-21
- 类型：外部产品验收（CLI/HTTP/生命周期/协作请求全链路走查、边界分级与全量回归）
- 范围：真实子进程 `platoon` CLI 与 `platoon serve` HTTP 全链路，覆盖组织校验与模板、`F-COLLAB-001` 协作请求接受/拒绝/超时、录制回放/对比与旧录制兼容、`F-LIFE-002` 空闲休眠、重做/取消/审批/成员/远程 CLI 接管、SIGTERM 导出与配置边界观察

## 1. 方法与证据

全部走查只通过真实子进程（`python -m platoon ...` / `platoon serve --port 0 --json`）与
HTTP 请求完成，不 import `platoon` 内部模块，不预置或伪造 `ok`；每项断言来自真实退出码、
stdout/stderr、JSON 快照、录制回放结果或 HTTP 响应。走查前清空 `PLATOON_*` / `PLTN_*`
环境变量并设置 `PYTHONPATH=/work/wt-w02/src`。

环境：`/work/wt-w02/.venv/bin/python`（CPython 3.13.5），版本 `platoon 1.2.1`。脚本与原始
证据保存在 `/tmp/opencode/p110-walk-w02/`：

| 文件 | 内容 |
| --- | --- |
| `walk.py` / `walk.log` / `console.log` | 外部全链路走查脚本与原始输出 |
| `results.json` | 110 项检查的结构化结果：110 通过、0 失败 |
| `run/` | 真实组织声明、回合脚本、录制、导出与临时记录目录 |

检查分布：CLI 42、HTTP 38、审批 24、serve 生命周期 6，合计 110 项。
走查过程中观察到 1 项配置边界（`supervision.collab_timeout_s: .nan` 被接受），随后在同一
分支提交 `fa580f2` 修复并新增 e2e 回归；修复后 CLI 走查确认该声明退出 2 且报
`invalid_org_spec`。走查结论：**P0 = 0，P1 = 0，P2 = 0，P3 = 1（已修复并补回归测试）**。

## 2. 覆盖矩阵与真实结果

### 2.1 CLI 校验、模板与协作请求全链路

| 路径 | 真实操作与观测 | 结论 |
| --- | --- | --- |
| 版本 | `platoon --version` 退出 0，输出 `platoon 1.2.1` | 通过 |
| 组织校验 | `validate --json` 对 `p110-collab` 退出 0，`roles=["pm","dev","qa"]`，`lifecycle.idle_timeout_s=0.4`，`effective_idle_timeout_s={"pm":0.4,"dev":0.15,"qa":0.4}` | 通过 |
| 非法协作超时 | `supervision.collab_timeout_s: 0` 退出 2，stderr 含 `invalid_org_spec: collab_timeout_s 必须是正有限数`，无 Traceback | 通过 |
| 非法生命周期 | `lifecycle.idle_timeout_s: -1` 退出 2，stderr 含 `invalid_org_spec: idle_timeout_s 必须是非负有限数`，无 Traceback | 通过 |
| 模板生成 | `template software-team --output ... --json` 退出 0，生成文件可被 `validate --json` 接受 | 通过 |
| 协作接受/拒绝/超时 | `run --submit ... --wait 10 --export ... --json` 退出 0，任务 `t1` 为 `succeeded`、`assignee=pm`、`children=[]`、`result.artifact=collab-final.py`；`collaborations` 为 `c1/c2/c3`，`status=[accepted,rejected,rejected]`，`reason=[null,declined,timeout]`，`response=["评审通过","本周排满了",null]`，目标 `pm→dev`、`pm→qa`、`pm→qa`，`timeout_s=0.3` | 通过 |
| 协作录制 | 录制 `org` 保留 `collab_timeout_s=0.3` 与 `lifecycle.idle_timeout_s=0.4`；协作消息顺序严格为 `c1 requested/answered → c2 requested/answered → c3 requested/answered` | 通过 |
| 协作回放与对比 | `replay --json` 退出 0、`verified=true` 且任务 `collaborations` 与录制一致；`compare --json` `changed=false` | 通过 |
| 旧录制兼容 | 经典任务（hello 教程）录制剔除 `collaborations` 后仍可 `replay`（`verified=true`，归一化为 `[]`），`compare` `changed=false` | 通过 |
| 畸形协作录制 | `collaborations` 非列表或含缺少必填字段的协作项时 `replay` 退出 2，stderr 含 `invalid_recording`，无 Traceback | 通过 |

### 2.2 CLI 生命周期、重做、取消、错误路径与成员

| 路径 | 真实操作与观测 | 结论 |
| --- | --- | --- |
| 空闲休眠（交互 shell） | `run --script ...` 启动后提交 `t1`，真实等待 1.0s（> `lifecycle.idle_timeout_s=0.25`）；`agents` 显示 `pm.state=standby`；`supervisor` 恰有 1 条 `agent_slept`（`agent=pm`、`task=null`）；`usage` 显示 `model_calls>=1`、`used=0`；shell 退出 0 无 Traceback；`export` 录制 `replay` `verified=true` | 通过 |
| 重做教程闭环 | `examples/tutorial/rework-org.yaml` + `rework-turns.yaml` 运行到 `succeeded`，结果 `login_v2.py`；`replay` `verified=true`；换 `replay-alt-turns.yaml` 做 `compare` 得到 `changed=true` 且差异含 `field=result` | 通过 |
| shell 取消与回放 | 回合脚本让 dev `wait`，提交后 `cancel t1` 并导出；`replay --json` `verified=true` 且 `t1.state=cancelled` | 通过 |
| 空白目标 | `run --submit "   "` 退出 2、stderr 含 `--submit 不能为空`、未创建录制目录 | 通过 |
| 缺失录制 | `replay missing.rec.json` 退出 1、stderr 含 `cli_error`、无 Traceback | 通过 |
| 成员 CLI | `members` 列出 `alice/bob/carol`；`invite dave --role member` 生成 `pending` 邀请与 token；`accept` 成功；`role dave admin` 返回 `admin`；`audit --action member.role` 恰看到 `target=dave`；`remove dave` 返回 `name=dave` | 通过 |

### 2.3 HTTP 任务、协作、webhook/redispatch、指标与 SIGTERM 导出

| 路径 | 真实操作与观测 | 结论 |
| --- | --- | --- |
| 公网健康/版本 | `/health`、`/healthz`、`/version` 均无需令牌返回 200；health 报 `roles=["pm","dev","qa"]`，version 为 `1.2.1` | 通过 |
| 鉴权边界 | 无令牌/错令牌/非 ASCII `X-Platoon-Token: café` 均 401 `unauthorized`，无令牌响应带 `WWW-Authenticate: Bearer`；有效 Bearer 200；`GET /tasks` 405 且 `Allow` 含 `POST` | 通过 |
| 协作任务 `/tasks` | `POST /tasks` 202 创建 `t1`；任务最终 `succeeded`、`result=http-collab`、`children=[]`；`collaborations` 含 `c1` `pm→dev` `accepted`、`response="HTTP 协作通过"`、`reason=null` | 通过 |
| webhook | `POST /webhook` 202 创建 `t2`，最终 `succeeded`、`result=webhook-ok` | 通过 |
| redispatch | `POST /api/redispatch`（`work_package=wp-42`）202 返回 `redispatched=true`、`task=t3`；任务 goal 含“重派工作包 wp-42”，结果 `redispatch-ok` | 通过 |
| HTTP 协作超时 | 第四单向 qa 发起请求且 qa 不答复；`t4` 最终 `succeeded`、`result=http-timeout`；`collaborations` 含 `c2` `pm→qa` `rejected`、`reason=timeout`、`response=null`、`timeout_s=0.4` | 通过 |
| HTTP 错误路径 | 空 work_package/空 goal/坏 JSON 400 `invalid_request`；未知 agent 400 `unknown_agent`；未知任务 404 `unknown_task`；`DELETE /tasks` 405 `method_not_allowed`；未知路由 404 `not_found` | 通过 |
| 用量/预算/成员/审批 | `/usage` 显示 `org=p110-serve`、`model_calls>=5`；`/budget` 与 `/usage` 完全一致；`/usage?agent=pm` 成功、未知 agent 400；`/members` 含 `human`；`/approvals` 为空 | 通过 |
| 空闲休眠指标与零消耗 | 等待 1.0s（> `idle_timeout_s=0.3`）后 `/metrics` 显示任务总数 4、终态 succeeded 4、agent 3 个全部 `standby`；`/usage` 的 `model_calls` 与休眠前一致且 `used=0` | 通过 |
| 指标与看板 | `/metrics?format=prometheus` 为 `text/plain` 且含 `platoon_` 与 `platoon_up 1`；未知 format 400；`/dashboard` 返回 HTML；`/api/trace/tail?lines=5` 200 | 通过 |
| SIGTERM 优雅退出与导出 | 对 serve 发 `SIGTERM`，退出码 0、stderr 无 Traceback；`--export` 录制存在；`human_actions` 为 4 次 `submit`；录制 `t1.collaborations` 与在线快照一致；`replay` `verified=true`、`compare` `changed=false` | 通过 |

### 2.4 HTTP 审批生命周期与远程 CLI 接管

| 路径 | 真实操作与观测 | 结论 |
| --- | --- | --- |
| 打回转人工审批 | 连续打回达到上限后子任务 `t2` 进入 `awaiting_human`；`/approvals` 返回 1 条；`GET /tasks/t2` 的 `approval.actions` 为 `continue/deliver/cancel`；`/metrics` `approvals.pending=1`、`task_ids=["t2"]`；`/dashboard` 为 HTML | 通过 |
| 远程 CLI 查询 | `platoon approvals --url ... --token ... --json` 返回 `total=1`、`t2`；人类可读输出含任务与三种可选决策；错令牌退出 2、stderr 含 `unauthorized`、无 Traceback | 通过 |
| 接管继续 | 缺 payload 的 `takeover t2 continue` 退出 2 `cli_error`；带指示的 `takeover t2 continue "补上错误处理" --json` 退出 0，`t2` 最终 `succeeded`（`v3.py`）、父任务 `t1` 最终 `succeeded`（`approved-final.py`）；重复接管退出 2 `task_already_ended`；`/approvals` 清零 | 通过 |
| 接管取消 | 第二单进入 `t4` 待审批后 `takeover t4 cancel --json` 返回 `cancelled`；父任务 `t3` 最终 `failed` 且 `failure_reason=子任务被人工取消`；`GET /tasks/t4` 不再含 `approval`；`/approvals` 清零 | 通过 |
| 审批录制与回放 | `SIGTERM` 退出 0 且导出录制；`human_actions` 顺序为 `submit → takeover continue → submit → takeover cancel`；`replay --json` `verified=true` 且 `t1 succeeded`、`t3 failed`；`compare` `changed=false` | 通过 |

### 2.5 配置边界（P3，已修复并回归）

| 观察 | 真实结果 | 分级与处理 |
| --- | --- | --- |
| `supervision.collab_timeout_s: .nan` | 走查首次探针在 `origin/main@3370c8d` 上观察到 YAML 解析为 NaN 后 `validate --json` 退出 0（旧校验仅判断 `value <= 0`，对 NaN 为假）；提交 `fa580f2` 将监督数值校验改为要求有限正数并新增 `test_F_COLLAB_001_l_non_finite_collab_timeout_in_spec_is_rejected` 覆盖 `nan` / `inf` / `-inf`；修复后本轮走查 `validate --json` 退出 2，stderr 为 `invalid_org_spec: collab_timeout_s 必须是正有限数`，无 Traceback | P3 配置边界，已修复并补回归测试 |

## 3. 问题分级

- **P0 = 0，P1 = 0，P2 = 0**：未发现阻断、数据损坏或常规路径错误行为。
- **P3 = 1（已修复）**：`supervision.collab_timeout_s` 的非有限数值（`.nan`）在基线声明校验中被
  接受；已在本分支通过 `fa580f2` 修复，新增 1 条 e2e 回归，当前全量基线增至
  `953 passed, 6 skipped`（959 条收集）。

## 4. 全量测试与一致性检查

- 全量测试（串行独占，`uv sync --extra test && PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q`）：
  `953 passed, 6 skipped in 163.61s`，`EXIT=0`（959 条收集，含 `fa580f2` 新增的 1 条回归用例）。
- 文档检查命令与结果：
  - `tools/acceptance_matrix.py --write` 重新生成 `docs/acceptance/INDEX.md`，`--check` 通过。
  - `tools/check_docs.py --verify-count` 通过（测试计数与 README/USER-GUIDE/ROADMAP/CHANGELOG 一致）。
  - `tools/check_trace.py`（MVP）通过（89 个功能点、MVP 覆盖 51/51）；`--all` 输出 89 个功能点、
    51 个 MVP 与尚未覆盖的 V2/后续清单并按工具契约退出 1，`F-COLLAB-001` 与 `F-EVO-001`
    均不在未覆盖列表（当前余 25 个 `[V2]` / `[后续]` 未覆盖）。
  - `tools/check_health.py`（49 个模块，最大 org.py 1000 行）与 `tools/check_cli_examples.py`
    （18 个子命令、34 条子命令示例、9 条顶层示例）通过；`git diff --check` 无问题。
- 修改范围仅文档（验收记录、矩阵与入口索引）以及 `fa580f2` 的 1 项边界修复与回归测试，
  不触碰 `main`。
