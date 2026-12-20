# P106 · CLI / HTTP API / 协作请求路径与长稳外部验收（`p106-par-acceptance`）

- 分支：`p106-par-acceptance`（基于 `origin/main@ee30aa0`，独立 worktree，不直接修改 `main`）
- 日期：2026-12-21
- 类型：CLI/HTTP/协作请求路径外部走查、长稳与资源实测、问题分级及 P2 修复
- 范围：真实子进程 CLI 与 `platoon serve` HTTP 全链路、多 agent 委派/返工/审批/频道/知识/预算、
  多成员邀请/撤销/权限/审计、webhook/redispatch、录制回放与对比、长稳循环；按产品使用者视角
  记录问题并修复可稳定复现项

## 1. 方法与证据

全部走查只通过真实子进程（`python -m platoon ...` / `platoon serve --port 0 --json`）与
HTTP/原始 socket 请求完成，不 import `platoon` 内部模块，不预置或伪造 `ok`；断言来自真实
进程退出码、stdout/stderr、JSON 快照、录制回放结果与 HTTP 响应。

环境：`/work/wt-w23/.venv/bin/python`（CPython 3.13.5），`PYTHONPATH=src`，`PLATOON_PENDING`
与 `PLATOON_*` / `PLTN_*` 环境变量在走查前清空。脚本与原始输出保存在 `/tmp/opencode/p106-walk/`：

| 文件 | 内容 |
| --- | --- |
| `walk.py` / `walk.log` / `results.json` | 外部全链路走查：116 项检查，0 失败（CLI、HTTP、协作、回放） |
| `probe1.py` / `probe1.log` | 修复前探针：非 ASCII 令牌头 500、空 `--submit`、shell 空目标/缺失选项值 |
| `probe2.py` / `probe2.log` | 修复后 HTTP 协议边界探针：chunked、负/超大 `Content-Length`、尾斜杠、方法分派 |
| `verify_fix.py` / `verify_fix.log` | 两项修复的独立复验：空目标拒绝、非 ASCII 令牌头 401、有效提交仍可回放 |
| `soak.py` / `soak.log` / `soak/report.json` | 长稳实测：HTTP 任务+重派、远程 CLI 审批、CLI run/replay/compare |
| `focused-fix-tests.log` | 回归相关定向 pytest：`74 passed in 6.34s` |
| `full-suite.log` | 全量 pytest 原始输出 |

走查结论：**P0 = 0，P1 = 0，P2 = 3（均已修复并补回归测试），P3 = 4（已记录边界）**。

## 2. 覆盖矩阵与真实结果

### 2.1 CLI 命令、交互 shell 与错误路径

| 路径 | 真实操作与观测 | 结论 |
| --- | --- | --- |
| 版本与全部子命令帮助 | `--version` 输出 `1.2.1`；17 个子命令 `--help` 全部退出 0 且含“示例”段 | 通过 |
| 组织校验 | `validate --json` 返回 `org=demo` 与 `effective_models`；非法/缺失声明退出 2、报 `invalid_org_spec`、无 Traceback | 通过 |
| 首跑 `run --submit --wait` | hello 教程提交到 `dev` 后 `succeeded`、`result.artifact=hello.txt`；`replay` `verified=true`、`model_calls=2`；`compare` `changed=false` | 通过 |
| 审批超时与录制导出 | `--wait 0.3` 退出 3，stderr 含 `approval_required` 与交互式 shell 提示，录制文件已生成并可回放 `verified=true` | 通过 |
| shell 审批接管 | 管道输入 `submit → approvals → takeover t2 continue … → task → export → stop`；`t2=succeeded`，导出录制回放 `verified=true` | 通过 |
| shell 取消 | `submit --to dev --acceptance 能运行 实现登录 → cancel t1 → export`；`t1.state=cancelled`，录制回放 `verified=true` 且任务为 `cancelled` | 通过 |
| 返工闭环 | rework 教程 `reject → 重做 → accept` 后根任务 `succeeded`、`artifact=login_v2.py`，回放 `verified=true` | 通过 |
| 参数与错误路径 | 缺 `--to` 退出 2 且未创建录制目录；缺失录制退出 1；损坏录制退出 2 `invalid_recording`；未知 `--task` 退出 2 `unknown_task`；未知子命令退出 2；`errors --json` `total>10` | 通过 |
| 空/空白 `--submit`（修复后） | `run --submit ""` / `--submit "   "` 退出 2，stderr `cli_error: --submit 不能为空`，未创建录制目录 | 已修复 P106-A02 |
| shell 空目标与缺失选项值（修复后） | `submit --to dev --acceptance ok ""`、`submit --to dev --acceptance`、`--deadline`、`--priority` 均输出对应 `cli_error`，录制 `tasks={}`、`human_actions` 仅 `stop`；随后有效提交仍可回放 `verified=true` | 已修复 P106-A03 |

### 2.2 成员、邀请与协作请求路径

| 路径 | 真实操作与观测 | 结论 |
| --- | --- | --- |
| 成员清单与分页 | `members --json` 返回 `alice/bob/carol`；`--role admin --limit 20 --offset 0` 仅 `bob` 且 `next_offset=null` | 通过 |
| 邀请 → 接受 → 改角色 → 审计 → 移除 | CLI 邀请 `dave` `pending` 带 token；接受后成员 `dave`；`role` 改为 `admin`；`audit --action member.role` 仅 1 条且 `target=dave`；移除返回被移除成员对象 `name=dave`（非 `{removed:true}`） | 通过 |
| 最后 owner 保护与权限拒绝 | 移除最后 owner `alice` 退出 2 `last_owner`；`carol` 执行 `invite` 报 `permission_denied` 且无 Traceback；`permissions --json` 返回角色矩阵 | 通过 |
| 撤销与状态筛选 | 新邀请 `frank` 后 `revoke` 返回 `status=revoked`；`invitations --status revoked --json` 可筛出该 token | 通过 |
| 委派、验收、频道、知识、预算 | 自建 `pm → dev` 组织：PM 先 `write_kb` 更新 `policy/code-style`、`publish org/eng/dev/build`，再 `delegate`；dev `spend 30`、`publish org/eng/qa/report`、`read_kb`、汇报并交付 `login.py`；shell 查询 `received dev`、`kb`、`budget`、`usage` 与任务快照均符合预期，录制回放 `verified=true` | 通过 |
| 人工发布与频道接收 | shell `publish org/eng/qa/report {"manual":true}` 后 `received qa` 收到人工消息；PM 订阅 `org/eng/**`、dev 订阅 `org/eng/dev/**` 的投递结果与主题过滤一致 | 通过 |
| 多成员 HTTP 邀请页与接受 | CLI 签发邀请 → serve 进程 `GET /invitations/<token>` 返回 HTML 页、`?format=json` 返回 `pending`；无令牌 `POST /accept?format=json` 返回成员 `dave`；再次接受 409 `invitation_not_pending`；未知 token 404 `invitation_not_found` | 通过 |
| 协作请求范围说明 | 当前 main 已实现并实测的是多 agent 委派/验收/返工、人工审批接管、成员邀请/权限/审计、频道/共享知识、webhook 与 redispatch；`FEATURES.md` 中 `F-COLLAB-001` 平级协作请求为 `[V2]`，main 未实现，本轮不将其判为失败，明确列为范围边界 | 边界 |

### 2.3 HTTP API 与远程 CLI

| 路径 | 真实操作与观测 | 结论 |
| --- | --- | --- |
| serve 启动与公开端点 | `serve --port 0 --json` 首行 `event=listening`；无令牌 `GET /health`、`/healthz`、`/version` 均 200，`/health` 含 `roles=["pm","dev","qa"]`；尾斜杠 `/health/` 亦 200 | 通过 |
| 鉴权 | 无令牌 `GET /tasks` 返回 401 `unauthorized` 且 `WWW-Authenticate: Bearer`；`X-Platoon-Token` 与 Bearer 均可访问；修复后非 ASCII 令牌头（`café`）返回 401 而非 500 | 已修复 P106-A01 |
| 任务提交与查询 | `POST /tasks` 202 生成 `t1`，轮询 `GET /tasks/t1` 到 `succeeded`、`result.artifact=release-1`；`POST /webhook` 202 生成任务；未知任务 404 `unknown_task` | 通过 |
| 任务非法载荷 | 空目标、未知 `to`、布尔 `priority`、非法 `deadline`、非字符串 `acceptance` 分别 400 并返回 `invalid_request` / `unknown_agent`；空请求体 400；损坏 JSON 400；缺 `to` 400 | 通过 |
| 重派入口 | `POST /api/redispatch` 202、`redispatched=true`、`work_package=wp-1`、默认落到根角色 `pm`；空白工作包 400 `invalid_request`；未知 `to` 400 `unknown_agent` | 通过 |
| 可观测性 | `/metrics` JSON 含 `requests_total`/`tasks`/`org`；`?format=prometheus` 返回 `text/plain` 且含 `platoon_`；非法 `format=xml` 400；`/dashboard` 返回 HTML；`/usage` 返回组织预算用量、`/usage?agent=pm` 返回角色明细、未知角色 400 `unknown_agent`；`/budget` 与 `/usage` 别名一致 | 通过 |
| 审批与远程 CLI | 审批组织提交后 `GET /approvals` 列出 `t2`（`awaiting_human`、含 `reason` 与 3 个 actions）；`platoon approvals --url ... --token ...` 的 JSON/人类输出均一致；远程 `takeover continue` 后根任务与子任务均 `succeeded`；重复接管 400 `task_already_ended`；非法 decision/payload 400、`GET /takeover` 405 | 通过 |
| 方法分派与错误信封 | `DELETE /tasks`、`PUT /tasks` 405 且 `Allow: POST`；`POST /health` 405 `Allow: GET`；`HEAD /tasks` 405 且无响应体；未知路由 404 `not_found`；`trace/tail?lines=0` 400、`lines=10` 200 | 通过 |
| 协议边界（P3 记录） | 原始 chunked 请求体未解码，返回 400 `invalid_request`（“请求体不能为空”）而非 500；邀请接受负 `Content-Length` 返回 413（文案为“请求体超过 1 MiB”）；超大 `Content-Length` 413；无 CORS 预检/HEAD 健康检查契约 | 边界，见 P106-A04–A07 |

### 2.4 长稳与资源实测

`soak.py` 在真实独立进程中顺序执行三段，全部 `ok=true`、`serve_rc=0`、stderr 无 Traceback：

| 场景 | 轮次 | 结果与耗时 | 内存（`/proc/<pid>/status` VmRSS） |
| --- | ---: | --- | --- |
| A. 长期 `serve`：`POST /tasks` + 每 4 轮 `POST /api/redispatch` + 每轮 `/health` `/metrics` `/usage` `/approvals` | 40 + 10 | 50 个任务全部 `succeeded`，指标 `tasks.total=50/succeeded=50/failed=0`，`usage.used=0`；HTTP 延迟 p50 `0.243ms` / p95 `0.518ms` / max `2.858ms`；任务入队到终态 p50 `0.238ms` / p95 `0.324ms` / max `0.395ms` | `27864 -> 28236 KiB`（约 +372 KiB） |
| B. 长期 `serve` + 远程 CLI 审批：每轮提交、轮询审批、`platoon approvals`、`platoon takeover continue`、等待父子终态 | 8 | 全部根任务 `artifact=app-i`、子任务 `artifact=v3-i`，`succeeded`；整轮 p50 `98.87ms` / p95 `100.49ms` / max `100.49ms` | `28196 -> 28496 KiB`（约 +300 KiB） |
| C. CLI `run --export → replay → compare` 真实子进程循环 | 12 | 全部 `run` 成功、`replay verified=true`、`compare changed=false`；run p95 `61.41ms`、replay p95 `70.33ms`、compare p95 `92.58ms`，总墙钟 `2.61s` | 子进程顺序退出，未见异常增长 |

长稳结论：三组循环均无失败、无 5xx/panic/Traceback，服务进程内存仅小幅平台期增长，
未观察到持续泄漏迹象；该结果来自本机独占运行，不作为 CI 绝对性能门槛。

## 3. 问题分级与修复

严重度沿用既有验收约定：P0 数据丢失/越权/不可恢复阻塞；P1 核心路径无法完成或结果错误；
P2 误导用户或静默错误但有绕过方式；P3 文案、帮助、可发现性与一致性打磨。

### P0 / P1

无。未发现数据丢失、越权、默认配置阻塞或核心正常路径无法完成的问题。

### P2（已修复，3 项）

| ID | 问题与复现 | 影响 | 修复与回归 |
| --- | --- | --- | --- |
| P106-A01 | 启用令牌的 serve 收到非 ASCII 令牌头（`X-Platoon-Token: café` 或 `Authorization: Bearer café`）时 `GET /tasks` 返回 500 `internal_error`，服务端 stderr 出现 `TypeError: comparing strings with non-ASCII characters is not supported` | 非法凭据应稳定返回 401，却变成可被外部触发的 500 与 traceback 噪声 | `httpapi.py` 的 `_authorized` 将 supplied token 与配置 token 统一按 UTF-8 bytes 交给 `hmac.compare_digest`；新增 `tests/cli/test_http_api.py::test_F_COMM_004_non_ascii_token_header_is_unauthorized_not_internal_error`（commit `b35bdad`） |
| P106-A02 | `platoon run --submit "" --to dev` 静默进入交互 shell 并退出 0；`--submit "   "` 被接受为空白目标；shell 里 `submit --to dev --acceptance ok ""` 写入 `goal=""`，导出的录制回放时报 `invalid_recording: human_actions[0].payload.goal 不能为空` | 空目标没有被拒绝，静默生成不可回放的录制，破坏“录制的每条人类操作都可验证回放”契约 | `cli.py` 以 `args.submit is not None` 判断并拒绝空白 `--submit`（在启动组织/创建录制目录前退出 2）；`org.py` 的公开 `submit` 增加空白目标 `invalid_request` 校验；新增 `tests/cli/test_cli_exit_contract.py::test_run_rejects_blank_submit_before_launch` 与 `tests/e2e/test_task.py::test_F_TASK_001_submit_rejects_blank_goal_without_recording`（commit `803c651`） |
| P106-A03 | shell `submit --to dev --acceptance`、`submit --to dev --deadline` 在选项缺少取值时把下一个 `--acceptance` / `--deadline` 当成目标文本，静默创建任务；缺失值的选项未被拒绝 | 用户少写参数值时会创建目标错误的任务，属于静默错误 | `cli_common.py` 的 `_parse_submit` 显式识别选项集合，选项后无值或其下一个 token 仍是选项时抛 `--xxx 需要参数`；空目标检查覆盖多个空白 token；新增 `tests/cli/test_cli_exit_contract.py::test_shell_submit_rejects_empty_goal_and_missing_option_values`（commit `803c651`） |

修复后真实复验（`verify_fix.log`）：

```text
platoon run ... --submit '' --to dev    -> rc=2, stderr=cli_error: --submit 不能为空, record_dir_exists=False
platoon run ... --submit '   ' --to dev -> rc=2, stderr=cli_error: --submit 不能为空, record_dir_exists=False
shell submit --to dev --acceptance ok "" -> cli_error: submit 需要目标描述; tasks={}; human_actions=[stop]
shell submit --to dev --acceptance        -> cli_error: --acceptance 需要参数
shell submit --to dev --deadline          -> cli_error: --deadline 需要参数
shell submit --to dev --priority          -> cli_error: --priority 需要参数
有效 shell submit → export → replay       -> replay rc=0, verified=true
GET /usage X-Platoon-Token: café          -> 401 unauthorized
GET /usage Authorization: Bearer café     -> 401 unauthorized
GET /usage X-Platoon-Token: secret        -> 200
serve 退出                                -> rc=0, stderr traceback? False
```

### P3（已记录，未在本轮扩大修改面）

| ID | 观察 | 处理 |
| --- | --- | --- |
| P106-A04 | HTTP 服务按 `Content-Length` 读取请求体，不解析 `Transfer-Encoding: chunked`；原始 chunked `POST /tasks` 返回 400 `invalid_request`（“请求体不能为空”），安全拒绝且无 500 | 记为协议边界；当前文档示例均使用带 `Content-Length` 的 JSON 请求。后续如需支持流式客户端再统一实现 |
| P106-A05 | 邀请接受路径收到负 `Content-Length` 时按 `length < 0 or length > 1 MiB` 归并，返回 413 且文案为“请求体超过 1 MiB”，否定值并未超过上限，文案不准确 | 安全拒绝，无越权/崩溃；建议后续单独把负值改为 400 `Content-Length 非法` 并补用例 |
| P106-A06 | `platoon run org.yaml --to dev` 未同时给 `--submit` 时 `--to` 被忽略并直接进入交互 shell（退出 0）；帮助将 `--to` 归在提交参数下，单独给出时缺少提示 | 记为 CLI 参数一致性打磨；不影响带 `--submit` 的正常路径 |
| P106-A07 | 无 CORS 预检契约：`OPTIONS /tasks`（无令牌）返回 401；`HEAD /health` 走未支持方法分支（无令牌 401、带令牌 405），健康检查只承诺 `GET /health` | 与现有文档一致，非回归；如需浏览器跨域或 HEAD 探活再单独设计 |

## 4. 回归测试与修复范围

修复改动文件：

- `src/platoon/httpapi.py`：非 ASCII 令牌头按字节比较，稳定返回 401。
- `src/platoon/cli.py`：`--submit` 存在性判断、空白目标在启动前拒绝。
- `src/platoon/cli_common.py`：shell `submit` 选项缺值检测与空白目标拒绝。
- `src/platoon/org.py`：公开 `Org.submit` 拒绝空白目标且不写录制/任务。
- `tests/cli/test_http_api.py` +1 条；`tests/cli/test_cli_exit_contract.py` +2 条；
  `tests/e2e/test_task.py` +1 条，共新增 4 条回归测试。

定向回归：

```bash
PYTHONPATH=src .venv/bin/python -m pytest \
  tests/cli/test_cli_exit_contract.py tests/cli/test_cli.py \
  tests/cli/test_http_api.py::test_F_COMM_004_non_ascii_token_header_is_unauthorized_not_internal_error \
  tests/e2e/test_task.py::test_F_TASK_001_submit_rejects_blank_goal_without_recording -q
# 74 passed in 6.34s
```

## 5. 最终验证结果（2026-12-21）

- 外部全链路走查：`walk.py` **116 项检查，0 失败**（CLI、HTTP、协作、回放）。
- 长稳实测：A 50 任务/10 重派、B 8 轮远程审批、C 12 轮 CLI run/replay/compare 全部通过；
  三段服务进程均 `rc=0` 且无 Traceback。
- 修复复验：`verify_fix.py` 全部符合预期（见第 3 节）。
- 全量测试（独占执行，约定命令）：

```bash
export PATH=/home/appen/.local/bin:$PATH
uv sync --extra test && PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q
# 901 passed, 6 skipped in 101.41s (0:01:41), EXIT=0
```

- 跳过项与基线一致：Windows 专用脚本 3 条、tracekit 未启用时 redispatch 观测 1 条、
  PowerShell 本机无 pwsh 解析 1 条、`platoon.api` 已存在自检 1 条。
- 当前基线计数已同步为 `901 passed, 6 skipped`（907 条收集：main 基线 903 + 本轮 4 条回归），
  `tools/check_docs.py --verify-count`、`tools/cli_reference.py --check`、
  `tools/acceptance_matrix.py --check`、`tools/check_trace.py`、`tools/check_health.py`、
  `tools/check_version.py`、`tools/check_cli_examples.py` 与 `git diff --check` 均通过。

## 6. 边界与明确不做

- 不验证真实 LLM 云调用、外部网络服务、Windows/macOS 实机与 Solana/区块链相关能力；使用确定
  性 `scripted` 模型与真实本地进程/HTTP。
- `F-COLLAB-001` 平级协作请求及 `F-COLLAB-002..005` 属 `FEATURES.md` 标记的 `[V2]` 能力，
  main 尚未实现；本轮只验收 main 已存在的协作路径（委派/审批/成员/频道/知识/重派），不把
  V2 缺失记作回归或阻塞。
- 不改变任务状态机、调度、录制格式、依赖或版本号；不创建 tag；不直接提交或推送 `main`。
- P3 边界项仅记录证据与后续建议，不在本轮扩大修改面，避免为边缘协议/文案引入额外行为变更。
