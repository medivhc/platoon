# 变更日志

本文件记录 Platoon 对外可见的变更。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### 当前基线

- 全量测试 `984 passed, 6 skipped`，MVP 功能点覆盖 `51/51`。
- 全量测试 `984 passed, 6 skipped`，MVP 功能点覆盖 `51/51`。
- 全量测试 `984 passed, 6 skipped`，MVP 功能点覆盖 `51/51`。

### 新增

- 自我改进提案（P111，F-EVO-002）：agent 可在未结束的当前任务中执行
  `propose_evolution {field, content, evidence, rationale?}`，基于自己经验库里的经验提出
  `duty`（工作说明）或 `habit`（工具使用习惯）修改提案，形成按全组织 `p1`、`p2`… 与按 agent
  独立递增版本号的进化提案；提案状态固定为 `proposed`，只记录不生效，不改变角色当前职责、
  工具授权、汇报关系或预算，也不新增模型调用或消耗预算。`org.evolutions(agent)` 与交互式
  shell `evolutions <agent>` 可查询任一角色提案，未知角色返回 `unknown_agent`；非法参数返回
  `invalid_request`，没有未结束当前任务返回 `invalid_state`，被拒绝动作不消耗提案 ID 或版本号。
  非脚本模型决策上下文的“历史经验：”段落标出经验 ID，并可按统一 JSON 动作协议输出
  `propose_evolution`；回放与对比由动作确定性重建提案库，录制格式保持 `version=1`。新增
  9 条 e2e / 契约 / CLI 用例。验收记录见
  [`docs/acceptance/p111-evolution-proposals.md`](docs/acceptance/p111-evolution-proposals.md)。
- 经验沉淀（P110，F-EVO-001）：任务成功完成、交付被打回或失败时，任务状态机确定性地向
  执行方 agent 的经验库追加一条带来源任务 ID 的条目（`id` / `agent` / `task` / `kind` /
  `goal` / `acceptance` / `reason` / `summary`），取消不沉淀；`org.experiences(agent)` 与
  交互式 shell `experiences <agent>` 可查询任一角色经验库，未知角色返回 `unknown_agent`。
  非脚本模型决策上下文按任务目标关键词匹配该 agent 最近最多 3 条同类经验，以“历史经验：”
  段落注入（含种类、摘要与来源任务 ID），无匹配时不添加段落；经验沉淀不新增模型调用、
  不消耗预算，回放与对比从任务状态转换确定性重建同一份经验库，录制格式保持 `version=1`
  且无需新增字段。新增 10 条 e2e / 契约 / CLI 用例。验收记录见
  [`docs/acceptance/p110-experience-deposition.md`](docs/acceptance/p110-experience-deposition.md)。
- 按能力找人（P110，F-COLLAB-002）：角色声明新增可选 `capabilities` 标签列表（默认空；
  非列表、空字符串、非字符串或重复标签按 `invalid_org_spec` 拒绝并指出
  `roles.<name>.capabilities`）。`collab_request {capability, ask}` 不必指定对象，系统在声明
  该能力、不是发起方自己且当前可用（非 `suspended` / `exited`、未失联）的 agent 中，按当前
  `accepted` / `running` 任务数升序、待命优先于激活、成功任务数降序、累计打回次数升序、
  失败任务数升序、角色名升序确定性排序，返回 `{"request", "capability", "candidates"}` 并只向
  第一候选发送 `collab_requested`，请求快照字段与 F-COLLAB-001 一致并进入发起任务
  `collaborations`；没有可用候选返回新错误码 `no_capable_agent`（同步错误码目录、提示、
  用户指南 6.6 与两份契约快照），`to` 与 `capability` 互斥、非法 `capability` / `ask` 返回
  `invalid_request`、无未结束当前任务返回 `invalid_state`，错误均无副作用。录制保留已声明的
  `capabilities`（空能力不写字段），回放与对比确定性地重放同一候选选择，旧录制缺少该字段时
  按空能力兼容。新增 22 条真实 e2e 用例。验收记录见
  [`docs/acceptance/p110-capability-discovery.md`](docs/acceptance/p110-capability-discovery.md)。
- 按需激活与休眠（P108，F-LIFE-002）：组织声明新增可选顶层 `lifecycle.idle_timeout_s`
  （非负有限数，默认 `0` 保持任务结束后立即回到待命）与角色级覆盖
  `roles.<name>.idle_timeout_s`。正数时 agent 在完成最后一个任务且无接受中/执行中任务后
  保持 `active` 至多该秒数，到期转入 `standby` 并在监督事件追加一条 `agent_slept`
  （`agent` 为角色、`task` 为 `null`，同一空闲段只记录一次）；待命与休眠期间不触发回合、
  不调用模型、不消耗预算，新任务会自动激活并正常执行；`suspended` / `exited` 不会被空闲
  计时改写。`platoon validate --json` 增加 `lifecycle.idle_timeout_s` 与
  `lifecycle.effective_idle_timeout_s`；负数、布尔、字符串、`nan` / `inf` 按
  `invalid_org_spec` 拒绝并指出字段位置。录制保留已配置的 `lifecycle` 与角色覆盖字段，
  缺少这些字段的旧录制按 `0` 兼容回放与对比；回放使用逻辑时钟，不凭空触发休眠事件。新增
  18 条真实 e2e 用例。验收记录见
  [`docs/acceptance/p108-agent-idle-sleep.md`](docs/acceptance/p108-agent-idle-sleep.md)。
- 组织模板生成（P107，F-ORG-005）：新增 `platoon template` 子命令。`template --list [--json]`
  列出内置模板（含“软件小队” `software-team`：`pm` / `dev` / `qa`，`dev` 与 `qa` 向 `pm`
  汇报）；`template software-team [--output PATH] [--force] [--json]` 输出可通过
  `platoon validate` 且可直接 `platoon run` 的确定性 YAML，不带 `--output` 时写 stdout，
  带 `--output` 时写文件且默认拒绝覆盖已有文件（需 `--force`，不自动创建父目录）。`--json`
  输出稳定摘要 `template` / `org` / `roles` / `output` / `content`；缺少模板名、未知模板名或
  `--list` 与模板名 / `--output` / `--force` 混用以退出码 `2` 报告并指向
  `platoon template --help`，目录 / 已有文件 / 父目录缺失以退出码 `1` 的 `cli_error` + `提示：`
  报告，不打印 traceback 且不产生副作用。新增 10 条 CLI 用例。验收记录见
  [`docs/acceptance/p107-org-template.md`](docs/acceptance/p107-org-template.md)。
- 平级协作请求（P109，F-COLLAB-001）：agent 在未结束的当前任务中可用 `collab_request {to, ask}`
  向组织内任一其他 agent 发起不转移责任、不创建子任务的协作请求；被请求方收到
  `collab_requested` 后用 `collab_respond {decision, response?}` 接受或拒绝，发起方收到
  `collab_answered`。请求快照固定带 `id` / `task` / `from` / `to` / `ask` / `status` /
  `response` / `reason` / `timeout_s`，并发起任务快照新增 `collaborations` 追溯列表。超时时长由
  组织声明 `supervision.collab_timeout_s`（正数秒，默认 `30.0`）配置，超时未答复自动转为
  `rejected` / `reason="timeout"` / `response=null`。未知目标返回 `unknown_agent`，非法参数返回
  `invalid_request`，无当前任务/无待答复请求/重复答复返回 `invalid_state`，错误无副作用。
  录制与回放按录制中的超时顺序确定性重放，不凭空超时，旧录制缺少 `collaborations` 时按空列表
  归一化兼容，`compare` 不因新字段分叉。新增 13 条真实 e2e 用例并同步任务/HTTP 闭合 schema 快照。
  验收记录见 [`docs/acceptance/p109-collab-request.md`](docs/acceptance/p109-collab-request.md)。
- 全链路外部验收记录（P110，`p110-par-acceptance`）：在 `origin/main@3370c8d` 上用真实子进程与
  HTTP 走查 110 项检查 0 失败，覆盖协作接受/拒绝/超时、录制回放与旧录制兼容、空闲休眠、
  重做/取消/成员、审批接管继续与取消、指标及 SIGTERM 导出回放；走查发现的 P3
  `supervision.collab_timeout_s: .nan` 非有限数值校验边界已在同一分支修复并补 1 条 e2e 回归，
  全量基线同步为 `984 passed, 6 skipped`（959 条收集）。验收记录见
  [`docs/acceptance/p110-par-acceptance.md`](docs/acceptance/p110-par-acceptance.md)。
- 任务优先级与截止时间调度（P104，F-BUDGET-003）：任务新增可选 `priority`（整数，默认 `0`，
  数值越大越先执行）与 `deadline`（ISO 8601 字符串或 `null`，默认 `null`，快照保留原始文本）。
  同一 agent 同时收到多个任务时按 `priority` 降序、`deadline` 升序（按真实时间比较，正确处理
  时区偏移，无截止时间排最后）、创建顺序 FIFO 调度。`org.submit()`、`delegate`、HTTP `/tasks`
  与 `/webhook`、CLI `run --submit` / `--deadline` / `--priority` 与交互 shell `submit` 均透传
  这两个可选字段，任务快照始终暴露 `priority` 与 `deadline` 默认值；非整数或布尔 `priority`、
  非字符串或不可解析的 `deadline` 统一按 `invalid_request` 拒绝且不创建任务，非法委派返回
  `action_result(ok=False, error="invalid_request")` 并继续后续回合。旧录制缺少这两个字段时按
  默认值兼容回放与对比，`human_actions` 的 submit payload 仅在非默认时记录新字段。新增 15 条
  调度器 / 端到端 / CLI / HTTP 用例。验收记录见
  [`docs/acceptance/p104-task-priority.md`](docs/acceptance/p104-task-priority.md)。
- 具名模型档位（P102，F-AGENT-002）：组织声明新增顶层 `models`（档位名 -> 模型名），
  角色 `model` 可以写档位名，也可以直接写模型名，两种写法共存；运行时使用档位指向的
  实际模型，`agents()` 报告生效模型名。换档只改 `models` 一行，所有引用该档位的角色
  一起换，一个档位可被多个角色共用。`platoon validate --json` 增加 `models` 与
  `effective_models` 便于核对。档位名不能占用保留字 `scripted`、档位模型名必须非空，
  违反时按 `invalid_org_spec` 拒绝；档位模型不可用时启动以 `model_unavailable` 失败并
  给出真实模型名。新增 8 条真实 e2e 用例。验收记录见
  [`docs/acceptance/p102-model-tiers.md`](docs/acceptance/p102-model-tiers.md)。
- 共享知识并发写入冲突检测（P101，F-STATE-003）：`write_kb` 新增可选 `base_version`，
  与条目当前 `version` 一致才写入并递增；不一致时返回 `ok=False, error="kb_version_conflict"`
  并在 `action_result.detail` 给出 `{key, current_version}`，值与版本都不变，重读后带新基准版本
  即可重试。不声明 `base_version` 时保持原有覆盖语义，`base_version` 非正整数按
  `invalid_request` 拒绝且不写入。新增对外错误码 `kb_version_conflict`（分类 `knowledge`，
  退出码 `2`），同步错误码目录、`platoon errors --json`、用户指南 6.6 与两份契约快照；
  新增 5 条真实 e2e 用例。验收记录见
  [`docs/acceptance/p101-kb-version-conflict.md`](docs/acceptance/p101-kb-version-conflict.md)。
- CLI 参考文档自动生成与漂移校验（P106）：新增 `tools/cli_reference.py`，从
  `platoon.cli._build_parser()` 读取全部子命令、位置参数、选项、可选值、默认值与帮助
  文本，从 `platoon.errors.ERROR_CATALOG` 读取退出码分布，渲染 `docs/CLI-REFERENCE.md`
  （17 个子命令、76 个子命令级选项、`0/1/2/3/130` 退出码与各自登记的错误码数量）。
  `--check` 逐行比对并在漂移时报出首个不一致行号，`--write` 重新生成；两个 `--check`
  与验收矩阵检查一并接入 `scripts/check.sh`、`scripts/check.ps1` 与 CI 主任务。
  新增 `tests/tools/test_cli_reference.py` 9 条用例（仓库一致性、每个子命令与选项都在
  文档中出现、可选值与默认值渲染、退出码来自错误码目录、漂移行号、缺失文件、
  `--write` 往返、`--check` 失败路径、表格单元格转义）。验收记录见
  [`docs/acceptance/p106-par-docs.md`](docs/acceptance/p106-par-docs.md)。
- 验收矩阵自动生成与漂移校验（P106）：新增 `tools/acceptance_matrix.py`，扫描
  `docs/acceptance/*.md`（跳过矩阵自身），从每篇头部元信息块解析标题、分支、基线
  commit、日期与类型，生成按文件名排序的 `docs/acceptance/INDEX.md`，覆盖 141 篇记录
  （116 篇带日期字段），把此前 61 篇没有任何入口的验收记录纳入索引。字段解析限制在
  文件前 24 行，避免命中正文同名表格；历史记录缺日期/分支是既成事实，矩阵显示 `—`
  而不判失败，只对「缺一级标题」「矩阵过期」「矩阵缺失」报错。新增
  `tests/tools/test_acceptance_matrix.py` 11 条用例（头部字段解析、正文同名表格不干扰、
  排序、跳过矩阵自身、矩阵缺失/过期、`--write` 往返、`--check` 失败路径、空目录、
  真实仓库矩阵一致且覆盖全部记录）。
- 修复 I5 排练并行端口抢占导致的假失败（P97，issue #53）：`PlatoonServer.start()`
  在端口冲突时会换端口，调用方却仍用启动前算出的 `platoon_url`，导致重派/任务/trace/
  metrics 请求打到被抢占端口上的合同替身并返回 `404`。`scripts/i5_netlink_rehearsal.py`
  与 `scripts/i5_multifault_rehearsal.py` 统一改用 `platoon.base_url`，并新增
  `_platoon_identity_ok`（`/health` 的 `ok` / `version` / `roles`）确认对端身份；八跳
  排练的准备阶段检查由硬编码 `True` 改为真实身份校验，摘要与报告输出 `url` / `identity`。
- I5 多故障级联注入排练（P97，issue #53）：新增/重写
  `scripts/i5_multifault_rehearsal.py`，复用 `scripts/i5_netlink_rehearsal.py` 的真实
  `python -m platoon serve` 子进程与八个合同替身，在同一个 serve 进程上同时注入多个
  503，按八跳链路顺序逐跳定位（`audit.fault`）、调用真实 `POST /api/redispatch` 重派、
  收口 `i5-netlink-repair`，清除该跳故障后以新的 attempt trace 重跑链路，验证链路越过
  已修复跳并推进到下一个故障跳，最后以新的修复重放 trace 完成八跳并核对重派任务数等于
  故障跳数。脚本不写死任何结果：检查条件全部来自真实 HTTP 响应、合同替身 trace 尾部与
  任务快照，`_attempt_evidence` 核对每次 attempt 的 hop 事件序列
  （`2 * 故障跳索引 + 1`），`_replay_evidence` 核对修复重放 16 条 hop 事件。新增
  `tests/acceptance/test_i5_multifault_rehearsal.py` 3 条子进程用例（两故障级联、
  三故障单调推进、单跳/未知跳/重复跳拒绝）。八个 I5 链路跳仍全部为
  `contract_double`，不宣称真实八项目或 15 项目全量真实联调完成。验收记录见
  [`docs/acceptance/p97-i5-multifault-cascade.md`](docs/acceptance/p97-i5-multifault-cascade.md)。
- I5 故障 trace 边界与三类 trace 隔离（P94，issue #53）：`scripts/i5_netlink_rehearsal.py`
  新增主 trace / 修复重放 trace / 重派 trace 的逐事件边界证据：主 trace 故障尝试只在
  故障跳之前的跳写双份 start/end（加初始八跳共 `17 + 2 * index` 条 hop 事件），故障跳
  只写 1 条 `status=503` 的 `netlink.hop.failed` 且后续跳不执行；`audit.fault` 与
  `netlink.redispatch` 归属主 trace，修复重放 trace 独立写 8 跳各 1 次 start/end、
  0 条 failed 与 1 条 `audit.chain`，`platoon.redispatch` 归属第 3 个独立重派 trace，
  三个 trace id 必须两两分离；真实 tracekit CLI 探针改为按主 trace / 重派 trace 过滤
  查询并输出 `main_hops` / `main_failed` / `main_fault` / `main_netlink` /
  `redispatch_trace` / `trace_separation` 证据。`scripts/i5_fault_matrix.py` 逐跳校验
  `trace_boundary`、在报告新增主/修复 trace 事件列与失败明细，并新增
  `trace_boundary_ok` / `trace_boundary_passed_hops` 及每跳事件计数字段；真实探针组合
  矩阵 `8/8` 跳、`128/128` 检查、trace 边界 `8/8` 通过，八个 I5 链路跳仍全部为
  `contract_double`，不宣称真实八项目或 15 项目全量真实联调完成。验收记录见
  [`docs/acceptance/p94-i5-trace-boundary.md`](docs/acceptance/p94-i5-trace-boundary.md)。
- I5 八跳故障注入矩阵（P93，issue #53）：新增 `scripts/i5_fault_matrix.py`，按
  quicktunnel → cake-control → tun-cake → fwdstack → certwarden → certmesh → logboat →
  gopaste 的顺序，对每一跳在独立临时环境运行
  `scripts/i5_netlink_rehearsal.py --fault-hop <hop>`，校验真实 `platoon serve` 重派的
  故障前完成跳数、观察到的 `failed_hop`、503 健康、`audit.fault`、`platoon.redispatch`
  trace 定位、`i5-netlink-repair` 收口、修复后独立修复重放 trace id 与全链恢复，并支持
  透传 P88–P92 的可选真实二进制探针参数。矩阵输出 Markdown 报告与 JSON 摘要
  （`total_hops` / `passed_hops` / `checks_total` / 每跳 trace id 与任务 ID）；八个 I5
  链路跳仍全部标注 `contract_double`，不宣称真实八项目或 15 项目全量联调完成。
  验收记录见
  [`docs/acceptance/p93-i5-fault-matrix.md`](docs/acceptance/p93-i5-fault-matrix.md)。
- I5 真实 tracekit CLI 闭环探针（P92，issue #53）：
  `scripts/i5_netlink_rehearsal.py` 新增 `--tracekit PATH`，将真实 platoon
  `/api/trace/tail` 与八个 I5 合同替身的 NDJSON 段复制到隔离临时目录，交由真实 tracekit CLI
  执行 `version` / `stats` / `query` / `tail`，校验修复重放 trace id 下的八跳
  `netlink.hop.*` 共 16 条事件、`audit.fault`、`netlink.redispatch` 与
  `platoon.redispatch` 均可被真实 CLI 统计、过滤查询并生成 tail 快照；同时让修复重放使用
  独立的 `repaired_trace_id`，与主 trace 的故障注入证据分离。报告与 JSON 摘要以
  `tracekit-probe` / `tracekit_probe` 标记 `real_binary`，八个 I5 链路跳仍全部标注
  `contract_double`，不宣称真实八项目或 15 项目全量联调完成。验收记录见
  [`docs/acceptance/p92-i5-tracekit-probe.md`](docs/acceptance/p92-i5-tracekit-probe.md)。
- I5 真实 tun-cake / agent-runtime / agent-fleet 边界探针（P91，issue #53）：
  `scripts/i5_netlink_rehearsal.py` 新增 `--tun-cake-probe PATH`、`--agent-runtime PATH`
  与 `--agent-fleet PATH`，以隔离临时配置分别启动真实进程，校验 tun-cake daemon 的
  `version`/配置、`/healthz`、`/metrics`、`/status`、`/version` 与 tracekit 会话，
  agent-runtime 的 `version`/`doctor`/`serve`、I2 公开端点、Bearer `/v1/*` 认证、
  Prometheus/JSON 指标与 tracekit 生命周期，以及 agent-fleet 的 `version`/`doctor`/`coord`、
  公开 `/v1/healthz` `/v1/version`、Bearer `/v1/nodes` `/v1/metrics`；报告逐项记录
  tun-cake 缺少 `/api/trace/tail`、agent-fleet `/v1` 前缀与 metrics 认证、缺少 trace 尾部
  等 I2 契约差异，并以 `tun-cake-probe` / `agent-runtime-probe` / `agent-fleet-probe`
  标记 `real_binary`，八个 I5 链路跳仍全部标注 `contract_double`，不宣称真实八项目或
  15 项目全量联调完成。验收记录见
  [`docs/acceptance/p91-i5-boundary-probes.md`](docs/acceptance/p91-i5-boundary-probes.md)。
- I5 真实 fwdstack 数据面边界探针（P90，issue #53）：`scripts/i5_netlink_rehearsal.py` 新增
  `--fwdstack PATH`，以隔离临时配置与无接口/无路由模式运行真实 fwdstack，校验 `-version`、
  `-platform-info`、`-check-config`、`-print-config` 与 `-run-for` 有界生命周期及 tracekit
  NDJSON 事件，并在报告与 JSON 摘要中以 `fwdstack-probe=real_binary` 登记；探针记录
  fwdstack 缺少 HTTP `/healthz`、`/metrics`、`/version`、`/api/trace/tail` 的 I2 契约差异，
  八个 I5 链路跳仍全部标注 `contract_double`，不宣称真实八项目或 15 项目全量联调完成。
  验收记录见 [`docs/acceptance/p90-i5-fwdstack-probe.md`](docs/acceptance/p90-i5-fwdstack-probe.md)。
- I5 真实服务边界探针（P89，issue #53）：`scripts/i5_netlink_rehearsal.py` 新增
  `--certwarden PATH` 与 `--cake-control PATH`，以隔离临时配置启动真实二进制，探测
  healthz / readyz / version / Prometheus 指标与 Bearer 认证表面契约，并在报告与 JSON
  摘要中分别标记 `certwarden-probe` / `cake-control-probe` 为 `real_binary`；报告逐项记录
  与 I2 统一契约的差异（certwarden 缺 `/version` 与 `/api/trace/tail`；cake-control 使用
  `/v1` 前缀、要求 Bearer 认证且未激活策略时 `/v1/readyz` 返回 503），八个 I5 链路跳仍
  全部标注 `contract_double`，不宣称真实八项目或 15 项目全量联调完成。验收记录见
  [`docs/acceptance/p89-i5-service-probes.md`](docs/acceptance/p89-i5-service-probes.md)。
- I5 真实 `tun-cake netlink check` 接入（P88，issue #53）：`scripts/i5_netlink_rehearsal.py`
  的八个合同替身 `/metrics` 改为标准 Prometheus 文本，新增 `--tun-cake PATH` 在排练中调用
  真实二进制校验生成的 chain registry、健康、车队指标与共享 trace 文件，`--require-real`
  强制要求真实检查器；真实检查器与八跳 `contract_double` 在报告与 JSON 摘要中分别标注。
  验收记录见 [`docs/acceptance/p88-i5-tun-cake-check.md`](docs/acceptance/p88-i5-tun-cake-check.md)。
- I5 网络全家桶链路排练（P87，issue #53）：新增 `scripts/i5_netlink_rehearsal.py`，启动真实
  `platoon serve` 与 tracekit，按隧道 → 控制策略 → 整形 → 转发 → 公网证书 → 私网身份 →
  审计 → 分享八跳执行链路，注入指定跳 503 故障并调用 `POST /api/redispatch` 重派、收口
  `i5-netlink-repair`、修复重放；八个 I5 网络服务全部显式标注为 `contract_double`，报告
  逐项保留未宣称边界，不宣称 15 项目全量真实联调或真实八项目完成。验收记录见
  [`docs/acceptance/p87-i5-netlink.md`](docs/acceptance/p87-i5-netlink.md)。
- G-INT 故障注入闭环排练（P86，issue #53）：新增 `scripts/gint_rehearsal.py`，启动真实
  `platoon serve` 与 tracekit，覆盖探测发现、trace 定位、`POST /api/redispatch` 重派、
  重派任务交付、目标修复与 nexus-ui 故障/恢复全程可见；优先驱动真实 floweye /
  watchtower-go / nexus-ui 可执行文件，缺失时回退到明确标注的合同替身，`--require-real`
  强制三者全真实，`--contract-doubles` 供无 Go 的 CI 回归。脚本输出 JSON 摘要与带组件模式
  的 Markdown 报告，明确不宣称 15 项目全量真实联调或真实集群故障注入。验收记录见
  [`docs/acceptance/p86-gint.md`](docs/acceptance/p86-gint.md)。
- I3/I4 重派入口（P84）：`POST /api/redispatch` 接收 nexus-ui 驾驶舱与 watchtower-go
  巡检器发送的 `work_package`（必填）及可选 `reason`、`service`、`detail`、`to`，
  校验后为组织创建可查询、可录制回放的任务，并返回 `202` JSON（`ok`、`redispatched`、
  `task` 与任务快照）。端点沿用 `/tasks` 的 Bearer / `X-Platoon-Token` 鉴权与
  `invalid_request`、`unknown_agent` 错误语义；非 POST 方法返回 `405 method_not_allowed`
  与 `Allow: POST`，并记录 `platoon.redispatch` trace 事件。验收记录见
  [`docs/acceptance/p84-i3-redispatch.md`](docs/acceptance/p84-i3-redispatch.md)。

### 修复

- HTTP 非 ASCII 令牌头鉴权回归（P106，F-COMM-004）：`X-Platoon-Token: café` 或
  `Authorization: Bearer café` 等非 ASCII 凭据此前触发 `hmac.compare_digest` 的
  `TypeError`，返回 `500 internal_error` 并在服务日志留下 Traceback；现统一按 UTF-8
  字节比较，稳定返回 `401 unauthorized`。新增 1 条 HTTP 回归用例，验收记录见
  [`docs/acceptance/p106-par-acceptance.md`](docs/acceptance/p106-par-acceptance.md)。
- CLI / 交互 shell 空目标与选项缺值（P106，F-CLI-005 / F-TASK-001）：
  `platoon run --submit "" --to dev` 此前静默进入交互 shell，`--submit "   "` 被接受；
  shell `submit --to dev --acceptance ok ""` 会写入空目标并导出无法回放的录制，
  而 `submit --to dev --acceptance` / `--deadline` 会把缺失值后的选项名当成目标文本。
  现 CLI 在启动组织前拒绝空白 `--submit`，公开 `Org.submit` 拒绝空白目标且不写录制，
  shell 拒绝空白目标并把选项缺值报为 `--xxx 需要参数`。新增 3 条回归用例。
- 测试支撑回归（P86）：修复 P85 合并再次引入的 `tests/support/cli.py` 重复定义
  （`process_env` / `cli_env` / `run_cli`）及其导致的 `process_env ↔ src_env` 递归，
  恢复 `ruff check` 与 CLI 测试夹具；新增环境辅助与子进程回归用例。对外产品行为不变。
- 安装前置探测（P85，issue #52）：`install.sh` 在创建 venv 前检查 `venv` / `ensurepip`；
  缺少 `python3-venv` 或 `python -m venv` 失败时立即中止，并按 Debian/Ubuntu、
  Fedora/RHEL/CentOS、Alpine、Arch、openSUSE 与 macOS 给出对应安装命令，不再落入
  “请检查网络 / pip”的通用误导提示。新增 2 条回归用例，验收记录见
  [`docs/acceptance/p85-install-venv-fail-fast.md`](docs/acceptance/p85-install-venv-fail-fast.md)。
- 修复主线合并遗留的 `tests/support/cli.py` 导出缺失（`process_env` / `cli_env` / `run_cli`），
  恢复测试夹具收集与 CLI 子进程辅助；对外产品行为不变。
- 修复 P83 合并遗留的 `tests/support/cli.py` 重复定义（`process_env` / `cli_env` /
  `free_port`）与 `project_version(root)` 默认参数缺失，避免测试夹具递归与版本读取失败；
  对外产品行为不变。

### 跨平台

- W-40 / P83 补齐跨平台矩阵：CI `test` 任务加入 `macos-latest`（Python 3.11/3.12/3.13）；
  `tests/platform` 新增 macOS `platform_name()` 与 POSIX `bash` shell 分支单测；新增
  `tests/platform/test_powershell_syntax.py`，在任意装有 `pwsh` / `powershell` 的环境解析
  6 个 Windows 入口脚本，无 PowerShell 时明确跳过；平台验收看板新增 PS-11 行并更新
  Linux / Android 证据，详见 [`docs/acceptance/p83-xplat-macos.md`](docs/acceptance/p83-xplat-macos.md)。
- 修复 P70 测试工具重构遗留：`tests/support/http.py` 复用 `cli.free_port`、
  `tests/support/cli.py` 的 `run_cli` 参数与调用点对齐、`tests/cli/test_http_api.py`
  恢复 `threading` / `wait_for_approval` 导入与 `record_dir`，使全量测试恢复绿色。

## [1.2.1] - 2026-12-14

本版本对外说明见 [v1.2.1 发布说明](docs/release-notes/v1.2.1.md)。

### 当前基线

- 全量测试 `811 passed, 4 skipped`，MVP 功能点覆盖 `51/51`；各迭代的历史计数保留在下方条目中。

### 测试

- 长稳回归与测试支撑修复（P82）：恢复 P70 合并残留的 `tests/support` 单一 `free_port`
  与 `run_cli(env_extra=...)`，补齐 HTTP API 测试导入与 `record_dir`；新增 20 轮连续任务
  闭环后确定性回放的长稳用例，并修正 I2 跨仓用例的 lint 与 tracekit 二进制探测。全量测试
  `810 passed, 4 skipped`。验收记录见
  [`docs/acceptance/p82-par-stability.md`](docs/acceptance/p82-par-stability.md)。

- 损坏录制元数据的拒绝边界（P77）：新增 15 条异常注入用例，覆盖任务快照状态/打回次数/
  失败原因损坏、预算 `agents` / `total` 形状与 `used` / `limit` 类型损坏，以及模型回合
  `action` 缺失或未知。`load_recording` 在回放/对比前以 `invalid_recording` 指出具体路径，
  不再静默忽略、降级为 `replay_diverged` 或抛出未捕获异常；合法录制与缺少 `tasks` /
  `budget` 的旧录制行为不变。全量测试 `795 passed, 4 skipped`。验收记录见
  [`docs/acceptance/p77-stability.md`](docs/acceptance/p77-stability.md)。

- 并发/异常注入边界与压测（P71）：新增 9 条边界用例，覆盖限流并发配额与窗口 cutoff、
  原子 JSON 并发写入与序列化失败、调度事件崩溃/异常处理器嵌套崩溃/停止后命令、并发接受
  同一邀请只加入一次，以及 8 个并发 HTTP 请求在单配额下只有一个 202。小规模压测记录在
  [`docs/benchmarks.md`](docs/benchmarks.md) 第 15 节：`task-direct` 0.222ms、
  `task-pm` 0.370ms（p50），8 会话吞吐 2992.71 tasks/s；只新增测试与文档，不改产品代码。
  验收记录见 [`docs/acceptance/p71-load-iter.md`](docs/acceptance/p71-load-iter.md)。

- harness / API 测试支撑去重（P76）：`OrgHarness` 的四个等待方法共用非空等待与状态校验
  辅助函数，回放/对比用例共用 `ForbiddenModel`，`tests/support` 的 `free_port` 与审批轮询
  `wait_for_approval` 各保留一份实现。新增 9 条自检，其中一条逐项比对 harness 的状态、
  错误码与原因码是否仍与 `platoon.errors` 一致。对外行为与 harness 契约不变，全量测试
  `780 passed, 4 skipped`；同时清理 `httpapi.py` 两个未使用的渲染导入，恢复 `ruff` 绿色。
  验收记录见
  [`docs/acceptance/p76-harness-api-dedup.md`](docs/acceptance/p76-harness-api-dedup.md)。

### 新增

- I2 标准接口（P82）：新增公开 `GET /healthz`（`{ok,status,uptime,version}`）与
  `GET /version`；`GET /metrics` 的 JSON / Prometheus 文本新增 HTTP 观测
  `requests_total`、`errors_total`、`latency_ms_p99`（Prometheus 为 `platoon_*` 前缀）；
  `GET /api/trace/tail` 返回 tracekit NDJSON 尾部，未开启 trace 时为空文本。新增
  [`docs/integration-registry.md`](docs/integration-registry.md) 登记组合服务与
  互不冲突的默认端口；环境变量支持 `PLTN_*` 新前缀并兼容历史 `PLATOON_*`。同时修复
  `tests/support` 合并回归并补回归用例，验收记录见
  [`docs/acceptance/p82-i2-standard-interfaces.md`](docs/acceptance/p82-i2-standard-interfaces.md)。
- 编排自举（W-I1）：组织声明新增可选 `engine`，把非 `scripted` 角色的决策交给
  agent-runtime 执行；启动检查引擎可达性与凭据，运行期引擎失败只影响当前任务，
  每次调用按微美元计入预算并保留引擎 `X-Trace-Id`。导出录制新增 `trace` 索引，
  合并 platoon 与引擎的 tracekit NDJSON 事件、来源目录与 trace id；未开启 trace 时
  索引为空但导出仍成功。对应 F-AGENT-010 / F-REC-004，场景见
  [`docs/specs/integration-scenarios.md`](docs/specs/integration-scenarios.md)，验收用例
  见 `tests/e2e/test_integration_engine.py`。
- 指标告警判定（P70）：`GET /metrics` 的 `alerts` 字段、Prometheus 文本与 `/dashboard`
  告警区块使用同一份固定阈值，对审批积压、预算利用率与终态任务失败率给出正常 / 警告 /
  严重状态，并附带当前值、阈值与 `docs/OPS.md` 排查入口。失败率在终态样本少于 5 个时
  只展示比例、不升级为告警；告警摘要只包含计数与比例，不返回任务目标、交付物或模型上下文。
  对应 F-COMM-006，见 [`docs/acceptance/p70-alerts-ux.md`](docs/acceptance/p70-alerts-ux.md)。
- HTTP 与 CLI 审批接管支持指定成员身份（P70）：`POST /approvals/<id>/takeover` 可带可选
  `actor`，`platoon takeover ... --as <member>` 会把成员名放进请求体；服务端按该成员校验
  `task.takeover` 权限并写入审计。省略 `actor` 时继续使用默认 owner，旧客户端行为不变。
  对应 F-COMM-004 / F-CLI-011，场景见
  [`docs/specs/http-approval-scenarios.md`](docs/specs/http-approval-scenarios.md)。
- 告警两级阈值落地（P76）：`GET /metrics` 的每条告警新增 `warning_threshold` 与
  `critical_threshold`，`threshold` 保持为本次命中的阈值；Prometheus 文本新增
  `platoon_alert_warning_threshold` / `platoon_alert_critical_threshold`，面板用“警告 / 严重”
  一列同时展示两级阈值。对应 F-COMM-006，场景见
  [`docs/specs/alert-scenarios.md`](docs/specs/alert-scenarios.md)。
- 成员审批 UX 打磨（P76）：`platoon approvals` 的人类可读输出改为按任务列出 ID、状态、
  打回次数、原因摘要、三种决策与可直接执行的 `takeover` 命令，并提示 `--as <成员>` 归因；
  `/dashboard` 的待审批表新增“下一步”命令列。`--json` 与 HTTP 字段保持兼容。对应
  F-CLI-011 / F-COMM-004，场景见 [`docs/specs/cli-scenarios.md`](docs/specs/cli-scenarios.md)。

### 修复

- 测试支撑合并回归（P70）：恢复被 P69 去重合并覆盖的 `tests/support` 共享入口与
  `serve_org` / `request_*` 调用点，修复 `test_http_api` 等模块的导入与 `Popen` 参数错误；
  对外行为不变。
- 主线回归修复（P-iter A）：恢复 `test_http_api` 缺失的 `record_dir` 夹具，清理合并后
  重复导入，把 Prometheus / 面板渲染拆到 `metrics_render.py`（`httpapi.py` 1037 → 790 行），
  并同步当前测试计数与发布说明链接；对外行为不变。见
  [`docs/acceptance/p-next-regression.md`](docs/acceptance/p-next-regression.md)。

### 重构

- 合并重复的指标渲染模块（P76）：删除并行合并遗留的 `_http_views.py`，统一由
  `metrics_render.py` 提供 Prometheus 文本与面板渲染，清理 `httpapi.py` 的未使用导入；
  对外行为不变，`ruff check` 恢复绿色。
- 最大模块拆分与模块健康度检查（P75）：把 1285 行的 `membership.py` 拆成
  `_membership_policy.py`（角色/权限矩阵）、`_membership_model.py`（成员与邀请模型）、
  `_membership_audit.py`（审计追加式日志）与 `_membership_store.py`（快照与文件锁）四个
  私有模块；`platoon.membership` 保留全部公开导入路径，权限矩阵、错误码、审计格式与
  CLI/HTTP 行为不变。新增 `tools/check_health.py`，单模块超过 1000 行即失败，并接入
  `scripts/check.sh`、`scripts/check.ps1` 与 CI。全量测试 `749 passed, 4 skipped`。
- 修复测试支撑模块合并回归（P75）：统一 `tests/support` 包的 `cli` / `io` / `http`
  导出，恢复被并行合并覆盖的 `write_spec`、`json_stdout`、`assert_no_traceback`、
  `run_command`、`project_version` 等辅助函数与 HTTP 服务 fixture；只影响测试代码。
- 测试基础设施去重（P69）：把 CLI 子进程运行、文本写入、管道读取与 `PYTHONPATH`
  构造从 14 个测试模块抽到 `tests/support/`，对外行为与测试语义不变。
  全量测试 `726 passed, 4 skipped`。

### 新增

- API 套件性能基准复跑（P70）：在 `e59a77f` 上重跑 spec / decision / pipeline / e2e 与
  CLI 冷启动的 3×5 矩阵，并做两组同负载交替 A/B（对照 `1f765b3` 与 `46817c9`）。
  API 关键路径 p50 比值 0.97–1.05，CLI 冷启动相对第 13 节 0.992、相对第 12 节 1.064，
  均低于 10% 回归线；未发现需要修复的性能回归，不修改产品代码。
  见 [`docs/benchmarks.md`](docs/benchmarks.md) 第 14 节与
  [`docs/acceptance/p70-perf.md`](docs/acceptance/p70-perf.md)。
- 主线端到端 CLI 回归（P69）：安装后的 CLI 新增 3 条产品旅程，覆盖待审批录制回放、
  人工取消审批后的父子任务回放，以及声明、启动、回放与远程审批错误路径。错误路径统一
  返回稳定错误码、给出下一步提示且不泄露 traceback。见
  [`docs/acceptance/p69-mainline-iter.md`](docs/acceptance/p69-mainline-iter.md)。
- 监控指标 API 与面板（P64）：新增 `Org.metrics()` 聚合任务状态、终态失败率、审批积压与
  打回次数、角色状态、预算用量与监督状态；`GET /metrics` 默认返回 JSON，
  `?format=prometheus` 直接输出 Prometheus 文本，`GET /dashboard` 提供每 30 秒自动刷新的
  HTML 监控页。两者与其它接口共享 Bearer 鉴权，非法 `format` 返回 `400 invalid_request`，
  非 GET 方法返回带 `Allow: GET` 的 `405 method_not_allowed`。指标只包含计数与摘要，
  不返回任务目标、交付物或模型上下文。对应 F-COMM-005，见
  [`docs/acceptance/p64-monitor-metrics.md`](docs/acceptance/p64-monitor-metrics.md)。
- 远程审批 CLI（P67）：新增顶层 `platoon approvals` 与 `platoon takeover`，直接连接运行中的
  `platoon serve`，不需要先进入 `platoon run` 的交互式 shell。`approvals` 列出等待人工接管的
  任务；`takeover <id> <continue|deliver|cancel> [payload]` 执行接管，`deliver` 的 payload 按 JSON
  解析。`--url` / `--token` / `--timeout` 支持命令行参数与 `PLATOON_API_URL` /
  `PLATOON_API_TOKEN` 环境变量，`--json` 输出与服务端响应一致；服务端稳定错误码和提示原样呈现，
  连接失败为 `cli_error`（退出码 `1`）。对应 F-CLI-011，见
  [`docs/acceptance/p67-remote-approval-cli.md`](docs/acceptance/p67-remote-approval-cli.md)。
- 审批 / 回放 HTTP API 契约快照（P63）：`tests/contract/http_api_snapshot.json` 记录 11 个端点
  的请求/响应 schema，并冻结 `state` / `decision` / `role` / `invitation status` / 错误码枚举；
  13 条成功路径、13 条错误路径以及真实组织“审批 → 接管 → 导出录制 → 回放”的 task 快照复用同一份
  契约。方法不允许时的 `Allow` 头、错误信封 `status` 与 `Cache-Control: no-store` 一并纳入守护。
  见 [`docs/acceptance/p63-contract-audit.md`](docs/acceptance/p63-contract-audit.md)。
- CLI/HTTP 错误码与退出码边界契约（P64 并行线）：新增
  `tests/contract/cli_http_boundary_snapshot.json` 与
  `tests/contract/test_cli_http_boundary_contract.py`，把错误码目录冻结成 golden 矩阵
  （35 个错误码的 `scope` / `exit_code` / `http_status`），锁定退出码闭集
  `0/1/2/3/130`、HTTP 状态闭集、11 条路由的 `Allow` 方法表，以及 CLI 成功/参数错误/
  运行期错误、HTTP 鉴权、查询整数、未知路由与超限请求体的边界行为。见
  [`tests/contract/test_cli_http_boundary_contract.py`](tests/contract/test_cli_http_boundary_contract.py)。
- 发布后监控指标（P64）：新增 [`docs/OPS.md`](docs/OPS.md)，把 `/health`、`/approvals`、
  `/usage`、`/tasks/<id>`、成员审计、录制与 tracekit 事件整理成可采集的指标清单，给出
  审批积压、预算利用率、任务失败率、回放分叉与性能基线的初始告警线、采集脚本、仪表盘布局
  和发布后 0–1h / 1–24h / 7d 检查清单。当前版本没有内置 `/metrics`，指标由外部采集器从现有
  端点与文件换算，边界在第 8 节明确列出。

### 修复

- 已知 TODO 收敛（P69）：`Org.takeover` 与 HTTP 渠道共用 payload 规则，`continue` 拒绝缺失、
  空串或非字符串指示，`deliver` 拒绝缺失 payload；组织 `stop()` 后的 `submit` / `cancel` /
  `takeover` / `publish` 返回稳定 `invalid_state`，不再把调度器内部错误抛给调用方。
  全量测试 `737 passed, 4 skipped`，MVP `51/51`。
  见 [`docs/acceptance/p69-mainline-iter.md`](docs/acceptance/p69-mainline-iter.md)。
- 新用户上手图文教程与文档一致性（P65-par-ux）：恢复被合并覆盖的 `platoon --help`
  “远程审批”分组（`approvals` / `takeover`），修正用户指南中“远程审批必须在交互式 shell
  中执行”的过时说明，教程第 4 篇的远程审批示例改为先通过 `POST /tasks` 提交任务、显式
  传递令牌，并补上顶层命令的完整闭环；README / 用户指南 / 路线图的测试计数与 MVP 覆盖
  同步为 `734 passed, 4 skipped`、`51/51`。全量测试 `734 passed, 4 skipped`。
  见 [`docs/acceptance/p65-par-ux.md`](docs/acceptance/p65-par-ux.md)。
- 新用户上手与文档一致性复走（P64-par-docs）：交互式 shell 的 `quit` / `exit` / 管道 EOF
  现在与 `stop` 一样先停止组织再导出录制，未结束任务稳定写为 `cancelled/org_stopped`，
  不再留下 `running/null` 的假象；README / QUICKSTART 的默认 `launch.sh` 示例改为显式加载
  `examples/demo/turns.yaml`，避免 `submit` 后任务停在运行中；教程与 FAQ 补充
  `takeover deliver` 的 JSON 必须加单引号的说明。`platoon --help` 增加成员管理分组，顶层
  `run` 示例补 `--submit`，`run --help` 显示 `--wait` 默认 5 秒。全量测试
  `681 passed, 4 skipped`。见
  [`docs/acceptance/p64-par-docs.md`](docs/acceptance/p64-par-docs.md)。
- CLI+API 全链路产品验收（P66）：人工 `takeover cancel` 审批中的子任务后，系统现在会向
  发起方 agent 发送 `task_cancelled`，父任务不再永久停在 `running`；发起方对已取消子任务的
  `accept` 返回可处理的 `task_already_ended`，不会打断后续回合。`--submit --wait` 的
  `approval_required` 提示改为明确指向交互式 shell，并说明进程退出后任务状态不保留。同步
  修正教程中过时的审批提示示例与 `invitation_exists` / `member_exists` 的错误码说明。
  全量测试 `680 passed, 4 skipped`。见
  [`docs/acceptance/p66-cli-api-acceptance.md`](docs/acceptance/p66-cli-api-acceptance.md)。
- API 全流程产品验收（P65）：修复失败的人类操作仍被写入录制、回放时触发调度器
  panic 却报告 `verified=true` 的问题；`replay` / `compare` 现在把调度器捕获到的异常
  报为 `replay_diverged`。多成员组织中成员发起的任务成功交付后直接 `succeeded`，
  不再停在无人验收的 `delivered`；人工 `takeover deliver` 审批中的子任务后会通知
  发起方 agent，发起方对已完成子任务的 `accept` 变为幂等确认，父任务不会停在
  `running`。全量测试 `678 passed, 4 skipped`。见
  [`docs/acceptance/p65-acceptance.md`](docs/acceptance/p65-acceptance.md)。

### 测试

- 发布收口回归（P68）：新增 3 条边界用例。回放侧覆盖“录制停在待审批”和“人工取消审批子任务
  后父任务失败、子任务取消”两种状态，确认回放不调用模型且完整保留审批结果；HTTP 侧覆盖
  `cancel` 忽略可选 payload、取消后任务详情不再残留 `approval`、重复接管返回
  `task_already_ended`。全量测试同步为 `726 passed, 4 skipped`。
  见 [`tests/e2e/test_rec.py`](tests/e2e/test_rec.py) 与
  [`tests/cli/test_http_api.py`](tests/cli/test_http_api.py)。
- 新用户上手与文档一致性（P64-par-docs）：新增
  `test_shell_quit_exports_unfinished_tasks_as_cancelled`，守住 shell `quit` / EOF 自动导出
  必须先停止组织；CLI UX 用例增加成员管理 help 分组、顶层 `--submit` 示例与 `--wait` 默认值断言。
  全量测试同步为 `681 passed, 4 skipped`。
  见 [`docs/acceptance/p64-par-docs.md`](docs/acceptance/p64-par-docs.md)。
- CLI+API 全链路验收（P66）：新增 `test_F_SUP_003_g_cancelling_approval_unblocks_the_parent_task`
  与 `test_F_COMM_004_takeover_cancel_unblocks_the_parent_task`，分别从 e2e 与真实 HTTP
  子进程验证“人工取消审批子任务后父任务能继续”；加强 `F-TASK-006` 与 CLI 审批提示断言。
  全量测试同步为 `680 passed, 4 skipped`。
  见 [`docs/acceptance/p66-cli-api-acceptance.md`](docs/acceptance/p66-cli-api-acceptance.md)。
- 审批 HTTP 回归加固（P64）：新增 7 条用例覆盖空审批列表、`/approvals` 与接管路径鉴权、
  空/非法 JSON、非对象请求体、缺失或非法 `decision`、非字符串 `continue` payload、取消后
  审批清空、终态重复接管、deliver 标量 payload 包装，以及 PUT / PATCH / DELETE / OPTIONS
  的稳定 JSON 405 与 `Allow` 头。修复 `tests/bench/test_bench_thresholds.py` 合入后丢失
  `import os` 导致的 20 个 fixture setup error。全量测试同步为 `718 passed, 4 skipped`。
  见 [`docs/acceptance/p64-monitor-metrics.md`](docs/acceptance/p64-monitor-metrics.md)。
- 发布加固与守卫整合（P63）：把 P61 发布后基准的 9 条关键路径中位数纳入 P62 阈值校验，
  要求阈值不低于已发布观察线且至少保留 2× 余量；新增阈值闭区间、冷启动 3× 严格边界、
  参数缺失/错误、重复与非有限阈值 5 条守卫边界用例。新增
  `tests/release/test_release_checklist_scripts.py`，从 `install.sh` / `install.ps1` /
  `rolling_upgrade.py --help` 读取真实选项，对照 RELEASE、ROLLING-UPGRADE 与发布检查单，
  并修正安装/升级示例仍引用 `1.0.0` 的版本漂移。全量测试同步为
  `632 passed, 4 skipped`。见 [`docs/acceptance/p63-release-hardening.md`](docs/acceptance/p63-release-hardening.md)。
- 热路径性能阈值断言（P62）：把基准观察线变成默认随 `pytest` 执行的回归保护。新增
  `tests/bench/test_bench_thresholds.py` 与 `tests/bench/thresholds.json`，覆盖 spec /
  decision / pipeline / e2e / CLI 共 19 个场景；阈值相对当前中位数保留约 8–120 倍余量，专门拦截
  “调度器回到固定轮询”“快照缓存失效”“解析器退化为多次扫描”等数量级退化。断言会在超限时
  打印场景、实际中位数、阈值倍数与排查提示，并忽略明显的首样本冷启动。全量测试同步为
  `622 passed, 4 skipped`。见 [`docs/acceptance/p62-perf-guard.md`](docs/acceptance/p62-perf-guard.md)。

### 文档

- 平台安装到首次抓包产品验收（P70）：在 Termux aarch64 容器中真实走通
  `install.sh` 安装 smoke → `platoon --version` → 首次 run → 录制/trace 抓取 → replay，
  安装 smoke 4/4、trace 33 条事件、`verified: true`；Windows 6/6 `.ps1` 语法解析通过，
  真实整机安装仍为 `NOT RUN`。输出
  [`docs/acceptance/p70-docs.md`](docs/acceptance/p70-docs.md) 与
  [`docs/acceptance/p70-docs-screenshots.md`](docs/acceptance/p70-docs-screenshots.md)
  （Windows W-01 ～ W-08、Android A-01 ～ A-08）。修复 README 首次运行缺少 Windows 等价命令、
  PLATFORMS Termux 一键安装未文档化，并同步当前计数为 `739 passed, 4 skipped`。
- 发布收口一致性（P68）：README 的验收入口补齐 P63 契约审计、P64-par-bench、P64-par-contract
  与 P67；README、用户指南、ROADMAP 同步当前 `726 passed, 4 skipped`、MVP `51/51` 与功能点
  `85`。CHANGELOG 合并重复分类，并为近 5 个迭代（P63、P64、P65、P66、P67）补齐可追溯入口。
- 平台验收看板刷新（P65-par）：在 `main@1f765b3` 上复跑 Linux 全量与 `tests/platform`、
  Termux aarch64 的 platform 测试及 demo 回放，以及 PowerShell 6 个入口的语法解析；
  刷新 [`docs/cross-platform.md`](docs/cross-platform.md)，新增 PS-01 ～ PS-10 平台 smoke
  清单与 `PASS` / `PARTIAL` / `BLOCKED` / `NOT RUN` 状态词，真实 Windows 整机仍标
  `BLOCKED`。新增 `tests/contract/test_platform_smoke_contract.py` 固定清单 ID、证据要求与
  “无 runner 不得标 PASS”的边界。全量测试 `734 passed, 4 skipped`。见
  [`docs/acceptance/p65-par-board.md`](docs/acceptance/p65-par-board.md)。
- 并行基准复跑（P64）：`p64-par-bench` 在 P65 / P66 合入后的 `46817c9` 上以 3 轮 ×
  每场景 5 样本独立复跑 spec / decision / pipeline / e2e 与 CLI 冷启动，未发现可复现回归；
  `task-throughput` 约 4612 tasks/s，CLI 冷启动约 28.9ms。结果写入
  [`docs/benchmarks.md`](docs/benchmarks.md) 第 12 节，作为第 11 节的交叉验证；数字只作
  同机观察线，不升级为目标机或跨机器承诺。见
  [`docs/acceptance/p64-par-bench.md`](docs/acceptance/p64-par-bench.md)。
- 发布后基准刷新（P64）：按 P61 相同的 3 轮 × 每场景 5 样本，在 `d9e126d` 上刷新
  spec / decision / pipeline / e2e / CLI 基准；任务链路、CLI 与微基准均在 P61 的同一量级，
  `task-throughput` 约 3626 tasks/s、CLI 冷启动约 30.6ms，未发现可复现回归。见
  [`docs/benchmarks.md`](docs/benchmarks.md) 第 11 节。
- 新用户走查与核心场景图文（P60）：按 README 快速开始实测安装、demo、run、replay、compare、
  shell、HTTP 与成员流，修正成员/审计命令的 `--record-dir` 一致性偏差；新增
  [`docs/tutorial/04-members-and-approval.md`](docs/tutorial/04-members-and-approval.md)
  与 [`docs/tutorial/05-replay-and-compare.md`](docs/tutorial/05-replay-and-compare.md)，
  含邀请状态图、人工审批时序图与回放/对比流程图；配套新增
  `examples/tutorial/approval-org.yaml`、`approval-turns.yaml` 与 `replay-alt-turns.yaml`。
  见 [`docs/acceptance/p60-ux-docs-iter.md`](docs/acceptance/p60-ux-docs-iter.md)。
- 发布后验收与基准刷新（P61）：在 v1.2.0 正式发布基线 `4911658` 上跑通邀请、审批、回放
  三大用户流，统一 e2e 套件 4/4 子套件通过，`tests/acceptance` 34 通过 / 3 跳过，
  全量 `600 passed, 4 skipped`；同时按 3 轮 × 每场景 5 样本刷新性能基准，未发现可复现
  回归。见 [`docs/acceptance/P61.md`](docs/acceptance/P61.md) 与
  [`docs/benchmarks.md`](docs/benchmarks.md) 第 10 节。
- 新用户视角完整走查（P62）：从空环境安装到首跑、验收闭环、成员邀请、人工审批、回放/对比
  与 HTTP 渠道逐项实测，按严重度记录 3 个 P2 / 3 个 P3；全量 `600 passed, 4 skipped`。
  见 [`docs/acceptance/p62-ux-walkthrough.md`](docs/acceptance/p62-ux-walkthrough.md)。

## [1.2.0] - 2026-12-13

对外发布说明见 [v1.2.0 release notes](docs/release-notes/v1.2.0.md)。

### 新增

- 发布定稿（P59）：把 v1.2.0 从发布候选定稿为正式发布，统一版本号、CHANGELOG、
  发布说明、发布检查清单与 README 安装指引；修复合入后 `httpapi` 丢失
  `ERROR_CATALOG` 导入导致模块无法加载的回归。见
  [`docs/acceptance/p59-release-finalize.md`](docs/acceptance/p59-release-finalize.md)。

- GA 验收边界加固（P58）：成员流脚本补重复邀请 `member_exists`、非法角色/ttl、未知成员
  改角色、分页越界 offset/无命中查询、重复/未知撤销；审批旅程固定
  `accepted → running → delivered → running → delivered → succeeded` 事件序列，并把 `t2`
  子集回放与未知任务过滤纳入断言；发布回放验收新增重复回放一致性、缺失/结构缺失/空录制
  与未知任务五条边界检查。新增发布回放验收与成员脚本缺失 CLI 的 acceptance 回归，全量
  测试同步为 `561 passed, 4 skipped`。见
  [`docs/acceptance/p58-ga-acceptance.md`](docs/acceptance/p58-ga-acceptance.md)。
- 发布物校验（P56）：新增 `scripts/verify_artifact.py`，从 `dist/` 定位与
  `pyproject.toml` 版本一致的 sdist，校验 tarball 可完整读取、无绝对路径/盘符/`..`
  成员、单一 `platoon-<version>/` 顶层目录，并核对文件名、`PKG-INFO`、归档内
  `pyproject.toml` 与 `__version__` 的版本一致；支持 `--sha256` 校验与 `--json`
  摘要。新增 `tests/release/test_release_artifact.py` 12 条边界用例，并把校验接入
  `scripts/rehearse_release.py` 的 `build → artifact → wheel` 顺序。见
  [`docs/acceptance/p56-release-ops.md`](docs/acceptance/p56-release-ops.md)。
- 升级/回滚边界回归（P56）：`tests/release/test_rolling_upgrade.py` 新增 4 条用例，
  覆盖首次上线无 `previous` 时拒绝回滚、暂存版本缺失时回滚已切换节点、`current`
  指向已删除版本时 `status` 降级、以及多节点部分回滚失败仍完成可回滚节点。见
  [`docs/acceptance/p56-release-ops.md`](docs/acceptance/p56-release-ops.md)。
- 迭代记录补齐（P56）：核对 `origin/main` 最近三次已合入迭代（P52 稳定性、P54 CLI
  拆分、P55 基准复跑）的 CHANGELOG 条目与验收链接，并补入本轮 P56 记录；测试计数
  同步为 `558 passed, 4 skipped`。
- 错误码目录与契约自检（P33）：`platoon errors [--category <分类>] [--json]` 统一列出全部对外
  错误码的分类、CLI 退出码、HTTP 状态码与一行说明；`--json` 固定返回
  `{"version", "total", "errors"}`。CLI 退出码与 HTTP 状态映射改由同一份目录派生，契约错误码集合
  不再手工维护；用户指南新增 6.6 错误码目录表，并由 `tests/cli/test_cli_error_catalog.py` 守住
  目录、映射与文档三方一致。对应 F-CLI-010，见
  [`docs/acceptance/p33-cli-contract.md`](docs/acceptance/p33-cli-contract.md)。

### 变更

- 最大模块拆分（P54）：`src/platoon/cli.py` 从 1277 行拆为入口/`run` 命令与
  `cli_parser`（参数解析）、`cli_common`（退出码、错误提示、渲染与共享工具）、
  `cli_commands`（其余子命令）、`cli_shell`（交互 shell）四个职责模块。`platoon.cli`
  继续 re-export 原有符号，CLI 参数、输出、退出码与测试导入方式均不变。见
  [`docs/acceptance/p54-refactor-iter.md`](docs/acceptance/p54-refactor-iter.md)。
- 性能基准复跑（P55）：在 P52 稳定性扩展合入后按 3 轮 × 每场景 5 样本复跑 spec / decision /
  pipeline / e2e 与 CLI 冷启动，并与 P52 前 `a2cc8df` 同机交替对比。未发现可复现回归：
  `task-direct` 约 0.245ms、`task-pm` 约 0.417ms、`task-throughput` 约 3086 tasks/s，
  均在同机基线噪声范围内；`docs/benchmarks.md` 第 8 节已刷新。见
  [`docs/acceptance/p55-bench-refresh.md`](docs/acceptance/p55-bench-refresh.md)。

### 修复

- v1.2.0 发布候选产品验收（P58）：修复 P57 与 P33 合入后的语义回归。恢复
  `cli_common` 的退出码 re-export，保留 `EXIT_*` 的既有导入路径；把 P57 新增的
  `method_not_allowed` / `internal_error` 登记进 `ERROR_CATALOG`，让 HTTP 状态码继续由
  错误码目录派生，避免回落为 `400`；`httpapi` 删除重复的手工状态映射。用户指南 6.6
  补齐两个新错误码行，README / 用户指南计数同步、MVP `50/50`。见
  [`docs/acceptance-p58.md`](docs/acceptance-p58.md)。
- 回放临时目录清理用例（P57）：`test_replay_and_compare_clean_up_temporary_directories`
  改为在 `tmp_path` 下隔离 `tempfile.tempdir`，避免共享 `/tmp` 中其他并发测试/进程
  创建同名 `platoon-replay-*` / `platoon-compare-*` 目录时把清理断言误判为失败。
- 回放稳定性扩展（P52）：识别系统时钟向前/向后跳变，不再把仍在推进的回放误判为
  “未在限定时间内到达终点”；超时改为按实际进展重置（真正卡住仍会失败）。回放与回放对比
  的临时目录改为在 `Org.stop()` 后清理，避免并发回放长期累积 `platoon-replay-*` /
  `platoon-compare-*`。新增 9 条稳定性用例，覆盖并发回放、回放与对比并发、源录制断连、
  半份录制恢复、时钟跳变与真实停顿，见
  [`docs/acceptance/p52-stability-iter.md`](docs/acceptance/p52-stability-iter.md)。
- 回放对比稳定性（P51）：`compare()` 的静止判定不再只看调度器空闲 20ms，而是同时要求
  录制中已到期（`after_seq <= current_seq`）的人类操作全部注入，避免回放首个 tick 尚未
  开始时被误判为“回放完成”（W-73 复测中的偶发竞态）。新增确定性回归
  `tests/unit/test_compare_drive.py`，见
  [`docs/acceptance/p51-replay-stability.md`](docs/acceptance/p51-replay-stability.md)。

### 改进

- 性能基准刷新与审计路径修复（P54）：在 `p54-bench-refresh` 上基于 `8d5d695` 复跑全量基准，
  并与 P41 的 `a5225ea` 基线交替对照。修复成员审计持久化在并发/长会话下的回归：读取路径
  不再为每次权限检查获取文件锁并刷新 sidecar；未变化的 sidecar 跳过重复读取；审计 flush
  从尾部收集未落盘条目并使用追加式文件描述符，避免 O(N²) 历史扫描。审计追加中位约
  5.3k → 46.7k records/s（约 8.9×），`task-direct` 中位 -23.1%、`task-pm` -14.0%、
  吞吐 +24.5%，50 路并发同轮 A/B 方向一致更快。未发现超过 10% 的真实回归，任务计数同步为
  `542 passed, 4 skipped`。见 [`docs/benchmarks.md`](docs/benchmarks.md) 第 8 节与
  [`docs/acceptance/p54-bench-refresh.md`](docs/acceptance/p54-bench-refresh.md)。

## [1.1.0] - 2026-12-13

对外发布说明见 [v1.1.0 release notes](docs/release-notes/v1.1.0.md)。

### 新增

- 新用户走查与 CLI 示例校验（P50）：按 README → QUICKSTART → tutorial 实测安装、首跑与
  核心场景，修正 4 处可见输出偏差（`validate` 摘要漏 `members`、demo 快照漏 `progress`、
  返工回放摘要漏事件计数，以及对应说明）；`tests/cli/test_cli_usage_examples.py` 现在
  实际执行 `serve`（临时端口探测 `/health`）与 `invitations` 示例，14 个 CLI 子命令都有
  可执行示例守护。全量 `529 passed, 4 skipped`。见
  [`docs/acceptance/p50-ux-docs.md`](docs/acceptance/p50-ux-docs.md)。
- 发布定稿（P50）：版本统一提升为 `1.1.0`，CHANGELOG 覆盖 P43～P49，新增
  [`docs/release-notes/v1.1.0.md`](docs/release-notes/v1.1.0.md)；逐项核对安装器 smoke、
  CLI 帮助与示例、README 安装→首次运行路径、sdist/wheel 构建与干净 venv 安装。见
  [`docs/acceptance/p50-release-finalize.md`](docs/acceptance/p50-release-finalize.md)。
- GA 候选回归（P49）：对 P45/P46/P48 的成员管理闭环做发布前回归，全量 `528 passed, 4 skipped`，
  `journey_e2e.py` 5/5、`smoke_e2e.py` 4/4、`members_e2e.py` 8/8 全部通过；按 README 实测
  `install.sh` → `platoon --version` → `demo.sh` → 最小 `run`/`replay` 路径。修复被 p46
  重合并覆盖的 P48 验收记录（ROADMAP、CHANGELOG、`tests/acceptance/README.md` 第 17 条路径），
  并在 README 澄清版本化 Python 不在 `PATH` 时的安装行为。见
  [`docs/acceptance/p49-ga-rc.md`](docs/acceptance/p49-ga-rc.md)。
- 产品验收迭代（P48）：以“安装 → 配置 → 运行 → 报告”视角跑通 `journey_e2e.py`（5/5 阶段）、
  `smoke_e2e.py`（4/4）与 `members_e2e.py`（8/8），并修复验收脚本的两个断点：安装失败或
  `--platoon` 指向不存在的入口时，`journey_e2e.py` / `smoke_e2e.py` 会直接抛
  `FileNotFoundError` traceback 且不产出报告。现在两者的子进程执行统一捕获超时与
  `OSError`，退出码 `1`、无 traceback、报告仍落盘并写明失败阶段。新增
  `tests/acceptance/test_acceptance_script_edges.py` 两条边界用例，见
  [`docs/acceptance/p48-acceptance-iter.md`](docs/acceptance/p48-acceptance-iter.md)。
- CLI 子命令示例校验（P48）：14 个 CLI 子命令的 `--help` 示例统一改用仓库内真实文件
  （`examples/demo/*`、`examples/tutorial/*`），新增 `tools/check_cli_examples.py` 校验示例
  可解析、子命令匹配、引用路径存在，并接入 `scripts/check.sh` / `scripts/check.ps1` / CI；
  新增 `tests/cli/test_cli_usage_examples.py`，实际执行 `validate` / `run → replay` /
  `compare` / `permissions` 与 `members → invite → accept → role → audit → invite → revoke →
  remove` 流程。见 [`docs/acceptance/p48-docs-iter.md`](docs/acceptance/p48-docs-iter.md)。
- 成员流端到端验收（P46）：新增 `scripts/members_e2e.py`，用真实 CLI 子进程与 HTTP 请求串起
  “写组织 → 启动服务 → 签发邀请 → 浏览器接受页 `303` → 改角色/越权/最后 owner 审计 →
  CLI/HTTP 分页筛选 → 已接受 `409` / 过期 `410` / 撤销 `409` / 未知 `404` → 停止并检查日志脱敏”。
  脚本支持 `--source`（源码树快速运行）、`--install`（临时 venv 执行 `install.sh`）与
  `--platoon`（复用已安装 CLI），`--json` 输出机器摘要，默认生成
  [`docs/acceptance/p46-members-e2e.md`](docs/acceptance/p46-members-e2e.md)；新增
  `tests/acceptance/test_members_e2e.py` 守住脚本与报告内容。目标清单与后续候选记录在
  [`docs/ROADMAP.md`](docs/ROADMAP.md)。
- 成员管理完整闭环（P45）：HTTP 渠道新增邀请接受页 `GET /invitations/<token>` 与
  `POST /invitations/<token>/accept`，浏览器可查看组织/角色/有效期并接受邀请，过期、已接受、
  已撤销分别返回 `410` / `409` / `409` 与下一步建议；`invite` / `invitations` 返回
  `accept_path`，页面响应 `no-store`，服务日志自动脱敏 token。角色变更写入可查询的
  `member.role` 审计（成功含 `from` / `to`，越权含 `requested_role`，最后 owner 保护为
  `rejected`）。`members` 与 `GET /members` 支持按角色/关键字筛选和 `limit` / `offset` 分页，
  返回 `items` / `total` / `next_offset`；CLI 新增 `--role` / `--query` / `--limit` / `--offset`。
  新增 `tests/cli/test_p45_members_ux.py` 与成员/邀请单元回归，见
  [`docs/acceptance/p45-members-ux.md`](docs/acceptance/p45-members-ux.md)。
- CLI 退出码与 stderr 契约（P42）：新增 `tests/cli/test_cli_exit_contract.py`，按 14 个子命令
  覆盖 `--help`、缺参、非法枚举/数值、契约错误、本地 IO 错误与等待超时，固定退出码
  `0/1/2/3` 和 `<code>: <reason>` 加 `提示：...` 的 stderr 格式；所有失败路径都断言不打印
  traceback。同轮清理 `CHANGELOG.md` 中 P41 合并残留的冲突标记，并在 `FEATURES.md`、
  `docs/USER-GUIDE.md` 与 `platoon --help` 中澄清：组织声明文件不存在属于
  `invalid_org_spec`（退出码 2），录制文件不存在才是 `cli_error`（退出码 1）。
- CLI 错误提示覆盖（P34）：为全部契约错误码补齐 `提示：...` 修复建议，覆盖成员/邀请、限流、
  工作区、委派、知识写入与 HTTP 渠道等此前只有错误码的路径；新增
  `tests/cli/test_cli_error_hints.py` 的 34 条端到端/分层用例，保证每个错误码至少有一条触发用例。
  用户指南新增 6.5 节“CLI 错误提示与排查”，按错误码列出触发场景与建议。见
  [`docs/acceptance/p34-error-ergonomics.md`](docs/acceptance/p34-error-ergonomics.md)。
- 安装复跑（P28）：`./install.sh --reuse` 复用已安装的 `.venv`，跳过 pip 与系统 Python 版本检查；
  适合离线、CI 缓存和重复验收。安装失败时统一给出可操作的重试提示。
- 审批可发现性（P28）：`Org.approvals()` 与交互式 `approvals` 命令列出 `awaiting_human` 任务；
  `run --submit` 等待超时且有人工审批阻塞时向 stderr 输出 `approval_required` 与接管命令。
- 跨平台支持（W-40）：Windows/PowerShell 与 Android/Termux 节点。新增 `install.ps1`、
  `scripts/*.ps1`、`scripts/check.sh|ps1` 与 [`docs/PLATFORMS.md`](docs/PLATFORMS.md)；
  工作区测试命令支持 `workspace.shell` 平台分支；CI 增加 Windows 与 Termux arm64 矩阵。
- HTTP / webhook 渠道（F-COMM-004）：`platoon serve` 提供任务提交、任务查询、健康检查与用量查询，
  支持可选共享令牌、组织限流与稳定 HTTP 错误码。
- 预算与用量明细（F-BUDGET-004）：`Org.usage()`、CLI `usage` 与 `GET /usage` 增加剩余、
  模型调用次数/成本、显式 spend 与利用率；`Org.budget()` 保持 `{used, limit}` 兼容。
- `docs/acceptance/w18-install-real.md`：真实干净环境安装 smoke 与 HTTP 渠道证据。
- CLI 功能点契约（F-CLI-001 ～ F-CLI-009）：把 `validate` / `run` / shell 查询与人工操作 /
  `export` / `recording` / `replay` / `compare` 及稳定退出码写进 `FEATURES.md`，补齐场景与
  自动化用例；`platoon validate --json` 输出机器可读摘要。见
  [`docs/acceptance/w53-cli.md`](docs/acceptance/w53-cli.md)。
- 一键发布演练（W-80）：新增 `scripts/rehearse_release.py`，把版本、可追溯性、lint、格式、类型、
  全量测试、构建、干净安装、安装 smoke 与端到端验收收敛为 `quick` / `standard` / `full` 三档，
  支持 `--only` / `--skip` / `--dry-run` / `--json` / `--report`，失败保留输出尾部并返回非零。
  见 [`docs/acceptance/w80-release-rehearsal.md`](docs/acceptance/w80-release-rehearsal.md)。
- Shell 发布演练入口（P31）：新增 `scripts/release-drill.sh`，一条命令完成 vet → test →
  build/打包 → 安装/冒烟，并在 Markdown 检查单中追加构建产物 SHA-256、工作树状态与仍需人工
  执行的外部发布动作。见 [`docs/acceptance/p31-release-drill.md`](docs/acceptance/p31-release-drill.md)。
- GA v3 候选盘点（W-82）：新增
  [`docs/coordinator/w82-ga-v3-candidates.md`](docs/coordinator/w82-ga-v3-candidates.md)，
  按“已完成 / V2 延期 / 阶段五路线图”盘点 open issues，并记录版本号与 tag 口径、审计持久化
  性能、`compare()` 偶发竞态、Windows `--reuse` 与真实模型冒烟等已知欠账，给出 GA 门槛与
  签核顺序。
- 多成员组织（W-81）：组织声明新增可选 `members`，支持 owner / admin / member 权限矩阵、
  `inv_...` token 邀请与撤销、成员移除、角色变更与最后 owner 保护；任务、取消、接管与发布
  可指定成员身份，审计日志按动作/成员/目标/结果/时间/数量查询并持久化到
  `record_dir`。新增 `platoon members` / `invitations` / `invite` / `accept` /
  `revoke` / `remove` / `role` / `audit` / `permissions` 命令与 shell 成员命令。
  见 [`docs/acceptance/w81-org-roles.md`](docs/acceptance/w81-org-roles.md)。

### 改进

- 产品上手路径验收（P47）：按“安装 → 首次运行 → 核心场景 → 故障排查”实际走查 demo、
  tutorial、交互 shell、成员筛选、邀请接受页四种状态与角色审计；README 补充版本化 Python
  不在 PATH 时的绝对路径安装方式，并把成员章节拆成“原终端邀请 → 另开终端 serve → 回原终端
  审计”，避免新用户误以为 `serve` 卡死；用户指南同步说明接受页需要另开终端。已知边界与
  后续建议见 [`docs/acceptance/p47-parallel-docs.md`](docs/acceptance/p47-parallel-docs.md)。
- 组织成员契约补测（P44）：在 W-81 基线上补齐过期邀请的查询语义（`invitations --status expired`
  无需先接受即可看到），并新增旧组织默认 `human` owner、接受者身份校验、移除成员后历史保留、
  审计按 `target` / `outcome` / `since` 过滤等回归用例，不重复实现成员模型。见
  [`docs/acceptance/p44-org-roles.md`](docs/acceptance/p44-org-roles.md)。
- 文档一致性巡检（P43）：恢复 README 被合并丢失的“2. 首次运行”章节，删除重复的手动安装引导，
  把 README / 用户指南的测试计数同步为实际的 `496 passed, 4 skipped`；新增
  `tools/check_docs.py`，检查用户旅程章节顺序、14 个子命令在命令速查表中的覆盖、两份文档的
  测试计数一致、相对链接可解析，并可在 CI 中用 `--verify-count` 对比 pytest 实际收集数。
  `scripts/check.sh`、`scripts/check.ps1` 与 GitHub Actions 已接入。见
  [`docs/acceptance/p43-docs-consistency.md`](docs/acceptance/p43-docs-consistency.md)。
- README 用户旅程重排（P38）：按“安装 → 首次运行 → 核心场景 → 故障排查 → CLI 命令速查”
  组织入口，补齐每个子命令的可复制示例与 `--help` 示例；新增 `examples/demo/team-org.yaml`
  作为成员/邀请/审计示例组织，并让 `members` / `invite` / `audit` 等子命令的帮助示例可直接运行。
- 性能基准复跑（P41）：在 P39 合入后的 `a5225ea` 上交替复跑任务吞吐、CLI 响应与安装耗时，
  `docs/benchmarks.md` 新增第 7 节；分支与基线差异均小于 10%，顺序吞吐约 3694 tasks/s，
  `task-direct` / `task-pm` 中位约 0.20 / 0.39ms，CLI `--version` 约 21.6ms，干净安装约
  3.8s。分支未修改 `src/`。见 [`docs/acceptance/p41-perf-bench.md`](docs/acceptance/p41-perf-bench.md)。
- 审计持久化性能（P39）：成员/邀请继续写 `members.json` 快照，审计改为追加式
  `record_dir/members.audit.jsonl`；纯审计动作不再重写整份成员状态，并在同一文件锁下
  跨进程读取新条目。500 条顺序任务吞吐从约 390 tasks/s 回到约 3688 tasks/s，
  `task-direct` 中位从 0.336ms 降到 0.205ms。见
  [`docs/acceptance/p39-audit-perf.md`](docs/acceptance/p39-audit-perf.md)。
- CLI 错误旅程加固（P36）：`--wait` / `--ttl` / `--limit` / `--port` 在参数层校验有限性与范围，
  非法值统一退出码 2；`serve` 端口越界不再输出 traceback，端口占用/主机解析失败给出可操作提示，
  绑定失败时先停止已启动的组织；脚本 YAML 语法错误压缩为带行/列的一行提示，文件、目录与
  `--record-dir` 错误给出场景化建议。对应 issue #49 / #50 / #51，见
  [`docs/acceptance/p36-error-journey.md`](docs/acceptance/p36-error-journey.md)。
- CLI 用户体验：`platoon --help` 按“组织与任务 / 录制与回放 / 渠道”分组并给出常用示例与退出码表，
  每个子命令的 `--help` 末尾附可直接运行的示例；错误信息在稳定错误码与原因后追加
  `提示：...` 修复建议，参数错误会指向对应子命令的帮助；退出码集中为常量，保持
  `0/1/2/3/130` 契约不变。见 [`docs/acceptance/p16-ux-polish.md`](docs/acceptance/p16-ux-polish.md)。

### 修复

- P36 健壮性收尾（P43）：复验 issue #49 / #50 / #51 后补齐剩余边界。`serve` 创建服务时
  任何异常都会先停止已启动的组织且不打印 traceback；极端但有限的 `--ttl`（如 `1e18`）
  在 argparse 阶段被拒绝，`--since` 改为 ISO 8601 参数校验，不再落到 HTTP 的
  `invalid_request`；`replay` / `compare` / `--export` / `--record-dir` 的目录与上级路径
  错误提示改为指向对应文件类型。新增 `tests/cli/test_p43_p36_regressions.py` 15 条回归。
  见 [`docs/acceptance/p43-p36-robustness.md`](docs/acceptance/p43-p36-robustness.md)。
- 安装器 pip 引导加固（P35）：`install.sh` 不再让 `python -m venv` 依赖 `ensurepip`，
  改用 `--without-pip` 创建 venv 后由新增的 `scripts/bootstrap_pip.sh` 引导 pip：
  优先 `uv pip install --python <venv-python> pip`，失败时回退 `get-pip.py`。
  修复部分 uv 管理 Python 3.12 环境中 `-m ensurepip` 退出码 1 导致安装直接中断的问题；
  两条引导路径都失败时给出可操作的网络/uv 提示。见
  [`docs/acceptance/p35-installer-robust.md`](docs/acceptance/p35-installer-robust.md)。
- 回放保留任务提交成员（W-82）：`human_actions` 记录提交 / 取消 / 接管 / 发布时的成员身份，
  回放按原成员注入，不再退化为默认 owner 导致任务 `issuer` 与消息分叉；旧录制缺少 `actor`
  时仍按默认成员回放，保持兼容。新增 `F-REC-002` 回归用例。
- 发布演练失败路径加固（W-80 续作）：POSIX 超时后终止整个子进程组，避免 pip / pytest 孙进程
  残留；缺失解释器、缺失必需依赖与命令构造失败保留错误说明并返回非零；子进程输出按 UTF-8
  解码并对非法字节做替换；Markdown 报告记录工作树是否干净。最新 main 复验为
  `319 passed, 4 skipped`，`full` 演练 11/11 通过。
- 回放补齐消息层校验（P28）：回放期间同样记录 agent 消息，并与录制逐条比对；消息缺失、
  顺序或内容被篡改都会以 `replay_diverged` 失败，而不是只看任务终态就判定 `verified`。
  `platoon replay --json` 增加 `message_count` / `task_event_count` / `human_action_count`。
- 安装失败不再只留下底层 pip/venv 报错（P28）：`ERR` trap 统一补充“检查网络、Python 3.11+
  与 pip 后可重试”的提示；`--reuse` 缺少 venv 时直接指出先安装或去掉参数。
- 录制读取不再把缺失的 `version` 静默当作当前版本；版本缺失、类型错误或未来版本都以
  `invalid_recording` 拒绝。
- `messages` / `task_events` / `model_calls` 成为显式必需列表；消息字段、模型调用的
  `observation` / `turn` / `cost` 类型和人类操作 `after_seq` 顺序都会在回放前校验。
- 增加损坏 JSON、版本不匹配、缺字段、元素类型错误与“修复同一文件后重新回放”的 e2e/CLI 用例。

### 测试

- P40 发布就绪：`tests/release/test_install_release.py` 中依赖真实网络或 uv 的 pip 引导用例
  （首选 uv、uv 失败回退 get-pip.py、复用已安装 venv）增加 `requires_pip_bootstrap_env`
  标记，在无网络且无 uv 的沙箱中自动跳过；设置 `PLATOON_SKIP_NETWORK_TESTS=1` 可显式跳过。
  其余安装器与 CLI 用例保持运行。
- P37 回归补测：为安装器补充 `--reuse` 只有 python 没有 `platoon` 入口、缺少选项值、
  `--wheel` 与 `--dev` / `--reuse` 冲突、wheel 路径不存在等边界；为 CLI 错误旅程补充
  `--script` 指向目录、空脚本、非数字 `--port` / `--ttl` / `--limit` / `--wait` 与
  `--limit 1` 正向边界。同步修正 `--script` 目录提示优先级，并把 README 快速开始的手动安装
  补上激活 venv 步骤、测试计数更新为实测 `429 passed, 4 skipped`。见
  [`docs/acceptance/p37-robustness-iter.md`](docs/acceptance/p37-robustness-iter.md)。
- P31 新增 5 条 Shell 发布演练守护：帮助与可执行性、`--dry-run` 不落盘、检查单生成、
  `--json` stdout 可解析、未知步骤返回 2。完整演练 11/11 通过，全量 `327 passed, 4 skipped`。
- W-82 新增组织角色 E2E 旅程：通过安装后的 `platoon run --as carol` 下发任务，校验任务
  `issuer`、owner 审计过滤、member 读取审计被拒，以及导出录制的确定性回放。另新增
  `F-REC-002` 回归用例，防止成员身份在回放中丢失。rebase 后全量结果为 `340 passed, 4 skipped`。
- W-73 稳定性复测：在 v1.0 代码上连续运行全套用例 20 次（独立 basetemp / JUnit XML /
  `PYTHONHASHSEED`），结果一致；复测同时复现并定位了 `compare()` 的偶发竞态（产品侧，
  已记录在报告里待单独修复）。`tools/check_stability.py` 现在默认沿用
  `PLATOON_PENDING=xfail`，能识别“JUnit 全绿但进程非零退出”，并在报告中记录代码版本、
  平台、时间缩放、最慢用例和失败运行输出。见
  [`docs/acceptance/w73-testinfra-retest.md`](docs/acceptance/w73-testinfra-retest.md)。
- 新增三条真实用户旅程验收：`./install.sh` 安装 → 启动 → 执行 scripted 回合 → 取消 → 回放、
  HTTP 渠道提交与查询、CLI 预算与用量明细。用例只通过安装后的 `platoon` 子进程工作，
  任何一条失败都会让测试套件变红。
- 新增 4 条已安装 CLI 的 P3 闭环验收：`run --submit --export` → `replay`、分叉/损坏录制与
  修复后重放、真实 `Ctrl-C` 导出并退出 130、`--submit` 缺少 `--to` 的启动前校验。见
  [`docs/acceptance/p3-stage2.md`](docs/acceptance/p3-stage2.md) 第 8 节。
- P22 补测已安装 CLI 的发布/停止与人工接管回放；CLI 错误恢复增加版本缺失后修复、模型调用
  元素损坏、人类操作 `after_seq` 越界与未知 `--task` 的稳定错误码断言。见
  [`docs/acceptance/p3-stage2.md`](docs/acceptance/p3-stage2.md) 第 9 节。
- P27 新增完整用户旅程 e2e：`scripts/journey_e2e.py` 从 `./install.sh` 安装开始，手写组织声明
  与回合脚本，完成校验、下发、PM 打回/返工/验收、导出与确定性回放；`tests/acceptance/`
  用真实子进程守护同一旅程。报告写入
  [`docs/acceptance/p27-user-journey.md`](docs/acceptance/p27-user-journey.md)。
- P28 用户旅程硬化新增 9 条回归测试：`--reuse` 安装复跑与缺 venv 报错、等待审批提示与
  `approvals` 命令、`Org.approvals()` 快照、回放消息一致性与消息篡改分叉、CLI 回放计数。
  并行创建 worktree 时 git 偶尔读到半成品 `commondir`，`WorkspaceManager` 现在会清理
  半成品并重试；全量结果为 `278 passed, 4 skipped`，见
  [`docs/acceptance/p28-journey-hardening.md`](docs/acceptance/p28-journey-hardening.md)。
- P29 新增 3 条已安装 CLI 的组织角色用户旅程：成员名册与权限矩阵、邀请 → 接受 → 改角色 →
  移除、审计过滤与越权读取拒绝。用例只通过安装后的 `platoon` 子进程与 `record_dir` 工作，
  见 [`docs/acceptance/p29-bench-docs.md`](docs/acceptance/p29-bench-docs.md)。

### 文档

- P31 Shell 发布演练：README / `docs/RELEASE.md` / 用户指南增加 `scripts/release-drill.sh`
  入口与检查单说明，新增 [`docs/acceptance/p31-release-drill.md`](docs/acceptance/p31-release-drill.md)。
- W-82 GA v3 验收：新增 [`docs/acceptance/w82-ga-v3.md`](docs/acceptance/w82-ga-v3.md)，
  记录 open issue 盘点、完整发布演练、组织角色 E2E 旅程与回放成员身份修复；README / 用户指南
  测试计数同步为 `340 passed, 4 skipped`，发布检查清单增加 W-82 第 0 节。
- 同步 `FEATURES.md`、`docs/DESIGN.md`、`docs/USER-GUIDE.md`、`docs/QUICKSTART.md`、
  `docs/specs/stage2-scenarios.md` 与 P14 验收清单；刷新阶段二验收清单的当前证据。
- P22 在阶段二验收清单补充 CLI 回放旅程、错误恢复门槛与未补缺口，并同步用户视角验收清单。
- `docs/VISION.md` 路线图功能点数量同步为当前 `FEATURES.md`：MVP 49、V2 27、后续 7。
- P25 发布候选审计：新增 [`docs/release-audit.md`](docs/release-audit.md)，复验版本/入口、构建、
  干净安装、安装后 smoke 与发布清单，并把 README / 用户指南的测试计数同步为
  `257 passed, 4 skipped`。
- W-71 开源协议对比：新增 [`docs/license-comparison.md`](docs/license-comparison.md)，
  对比 Apache-2.0 / MIT / BSD-3-Clause / MPL-2.0 / GPL-3.0（附 AGPL-3.0 参照），
  结合 platoon 现状给出“保持 Apache-2.0、暂不双许可、不加限制性附加条款”的结论与
  治理清单；`docs/research/license.md` 保留为初稿快照并互相链接。
- W-80 发布演练：`docs/RELEASE.md` 增加三档演练、筛选/超时/失败策略与 POSIX 跳过说明；
  `README.md` 与用户指南同步入口；演练报告见
  [`docs/acceptance/w80-release-rehearsal.md`](docs/acceptance/w80-release-rehearsal.md)。
- P29 基准与文档刷新：`docs/benchmarks.md` 第 6 节更新到 W81 合入后 `main` 的复跑数字，
  新增 6.5 节记录审计持久化导致的端到端吞吐退化、根因与后续建议；README / 用户指南的测试
  计数同步为 `317 passed, 4 skipped`，功能点 83 个 / MVP 49。见
  [`docs/acceptance/p29-bench-docs.md`](docs/acceptance/p29-bench-docs.md)。
- P30 文档站迭代：用户指南新增 [6.4 组织角色与权限](docs/USER-GUIDE.md#64-组织角色与权限成员--邀请--审计)
  章节，覆盖成员声明、owner/admin/member 权限矩阵、邀请 → 接受 → 改角色 → 移除、越权错误码
  与审计查询的示例命令和真实输出；README / 用户指南测试计数同步为
  `322 passed, 4 skipped`。见 [`docs/acceptance/p30-docsite.md`](docs/acceptance/p30-docsite.md)。


## [1.0.0] - 2026-12-12

首个稳定版本。MVP 35 个功能点全部实现，支持 Python 3.11 / 3.12 / 3.13。完整说明、安装方式、
质量证据与升级指引见 [v1.0.0 release notes](docs/release-notes/v1.0.0.md)。

### 亮点

- 组织声明与运行时：角色、汇报线、订阅、工具白名单、预算、工作区、启动与幂等停止。
- 任务闭环：下发、委派、进度、交付、验收、打回、降级、人工接管与递归取消。
- 监督与恢复：心跳失联、违规暂停、打回超限、请求限流、崩溃自动恢复。
- 录制与回放：消息、任务事件、模型回合、人类操作位置；确定性回放、单任务过滤与回放对比。
- CLI：`validate` / `run` / `replay` / `compare`，以及 `--submit` / `--wait` / `--export` /
  `--json` 和稳定退出码。
- GA 加固：请求限流（F-SUP-006）、崩溃自动恢复（F-SUP-007）、滚动升级与回滚（F-REL-001）。

### 安装

```bash
./install.sh
```

一键安装会创建 `.venv`、用 pip 安装、验证控制台与模块入口，并执行安装后 smoke：
`init → turn → task → replay`。也支持 `--dev`、`--wheel`、`--venv` 与 `--no-smoke`。
手动安装与 wheel 构建见 [发布工程](docs/RELEASE.md)。

### 发布工程

- 版本统一为 `1.0.0`；`tools/check_version.py` 校验 `pyproject.toml`、`platoon.__version__` 与
  本文件三处一致。
- `python -m build` 生成 sdist / wheel；`scripts/verify_release.py` 在全新 venv 安装 wheel 并跑通
  `run → export → replay`。
- `scripts/e2e_release.py` 一键验收录制、回放、错误恢复与运行期故障恢复。
- `install.sh` + `scripts/smoke_e2e.py` 覆盖安装后 `init → turn → task → replay`。
- 多 Python 证据见 [p11-python-matrix.md](docs/acceptance/p11-python-matrix.md)，GA 检查见
  [release-checklist.md](docs/release-checklist.md)。

### 已知边界

- 仓库内置 scripted 模型；真实云模型适配器需要按 `LLMProvider` 接口自行实现并管理密钥。
- 通信层仍是进程内实现，Zenoh 替换不在 1.0 范围。
- V2 / 后续功能点（部门广播、摘要汇总、开放任务、组织进化等）不在 1.0 范围。
- 回放承诺纯组织行为；工作区/工具外部副作用的回放仍待设计。
- PyPI 上传与 GitHub Release 页面由协调者在合入 `main` 后执行。

[1.2.1]: https://github.com/medivhc/platoon/releases/tag/v1.2.1
[1.2.0]: https://github.com/medivhc/platoon/releases/tag/v1.2.0
[1.1.0]: https://github.com/medivhc/platoon/releases/tag/v1.1.0
[1.0.0]: https://github.com/medivhc/platoon/releases/tag/v1.0.0

## P95 · I5 三 trace NDJSON 事件契约与逐跳序列校验（2026-12-20）

- `scripts/i5_netlink_rehearsal.py` 新增 `_trace_contract_evidence`，校验主 trace 与修复重放
  trace 的 tracekit NDJSON 字段、逐跳序列、事件集合及 `platoon.redispatch` 契约；
  `scripts/i5_fault_matrix.py` 逐跳校验 `trace_contract`，报告新增“trace 事件契约”列与
  通过率，JSON 摘要新增 `trace_contract_ok` / `trace_contract_passed_hops` 与每跳契约计数；
  并行子排练遇到 `Address already in use` 瞬态端口冲突时最多重跑 3 次。
- 真实探针组合下八跳矩阵 `8/8` 跳、`128/128` 检查、事件契约 `8/8` 通过；八个 I5 链路跳
  仍全部为 `contract_double`，不宣称真实八项目或 15 项目全量真实联调完成。
- 验收记录：[`docs/acceptance/p95-i5-trace-contract.md`](docs/acceptance/p95-i5-trace-contract.md)
  与 [`docs/acceptance/p95-i5-trace-contract-report.md`](docs/acceptance/p95-i5-trace-contract-report.md)；
  基线保持 `846 passed, 6 skipped`（852 条收集）。

## P96 · I5 真实 tracekit CLI 逐跳闭环矩阵校验（2026-12-20）

- `scripts/i5_netlink_rehearsal.py` 的 `_run_tracekit_probe` 返回结构化
  `tracekit_evidence`，JSON 摘要新增 `tracekit_evidence` / `tracekit_probe_ok`，报告新增
  “真实 tracekit CLI 探针证据”参数行；证据覆盖版本、9 段 stats 与必需事件名、修复 trace
  stats 17 条 / 8 跳、修复 query 16 条 / 8 跳覆盖、主 query `17 + 2 * 故障跳索引`、
  故障/重派/platoon 查询各 1 条、三 trace 分离、tail 3 条与 `contract_gap`。
- `scripts/i5_fault_matrix.py` 逐跳校验 `tracekit_evidence`，报告新增“tracekit CLI 闭环”
  列与通过率，JSON 摘要新增 `tracekit_probe_requested` / `tracekit_probe_ok` /
  `tracekit_probe_passed_hops` 与每跳 tracekit 计数字段；未指定 `--tracekit` 时明确写未运行。
- 真实探针组合下八跳矩阵 `8/8` 跳、`128/128` 检查、tracekit CLI 闭环 `8/8` 通过；
  八个 I5 链路跳仍全部为 `contract_double`，不宣称真实八项目或 15 项目全量真实联调完成。
- 验收记录：[`docs/acceptance/p96-i5-tracekit-matrix.md`](docs/acceptance/p96-i5-tracekit-matrix.md)
  与 [`docs/acceptance/p96-i5-tracekit-matrix-report.md`](docs/acceptance/p96-i5-tracekit-matrix-report.md)；
  基线保持 `846 passed, 6 skipped`（852 条收集）。
