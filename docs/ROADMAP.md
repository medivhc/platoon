# Platoon 路线图

本文件记录面向 GA 的后续工作。每个阶段先在分支写目标清单，实现完成后回填结果与验收证据，
让“下一阶段做什么、做到什么程度算完成”保持可追溯。

当前基线：`main` 已正式发布 v1.2.0，并完成 P58 验收边界、P59 发布定稿与 P60 新用户走查；
P61 完成发布后验收与基准刷新，P62 把热路径阈值断言接入默认测试，P63 完成发布清单与
安装/升级/回滚脚本一致性核验，P64 补齐审批 HTTP 回归与发布后监控指标，P65 完成 API
全流程产品视角验收，P66 完成 CLI+API 成员到审批、回放的全链路走查并修复审批取消死锁，
P64-par-docs 完成新用户上手路径与文档一致性复走，P65-par-ux 补齐顶层远程审批入口与
用户文档检查，P65-par-board 刷新 Windows/Android 平台验收看板并补平台 smoke 契约边界，
P69 复跑 API 套件关键路径基准并用同负载 A/B 筛查回归，
P71 新增并发/异常注入边界测试并完成一轮小规模压测，
P83 补齐 macOS CI 矩阵与跨平台 PowerShell 语法守护，
P84 补齐 I3/I4 重派入口 `POST /api/redispatch`，
P85 补齐缺 `python3-venv` 时的安装 fail-fast 与发行版安装指引，
P86 补齐 G-INT 故障注入闭环排练脚本与真实 platoon / floweye / watchtower-go / nexus-ui 证据，
P87 扩展长稳/回放与重派循环并完成全量耗时 Top-20 与最慢模块归因，P88 完成第三轮长稳回归、全量基线核对与最慢用例建议，
P89 为 I5 网络全家桶排练补齐 certwarden / cake-control 真实服务边界探针与契约差异证据，
P90 补齐真实 fwdstack 数据面边界探针与 I2 HTTP 契约差异证据，
P91 补齐真实 tun-cake daemon / agent-runtime / agent-fleet 边界探针与 I2 契约差异证据，
P92 补齐真实 tracekit CLI 闭环探针并分离修复重放 trace id，
P93 补齐八个 I5 链路跳逐一独立注入故障的故障注入矩阵，
P94 补齐 I5 故障 trace 边界与主/修复重放/重派三类 trace 隔离校验；
全量测试 `984 passed, 6 skipped`，MVP 功能点覆盖 `51/51`。
全量测试 `984 passed, 6 skipped`，MVP 功能点覆盖 `51/51`。
P94 补齐 I5 故障 trace 边界与主/修复重放/重派三类 trace 隔离校验，
P111 补齐基于自己经验的带版本号自我改进提案（F-EVO-002）；
全量测试 `984 passed, 6 skipped`，MVP 功能点覆盖 `51/51`。

## P46 · GA 打磨（`p46-ga-polish`）

**主题**：邀请/成员流端到端 e2e 验收脚本与报告（二选一中的主题 2）。

选择理由：P45 已经补齐邀请接受页、角色审计与分页筛选的实现和契约级回归，但还缺一条
“真实用户从邀请到加入、改角色、查审计、看分页、遇到过期/撤销”的完整验收路径。把这条路径
固化成可重复执行的脚本和提交到 `docs/acceptance/` 的报告，比继续增加单元契约更能暴露
CLI、HTTP、持久化与文档之间的缝隙。

### 目标清单

- [x] 新增 `scripts/members_e2e.py`：只通过真实 CLI 子进程与 HTTP 请求工作，不 import
      `platoon` 内部模块。
- [x] 覆盖完整成员旅程：
  - [x] 写入并校验多成员组织声明；
  - [x] 启动 `platoon serve --port 0`，通过 `/health` 探活；
  - [x] owner/admin 签发普通、过期、待撤销邀请；
  - [x] 浏览器打开接受页，检查成员/角色/邀请人/表单，并以表单 `303` 接受；
  - [x] 角色变更成功、越权拒绝、最后 owner 保护分别写入 `member.role` 审计；
  - [x] CLI 与 HTTP 的成员分页/按角色/按显示名筛选；
  - [x] 过期 `410`、已接受/已撤销 `409`、未知 token `404`；
  - [x] 停止服务并确认邀请 token 未出现在服务日志。
- [x] 支持 `--source`（源码树快速运行）、`--platoon`（复用已安装 CLI）与
      `--install`（临时 venv 执行 `install.sh`）三种运行方式；`--json` 输出机器可读摘要。
- [x] 默认生成 `docs/acceptance/p46-members-e2e.md`，报告包含阶段表、关键证据、环境、
      复现命令与结论。
- [x] 新增 pytest 验收用例守住脚本：脚本失败时用例失败，报告内容可断言。
- [x] 同步 `tests/acceptance/README.md`、`README.md`、`docs/USER-GUIDE.md`、`CHANGELOG.md`
      与测试计数。
- [x] 全量门槛通过：`PLATOON_PENDING=xfail pytest tests -q`、ruff、mypy、
      `tools/check_trace.py`、`tools/check_version.py`、`tools/check_docs.py --verify-count`。

### 验收标准

1. 在干净工作目录执行 `python scripts/members_e2e.py --source` 返回 `0`，报告结论为“通过”。
2. 报告中的每个阶段都带可复核的证据（HTTP 状态码、审计 `from`/`to`、分页 `total`/`next_offset`）。
3. 任意阶段失败时脚本返回 `1`，`--json` 摘要标出失败阶段，报告仍会落盘。
4. 新增用例不依赖固定端口、不依赖仓库内录制，不修改 `main`。
5. 既有 CLI/API 契约不变：`members()` 无筛选时仍返回成员映射，错误码与退出码不变。

### 非目标

- 不修改成员权限矩阵、邀请 token 格式或审计字段。
- 不重写安装器；安装/升级体验打磨属于主题 1，作为下一阶段候选。
- 不引入浏览器自动化依赖；接受页用标准库 HTTP 客户端验证 HTML 与表单行为。

### 执行结果（2026-12-13）

- `python scripts/members_e2e.py --source`：8/8 阶段通过，报告见
  [`docs/acceptance/p46-members-e2e.md`](acceptance/p46-members-e2e.md)；捕获 10 行邀请请求日志，
  全部脱敏为 `/invitations/<redacted>`，未出现 token。
- `PLATOON_PENDING=xfail pytest tests -q` / `pytest tests -q`：`521 passed, 4 skipped`。
- `ruff check src tests`、`ruff format --check src tests`、`mypy`、`check_trace.py`、
  `check_version.py`、`check_docs.py --verify-count` 全部通过。
- 新增 `tests/acceptance/test_members_e2e.py`，把脚本结论、关键证据与报告内容纳入全量门槛。

### 后续候选

- 安装/升级体验打磨：一键脚本幂等性、版本检查、失败回滚提示与离线安装路径。
- 成员流可视化：把接受页与审计查询串成一张可分享的演练报告。
- HTTP 渠道按成员身份鉴权，替代当前共享令牌的默认 owner 视角。

## P48 · 产品验收迭代（`p48-acceptance-iter`）

**目标**：站在产品验收视角跑一遍完整用户旅程（安装 → 配置 → 运行 → 报告），记录并修复
发现的断点；为验收脚本补两条边界用例。

### 执行结果（2026-12-13）

- 完整旅程：`scripts/journey_e2e.py` 5/5 阶段通过（安装 → 校验 → 下发 → 审批 → 回放），
  `replay.verified=true`。
- 补充验收：`scripts/smoke_e2e.py` 4/4、`scripts/members_e2e.py` 8/8。
- 修复断点：
  - 安装失败时 `journey_e2e.py` 不再抛 `FileNotFoundError`，而是记录失败阶段并产出 0/5 报告；
  - `--platoon` 入口不存在时 `smoke_e2e.py` 不再 traceback，而是记录 0/4 失败报告。
- 新增 `tests/acceptance/test_acceptance_script_edges.py` 两条边界用例。
- 全量测试：`523 passed, 4 skipped`；ruff / mypy / trace / version / docs 全绿。
- 验收记录：[`docs/acceptance/p48-acceptance-iter.md`](acceptance/p48-acceptance-iter.md)。

## P49 · GA 候选回归（`p49-ga-rc`）

**目标**：对已合入的成员管理闭环（P45/P46/P48）做 GA 候选回归，核对 README
“安装 → 首次运行”与实际行为一致，并把 CHANGELOG 补齐到 P48。

### 目标清单

- [x] 全量测试通过：`PLATOON_PENDING=xfail pytest tests -q`。
- [x] 验收脚本跑通：`journey_e2e.py`、`smoke_e2e.py`、`members_e2e.py`。
- [x] 按 README 实测安装与首次运行：`install.sh` → `platoon --version` → `demo.sh` →
      最小 `run`/`replay` 闭环。
- [x] 核对文档与实际行为，修正差异并把被合并覆盖的 P48 记录补回。
- [x] CHANGELOG 更新到 P48，并记录 P49 回归结果。

### 执行结果（2026-12-13）

- `PLATOON_PENDING=xfail pytest tests -q`：`528 passed, 4 skipped`。
- `scripts/journey_e2e.py` 5/5、`scripts/smoke_e2e.py --source` 4/4、
  `scripts/members_e2e.py --source` 8/8，均返回 `0`。
- `./install.sh --python <abs python3.13>` 安装后 smoke 4/4；`./scripts/demo.sh` 根任务
  `t1=succeeded`、回放 `verified: true`；README 的最小 `run` / `replay` 命令可直接复现。
- 文档修复：恢复被 p46 重合并覆盖的 P48 产品验收条目（ROADMAP、CHANGELOG、
  `tests/acceptance/README.md` 第 17 条路径），并在 README 澄清版本化 Python 不在 `PATH`
  时的安装行为。
- 验收记录：[`docs/acceptance/p49-ga-rc.md`](acceptance/p49-ga-rc.md)。

## P50 · 新用户走查与 CLI 示例可执行性（`p50-ux-docs`）

**目标**：以新用户视角复走“安装 → 首跑 → 核心场景”，修正文档与实际输出的偏差；
确认 14 个 CLI 子命令的 `--help` 示例都能真实执行。

### 目标清单

- [x] `./install.sh` → `platoon --version` → `./scripts/demo.sh` → 随包录制回放全部通过。
- [x] tutorial 最小任务、返工验收、取消、HTTP、成员邀请/接受/改角色/审计实际走通。
- [x] 修正 `validate` 摘要、demo 快照与回放摘要中的 4 处可见输出偏差。
- [x] `serve` 用临时端口探测 `/health`，`invitations` 并入成员链路，补齐全部子命令的
      示例执行覆盖。
- [x] 全量测试 `529 passed, 4 skipped`；ruff / format / mypy / trace / version / docs 全绿。

### 执行结果（2026-12-13）

- 修正：tutorial 01/02 的校验输出补 `members: []`，QUICKSTART 的 demo 快照补
  `progress: []`，tutorial 03 的回放摘要补三条事件计数。
- 新增 `tests/cli/test_cli_usage_examples.py::test_serve_example_executes`，14 个子命令
  均有真实示例执行守护；`python tools/check_cli_examples.py` 仍通过 24 条静态示例。
- 验收记录：[`docs/acceptance/p50-ux-docs.md`](acceptance/p50-ux-docs.md)。

## P50 · 发布定稿（`p50-release-finalize`）

**目标**：把 P43～P49 的增量定稿为 `1.1.0`，补齐 CHANGELOG 与 release notes，并逐项核对
安装器、CLI 帮助与 README 安装路径。

### 执行结果（2026-12-13）

- 版本三处统一为 `1.1.0`：`pyproject.toml`、`platoon.__version__`、CHANGELOG 最新标题。
- CHANGELOG 覆盖 P43～P49；新增 [`docs/release-notes/v1.1.0.md`](release-notes/v1.1.0.md)。
- 发布物核对：`./install.sh` smoke 4/4、`platoon --version` 与控制台/模块入口均为 `1.1.0`、
  `platoon --help` 返回 `0` 且覆盖 14 个子命令、`tools/check_cli_examples.py` 通过（24 条示例）、
  README 安装→首次运行路径实测通过、`python -m build` 产出 `1.1.0` sdist/wheel、
  `scripts/verify_release.py` 干净 venv 安装与 `run → replay` 通过。
- 全量测试：`528 passed, 4 skipped`。
- 验收记录：[`docs/acceptance/p50-release-finalize.md`](acceptance/p50-release-finalize.md)。

## P51 · 回放对比稳定性（`p51-replay-stability`）

**目标**：修复 W-73 稳定性复测记录的 `compare()` 偶发竞态，把“回放尚未开始”与
“回放已经完成”区分开，并补一条不依赖真实线程竞争的确定性回归。

### 目标清单

- [x] `_drive_to_rest()` 在调度器空闲之外，额外等待已到期的人类操作注入。
- [x] 下一条操作 `after_seq` 超出当前录制序号时仍按静止返回，避免候选提前失败后死等。
- [x] 新增 `tests/unit/test_compare_drive.py` 覆盖两种时序。

### 执行结果（2026-12-13）

- `_drive_to_rest()` 新增 `_replay_action_due()` 判定；修复前第一条回归稳定失败，
  修复后 `tests/unit/test_compare_drive.py` 与 `tests/e2e/test_rec_compare.py` 共 7 条通过。
- 验收记录：[`docs/acceptance/p51-replay-stability.md`](acceptance/p51-replay-stability.md)。

## P52 · 回放稳定性扩展（`p52-stability-iter`）

**目标**：在 P51 修复 `compare()` 静止竞态之后，继续扩展回放稳定性覆盖：并发回放、
生产端中途断连、时钟跳变与真实停顿，并修复这些场景暴露的缺陷。

### 目标清单

- [x] 新增 `tests/e2e/test_rec_stability.py`：同一份录制被多线程并发回放、回放与对比并发、
      半份录制（生产端断连）报 `invalid_recording` 且原子替换后恢复可回放。
- [x] 新增 `tests/unit/test_replay_stability.py`：回放/对比的时钟向前与向后跳变、真实停顿
      超时、录制加载后源文件消失、临时目录不残留。
- [x] 修复：`_drive_to_end()` / `_drive_to_rest()` 使用带进度预算的超时守卫，识别时钟跳变，
      真实卡住仍失败。
- [x] 修复：回放/对比的 `platoon-replay-*` / `platoon-compare-*` 临时目录在 `Org.stop()` 后清理，
      避免并发回放长期累积。
- [x] 同步 README、USER-GUIDE、CHANGELOG 的测试计数与 P52 记录。

### 执行结果（2026-12-13）

- 修复前时钟跳变两条回归稳定失败（被误判为“未在限定时间内到达终点/静止点”），
  修复后 `tests/unit/test_replay_stability.py` 6 条、`tests/e2e/test_rec_stability.py` 3 条通过。
- 全量测试：`541 passed, 4 skipped`（跳过项为 3 条 Windows/PowerShell 用例 +
  1 条 `platoon.api` 自检）。
- 验收记录：[`docs/acceptance/p52-stability-iter.md`](acceptance/p52-stability-iter.md)。

## P54 · 性能基准刷新（`p54-bench-refresh`）

**目标**：在 P52 合入后的 `origin/main` 上复跑全量性能基准，与 P41 第 7 节逐项对比，
修复超过 10% 的回归，并刷新基准文档与验收记录。

### 目标清单

- [x] 用 `a5225ea` 的独立 worktree 作为基线，基线与分支交替采样。
- [x] 复跑 e2e 任务/启动、独立任务、CLI、安装、并发会话、workspace 与 spec/decision/pipeline
      分层基准。
- [x] 定位并修复审计持久化路径在并发/长会话下的 O(N²) 与重复读取回归。
- [x] 更新 `docs/benchmarks.md` 第 8 节，补充与 P41 的逐项对比、回归筛查与修复证据。
- [x] 同步 README、USER-GUIDE、CHANGELOG 的测试计数与 P54 记录。

### 执行结果（2026-12-13）

- `cli.py` 由 1277 行降至 235 行（约 -82%），四个新模块分别承担参数解析、共享工具、
  子命令实现与交互 shell。
- 全量测试：`541 passed, 4 skipped`；`ruff`、`ruff format --check`、`mypy`、构建、
  trace、文档/CLI 示例/版本检查全绿。
- 验收记录：[`docs/acceptance/p54-refactor-iter.md`](acceptance/p54-refactor-iter.md)。

## P55 · 性能基准 3×5 复跑（`p55-bench-refresh`）

**目标**：在 P52 稳定性扩展合入后复跑性能基准，与 P52 前数据对比，确认没有把回放稳定性
修复变成性能回归。

### 目标清单

- [x] 基于 `origin/main@4520b65` 新建 `p55-bench-refresh`，不改 `main`。
- [x] 按 3 轮 × 每场景 5 样本复跑 spec / decision / pipeline / e2e 与 CLI 冷启动。
- [x] 用 P52 前 `a2cc8df` 独立 worktree 在同一时段逐轮交替对照。
- [x] 刷新 `docs/benchmarks.md`（第 8 节）并新增验收记录。

### 执行结果（2026-12-13）

- 未发现超过 10% 的可复现回归：`task-direct` 约 0.245ms（+2.3%）、`task-pm` 约 0.417ms
  （+3.5%）、`task-throughput` 约 3086 tasks/s（基线 2571 tasks/s）、CLI 冷启动约 32.2ms
  （基线 33.5ms）。
- 快照热缓存 1000 任务约 0.144ms、`scheduler-call` 约 15.5µs，均未退化。
- 本轮只改文档，不改 `src/`；共享容器当前负载与历史记录不同，结论以同机交替基线为准。
- 验收记录：[`docs/acceptance/p55-bench-refresh.md`](acceptance/p55-bench-refresh.md)。

## P56 · 发布运维补齐（`p56-release-ops`）

**目标**：为滚动升级/回滚补边界回归，新增 sdist 发布物校验脚本，并核对近三次迭代的
CHANGELOG 记录。

### 目标清单

- [x] 在 `tests/release/test_rolling_upgrade.py` 新增 4 条边界用例：首次上线无
      `previous`、暂存版本缺失、`current` 悬空、多节点部分回滚失败。
- [x] 新增 `scripts/verify_artifact.py`：tarball 可完整读取、路径安全、单一顶层目录，
      文件名/`PKG-INFO`/归档内 `pyproject.toml`/`__version__` 四处版本一致，可选 `--sha256`。
- [x] 新增 `tests/release/test_release_artifact.py` 12 条边界用例。
- [x] 把 `artifact` 步骤接入 `scripts/rehearse_release.py`（build 之后、wheel 之前）。
- [x] 核对 P52 / P54 / P55 的 CHANGELOG 条目与验收链接，补入 P56 记录并同步测试计数。
- [x] 更新 `docs/RELEASE.md` 的产物校验与发布前清单。

### 执行结果（2026-12-13）

- 全量测试：`558 passed, 4 skipped`；`ruff`、`ruff format --check`、`mypy`、trace、
  文档/CLI 示例/版本检查全绿。
- 验收记录：[`docs/acceptance/p56-release-ops.md`](acceptance/p56-release-ops.md)。

## P58 · GA 验收边界加固（`p58-ga-acceptance`）

**目标**：在 `origin/main` 最新提交上补充成员流、审批流、回放稳定性三条 GA 验收脚本的
边界断言与回归，确保发布前的用户路径不仅覆盖“顺利走通”，也覆盖失败输入与重复执行。

### 目标清单

- [x] 成员流 `scripts/members_e2e.py`：补重复邀请 `member_exists`、非法角色/ttl、
      未知成员改角色 `member_not_found`、分页越界 offset/无命中查询、重复撤销
      `invitation_not_pending` 与未知撤销 `invitation_not_found`。
- [x] 审批流 `scripts/journey_e2e.py`：把 t2 状态事件固定为
      `accepted → running → delivered → running → delivered → succeeded`，核对
      issuer/assignee、单次 submit 人类操作；新增 `t2` 子集回放与未知任务过滤断言。
- [x] 回放稳定性 `scripts/e2e_release.py`：新增重复回放一致性、缺失录制、结构缺失录制、
      空录制与未知任务过滤五条边界检查，全部要求稳定错误码且无 traceback。
- [x] 新增/扩展 `tests/acceptance/` 回归：发布回放边界用例、成员脚本缺失 CLI 的失败报告、
      并在既有成员/旅程用例中断言新证据。
- [x] 同步 README、USER-GUIDE、ROADMAP、CHANGELOG 与 `tests/acceptance/README.md`。
- [x] 全量门槛通过：`PLATOON_PENDING=xfail pytest tests -q`、ruff、mypy、
      `tools/check_trace.py`、`tools/check_version.py`、`tools/check_docs.py --verify-count`。

### 执行结果（2026-12-13）


## P58 · 统一 e2e 验收套件（`p58-e2e-suite`）

**目标**：把 P48/P49 合入的多个验收脚本收敛为一个可一键运行、可复核的 e2e 套件入口，
让维护者不必记住各脚本的参数与报告位置。

### 目标清单

- [x] 新增 `scripts/e2e_suite.py`：编排 `journey`（安装 → 组织 → 下发 → 审批/返工 → 回放）、
      `smoke`（init → turn → task → replay）、`members`（邀请 → 接受 → 角色/审计 → 分页 →
      过期/撤销）与 `release`（录制 → 回放 → 错误恢复）四条既有验收路径。
- [x] 新增根目录 `Makefile`：`make e2e` 运行完整套件，`make e2e-quick` 只跑 smoke + members，
      `make e2e-json` 输出机器可读摘要，`make e2e-list` 只列出命令。
- [x] 入口支持 `--profile`、`--only`、`--skip`、`--fail-fast`、`--timeout`、`--dry-run` 与
      `--json`；失败、超时、启动错误都写入结果，不中断聚合报告。
- [x] 聚合 Markdown 报告记录每步状态、耗时、退出码、覆盖证据、子报告与失败尾部；样例见
      [`docs/acceptance/p58-e2e-suite.md`](acceptance/p58-e2e-suite.md)。
- [x] 新增 `tests/acceptance/test_e2e_suite.py`，覆盖计划顺序、筛选、dry-run、成功/失败捕获、
      JSON 容错与报告证据。
- [x] 顺带修复 P57 合并遗留的 `cli_common` 退出码 re-export、`httpapi` 错误码导入与错误码目录
      缺项，并同步 README / 用户指南测试计数。

### 非目标

- 不改变四条子脚本自身的场景、判定或报告格式，只负责编排与聚合。
- 不新增业务功能、任务状态或错误码语义；`method_not_allowed` / `internal_error` 仅补目录登记。
- 不修改并行分支，不直接修改 `main`。

### 执行结果（2026-12-13）

- `make e2e`：4/4 子套件通过，聚合报告见
  [`docs/acceptance/p58-e2e-suite.md`](acceptance/p58-e2e-suite.md)。
- 全量测试：`596 passed, 4 skipped`；`ruff`、`ruff format --check`、`mypy`、trace、
  文档/CLI 示例/版本检查全绿。


## P58 · v1.2.0 发布候选产品验收（`p58-rc-acceptance`）

**目标**：从产品视角验收 v1.2.0 发布候选，确认审批 UX、API 错误语义与版本/发布记录
一致，并修复验收中发现的问题。

### 目标清单

- [x] 验证 `approvals` 的 `actions`、空态提示与 `--wait` 待审批提示，并实际完成一次
      人工接管。
- [x] 验证 HTTP 错误信封、`401` / `404` / `405` / `400` 状态与响应头，确认 `500`
      不泄露 traceback。
- [x] 核对三处版本号、CHANGELOG、release notes、用户指南错误码表与测试计数。
- [x] 修复 P57 与 P33 合入后的退出码导出、错误码目录登记与文档计数回归。
- [x] 全量回归与 lint / 格式 / 类型 / trace / 文档 / 版本检查全绿。

### 执行结果（2026-12-13）

- 全量测试：`589 passed, 4 skipped`；静态检查与文档检查全绿。
- 验收记录：[`docs/acceptance-p58.md`](acceptance-p58.md)。

## P59 · v1.2.0 发布定稿（`p59-release-finalize`）

**目标**：把 v1.2.0 从发布候选定稿为正式发布，统一 CHANGELOG、版本号、发布说明、发布
检查清单与 README 安装指引，并修复合入后遗留的模块加载回归。

### 目标清单

- [x] 版本三处统一为 `1.2.0`，`tools/check_version.py` 通过。
- [x] CHANGELOG 将 Unreleased 归入 `[1.2.0]`，补发布说明链接与 P59 定稿条目。
- [x] 更新 `docs/release-notes/v1.2.0.md` 为正式发布状态，补 P58/P59 内容与最终测试计数。
- [x] 核对 `docs/release-checklist.md` 发布物清单与 README 安装指引一致。
- [x] 修复 `httpapi.py` 丢失 `ERROR_CATALOG` 导入导致 `NameError`、pytest 无法收集的回归。
- [x] 全量 pytest、trace、文档计数与版本检查全绿。

### 执行结果（2026-12-13）

- 全量测试：`598 passed, 4 skipped`。
- 验收记录：[`docs/acceptance/p59-release-finalize.md`](acceptance/p59-release-finalize.md)。

## P60 · 新用户走查与核心场景图文（`p60-ux-docs-iter`）

**目标**：以新用户视角按 README 快速开始实测安装、首跑、核心场景，修正文档与真实输出
的偏差；为「成员审批」与「回放对比」两个核心场景补齐带图文的教程与可复现示例。

### 目标清单

- [x] 按 README / QUICKSTART 实测安装、demo、run、replay、compare、shell、HTTP、成员流。
- [x] 修正成员命令与审计命令的 `--record-dir` 一致性偏差。
- [x] 新增成员/审批教程与回放/对比教程，包含流程图、状态图与时序图。
- [x] 新增 `examples/tutorial/approval-*.yaml` 与 `replay-alt-turns.yaml`，保证教程可复现。
- [x] 从 README 与教程索引链接新文档。
- [x] 全量 pytest、文档检查与可追溯性检查全绿。

### 执行结果（2026-12-13）

- 全量测试：`598 passed, 4 skipped`。
- 验收记录：[`docs/acceptance/p60-ux-docs-iter.md`](acceptance/p60-ux-docs-iter.md)。

## P61 · v1.2.0 发布后验收与基准刷新（`p61-accept-bench`）

**目标**：在 v1.2.0 正式发布后，从用户视角复跑邀请、审批、回放三大核心流，并用 3×5
采样刷新性能基准，确认为发布后状态没有功能或性能回归。

### 目标清单

- [x] 在 `origin/main@4911658`（v1.2.0 正式发布）上运行统一 e2e 套件 full profile：
      journey / smoke / members / release 4/4 通过。
- [x] 邀请流覆盖签发、接受页、角色/审计、分页筛选、过期/撤销与日志脱敏。
- [x] 审批流覆盖安装 → 组织 → 下发 → 打回/返工 → 验收 → 确定性回放与子集回放。
- [x] 回放流覆盖随包录制、单任务过滤、重复回放一致性、6 类错误路径与运行期恢复。
- [x] `tests/acceptance` 与全量 pytest 全绿；验收报告写入
      [`docs/acceptance/P61.md`](acceptance/P61.md)。
- [x] 按 3 轮 × 每场景 5 样本刷新 spec / decision / pipeline / e2e / CLI 基准，结果写入
      [`docs/benchmarks.md`](benchmarks.md) 第 10 节，并与 P55 对比。

### 非目标

- 不修改业务行为、任务状态机、错误码语义、录制格式或验收脚本判定。
- 不建立新的绝对性能承诺；本轮结果只作为 v1.2.0 发布后的同机观察基线。
- 不创建 tag、不直接修改 `main`。

### 执行结果（2026-12-13）

- 统一 e2e 套件：4/4 子套件通过（journey 5/5、smoke 4/4、members 8/8、release 15/15）。
- `tests/acceptance`：34 passed, 3 skipped；全量 pytest：`600 passed, 4 skipped`。
- 3×5 基准：未发现可复现回归；`task-throughput` 约 3667 tasks/s，任务链路较 P55 快 7%～8%，
  微基准持平或略快；`launch` 中位数高约 9%～10%，绝对值仍低于 4ms。
- 验收记录：[`docs/acceptance/P61.md`](acceptance/P61.md)。

## P62 · 新用户视角完整走查（`p62-ux-walkthrough`）

**目标**：以第一次接触仓库的新用户视角，只按 README、QUICKSTART 与教程操作，从空环境安装
一路走通首跑、验收闭环、成员邀请、人工审批、回放/对比与 HTTP 渠道，并把发现的问题按严重度
记录成图文验收报告。

### 目标清单

- [x] 在全新临时 venv 中执行 `./install.sh`，确认版本、入口与安装后 smoke。
- [x] 按教程走通 hello 首跑、rework 打回/返工与确定性回放。
- [x] 走通成员名册、邀请、接受页、改角色、审计与分页筛选。
- [x] 走通 `awaiting_human` → `approvals` → `takeover continue` 的人工审批闭环。
- [x] 走通原配置回放、换脚本/换组织对比、随包录制与错误路径。
- [x] 走通 HTTP `/health`、鉴权、任务提交/查询、`405`/`404`/`400` 与邀请接受页。
- [x] 验收报告写入 [`docs/acceptance/p62-ux-walkthrough.md`](acceptance/p62-ux-walkthrough.md)，
      问题按 P1/P2/P3 分级。

### 非目标

- 不修改安装脚本、CLI 行为、错误码语义、录制格式或教程正文。
- 不重复建立性能基线；P62 只做功能与文档一致性走查。
- 不创建 tag、不直接修改 `main`。

### 执行结果（2026-12-13）

- 安装后 smoke 4/4 通过；首跑、验收闭环、成员流、审批流、回放/对比与 HTTP 渠道均跑通。
- 未发现 P1；记录 3 个 P2（教程版本号过期、`stop`/`quit` 录制语义不一致、`takeover deliver`
  JSON 引号提示不足）与 3 个 P3（帮助分组、`--wait` 默认值、顶层帮助示例）。
- `tests/acceptance`：34 passed, 3 skipped；全量 pytest：`600 passed, 4 skipped`。
- 验收记录：[`docs/acceptance/p62-ux-walkthrough.md`](acceptance/p62-ux-walkthrough.md)。

## P63 · 审批 / 回放 HTTP API 契约审计（`p63-contract-audit`）

**主题**：HTTP 渠道已经有审批列表、人工接管与任务快照，但缺少可回放的契约快照。
本轮把请求/响应结构与字段枚举固定下来，并用真实组织的审批与回放流程交叉验证。

### 目标清单

- [x] 新增 `tests/contract/http_api_snapshot.json`，记录 11 个端点的请求/响应 schema。
- [x] 校验 `state` / `decision` / `role` / `invitation status` / 错误码等闭合枚举。
- [x] 覆盖 13 条成功路径与 13 条错误路径，含 `401` / `404` / `405` / `400` / `500`。
- [x] 用真实组织走通“审批 → 接管 → 导出录制 → 回放”，回放后的 task 快照复用同一 schema。
- [x] 守护方法不允许时的 `Allow` 头、错误信封 `status` 与 `Cache-Control: no-store`。

### 非目标

- 不新增 HTTP 路由；仓库当前没有独立的 `/replay` 路由，“回放”通过录制导出/回放与
  同一份 task schema 校验覆盖。
- 不替代 `tests/cli/test_http_api.py` 的真实子进程 HTTP 行为测试。
- 不创建 tag、不直接修改 `main`。

### 执行结果（2026-12-13）

- 守卫边界：`tests/bench/test_bench_thresholds.py` 由 `21 passed` 增至 `26 passed`；
      P61 的 9 条关键路径全部有阈值且余量 ≥2×。
- 发布一致性：新增 `tests/release/test_release_checklist_scripts.py`，`6 passed`。
- 全量 pytest：`632 passed, 4 skipped`；ruff、format、mypy、可追溯性、文档计数与 CLI 示例全绿。
- 验收记录：[`docs/acceptance/p63-release-hardening.md`](acceptance/p63-release-hardening.md)。

## P64 · 审批 HTTP 回归与发布后监控（`p64-monitor-metrics`）

**主题**：P60 已补齐审批 UX 与 HTTP 错误信封，但回归用例没有覆盖接管路径的边界语义；
同时 v1.2.0 发布后缺少一份可执行的监控指标说明。本轮把审批 HTTP 闭环补成可回归的契约，
并把发布后应看的指标、基线、告警线与排查入口写入 `docs/OPS.md`。

### 目标清单

- [x] 审批 HTTP 闭环回归：空列表、鉴权、非法 JSON / 非对象 / 缺失或非法 `decision`、
      非字符串 `continue` payload、未知任务、非待审批任务、终态重复接管、取消后的审批清空、
      deliver 标量 payload 包装。
- [x] 未实现方法（PUT / PATCH / DELETE / OPTIONS）返回稳定 JSON 错误与正确 `Allow`，
      不再落到 `BaseHTTPRequestHandler` 的 501 HTML。
- [x] 新增 `docs/OPS.md`：数据源、指标定义、采集示例、告警分级、仪表盘布局、日志与追踪、
      发布后检查清单与已知边界。
- [x] 新增 `Org.metrics()` 与 `GET /metrics`：任务状态计数、终态失败率、审批积压与打回、
      角色状态、预算与监督状态；默认 JSON，`?format=prometheus` 输出 Prometheus 文本。
- [x] 新增 `GET /dashboard`：浏览器可读的任务、审批、预算与角色概览，30 秒自动刷新。
- [x] 新增 F-COMM-005 与监控场景文档，补 2 条 HTTP 契约测试与 2 条真实安装后的产品旅程。
- [x] 按 P61 相同的 3 轮 × 5 样本刷新基准，记录到 `docs/benchmarks.md` 第 11 节并与 P61 对比。
- [x] 并行线 `p64-par-bench` 在 P65 / P66 合入后的 `46817c9` 上独立复跑 3×5，记录到
      `docs/benchmarks.md` 第 12 节，作为第 11 节的交叉验证。
- [x] 同步 README、用户指南、CHANGELOG、ROADMAP 与验收记录的测试计数和文档入口。

### 非目标

- 不引入时序数据库、持久化指标历史或内置告警引擎；`/metrics` 是进程内当前快照。
- 不支持把令牌放进 URL 或查询参数；浏览器访问 `/dashboard` 需要反向代理注入
  `Authorization`，本地无令牌环境可直接打开。
- 不改变任务状态机、录制格式或错误码语义；仅补齐 HTTP 方法分派与错误信封的一致性。
- 不创建 tag、不直接修改 `main`。

### 执行结果（2026-12-14）

- HTTP 回归：`tests/cli/test_http_api.py` 在 rebase 后由 `18 passed` 增至 `20 passed`
      （P64 阶段累计从 10 增至 20）；全量 `718 passed, 4 skipped`。
- 监控 API/UI：`GET /metrics`（JSON / Prometheus 文本）与 `GET /dashboard` 均有真实子进程
  端到端覆盖，指标只返回计数与摘要。
- 产品旅程：`tests/acceptance/test_user_journey_pack.py` 新增 2 条，覆盖完成任务后的
  指标/面板一致性，以及审批积压出现、接管取消、指标归零的完整链路。
- 前置修复：`tests/bench/test_bench_thresholds.py` 恢复 `import os`，阈值套件 `27 passed`。
- 基准：3×5 刷新未发现可复现回归；`task-throughput` 约 3626 tasks/s，CLI 冷启动约 30.6ms。
- 并行线复跑：`p64-par-bench` 在 `46817c9` 上以相同 3×5 口径独立复跑，未发现回归；
  `task-throughput` 约 4612 tasks/s，CLI 冷启动约 28.9ms。见
  [`docs/benchmarks.md`](benchmarks.md) 第 12 节。
- 运维文档：新增 [`docs/OPS.md`](OPS.md)，内置指标与外部 Prometheus 的边界见第 8 节；
  基准对比见 [`docs/benchmarks.md`](benchmarks.md) 第 11 节。
- 验收记录：[`docs/acceptance/p64-monitor-metrics.md`](acceptance/p64-monitor-metrics.md)、
  [`docs/acceptance/p64-par-bench.md`](acceptance/p64-par-bench.md)。

## P65 · API 全流程产品验收（`p65-acceptance`）

**主题**：从产品使用者视角走查 `launch` / `submit` / `takeover` / `replay` / `compare`
与 HTTP 渠道的完整旅程，按 P0–P2 记录真实阻塞点，并直接修复其中可稳定复现的 P1。

### 目标清单

- [x] 覆盖 Python API 与 HTTP API 的提交、交付、审批、成员、回放、对比与错误路径。
- [x] 输出 P0–P2 分级问题清单，P2 至少给出修复建议。
- [x] 修复失败人类操作污染录制、回放/对比忽略 `scheduler.panics`、成员任务停在
      `delivered`、人工交付审批子任务后父任务停在 `running` 四个 P1。
- [x] 新增回归：失败操作不落录制、回放 panic 报 `replay_diverged`、成员任务直接成功、
      人工交付子任务唤醒父任务。
- [x] 同步 README、用户指南、FAQ、DESIGN、CHANGELOG、ROADMAP 与验收记录。

### 非目标

- 不新增人类“验收已交付任务”的 API/HTTP 端点；成员任务通过“发起方是人类”语义直接完成。
- 不重写回放/对比协议，不改变录制格式与任务状态机。
- 不创建 tag、不直接修改 `main`。

### 执行结果（2026-12-14）

- 全量测试 `678 passed, 4 skipped`；新增 4 条 e2e 回归，调整 2 条既有成员/回放断言。
- P1 修复：录制只写入真正生效的人类操作；回放与对比检查调度器 panic；成员发起任务
  成功交付后直接 `succeeded`；人工 `takeover deliver` 子任务后通知发起方并允许幂等验收。
- P2 已记录未修：Python 与 HTTP 的 takeover payload 校验不一致、`stop()` 后 `submit()`
  抛 `InternalError`、公开 Python API 示例缺少模型协议说明、`export_recording` 路径错误
  未包装、`load_recording` 返回普通 dict。
- 验收记录：[`docs/acceptance/p65-acceptance.md`](acceptance/p65-acceptance.md)。

## P66 · CLI+API 全链路产品验收（`p66-w13-acceptance`）

**主题**：从产品使用者视角，把“成员邀请 → 接受 → 角色变更 → 审批 → 回放”在 CLI 与 HTTP
两条入口上真实走通，按 P0–P2 记录阻塞点，并直接修复可稳定复现的 P1。

### 目标清单

- [x] 覆盖成员映射/分页筛选、邀请/接受/撤销、角色变更、审计、权限与生命周期边界。
- [x] 覆盖邀请接受页四状态（accepted / expired / revoked / unknown）与浏览器表单接受。
- [x] 覆盖交互式 shell 与 HTTP 的提交 → 审批 → 接管 → 父任务完成 → 导出 → 回放。
- [x] 覆盖回放/对比的正常、差异、缺失文件、损坏录制与未知任务错误路径。
- [x] 输出 P0–P2 分级问题清单，修复 P1 并同步教程/用户指南/FAQ/DESIGN。
- [x] 新增 CLI/e2e 与 HTTP 双层回归，更新 README、ROADMAP、CHANGELOG 与验收记录。

### 非目标

- 不新增顶层 `platoon takeover` 命令；审批接管仍通过交互式 shell 与 HTTP 路由完成。
- 不新增 `/replay` HTTP 路由；回放继续通过 CLI / Python API 与录制文件完成。
- 不改变任务状态机、录制格式或错误码语义。
- 不创建 tag、不直接修改 `main`。

### 执行结果（2026-12-14）

- 全量测试 `680 passed, 4 skipped`；新增 2 条回归，加强 2 条既有断言。
- P1 修复：人工 `takeover cancel` 审批中的子任务后通知发起方 agent，父任务不再永久
  `running`；`accept` 对已取消子任务返回 `task_already_ended` 可处理结果。
- P1 UX 修复：`--submit --wait` 的 `approval_required` 提示明确指向交互式 shell，并说明
  进程退出后任务不保留。
- P2 文档修复：教程中的 `approval_required` 示例、`invitation_exists` 与 `member_exists`
  的差异已与实际行为对齐。
- 验收记录：[`docs/acceptance/p66-cli-api-acceptance.md`](acceptance/p66-cli-api-acceptance.md)。

## P64-par-docs · 新用户上手与文档一致性（`p64-par-docs`）

**主题**：只按 README、QUICKSTART、教程与用户指南，从全新 venv 安装开始复走首跑、验收闭环、
成员、审批、回放/对比与 HTTP 渠道；对照命令行帮助、示例输出和文档承诺，修正会误导新用户的
偏差，并把 shell 退出录制语义补成与 `stop` 一致。

### 目标清单

- [x] 安装后 smoke、demo、hello 首跑、rework 打回/返工与确定性回放全部复跑。
- [x] 成员邀请/接受/改角色/审计/分页与人工审批 `continue` / `deliver` 闭环复跑。
- [x] 回放、对比、取消、错误路径与 HTTP 健康/鉴权/提交/审批/405/404 复跑。
- [x] 核对 README、QUICKSTART、教程、FAQ、用户指南与 CLI `--help` 的命令、输出和路径。
- [x] 修复默认 launch 未加载回合、shell `quit` 导出未停止状态、`deliver` JSON 引号说明缺失。
- [x] 补齐 help 成员分组、`--wait` 默认值与可执行顶层示例。
- [x] 验收报告写入 [`docs/acceptance/p64-par-docs.md`](acceptance/p64-par-docs.md)。

### 非目标

- 不验证真实 LLM、外部网络、工作区工具链或 Windows/PowerShell。
- 不改变任务状态机、录制格式、错误码语义或成员权限矩阵。
- 不建立性能基线；不创建 tag、不直接修改 `main`。

### 执行结果（2026-12-14）

- 全量测试 `681 passed, 4 skipped`；新增 1 条 shell `quit` 自动导出回归，加强 2 条 help 断言。
- P2 修复：README/QUICKSTART 的默认 launch 示例改为显式加载 demo 回合；shell `quit` / EOF
  先停止组织再导出（`cancelled/org_stopped`）；教程与 FAQ 补 `takeover deliver` JSON 单引号说明。
- P3 修复：`platoon --help` 新增成员管理分组，顶层 `run` 示例补 `--submit`，`run --help` 显示
  `--wait` 默认 5 秒，QUICKSTART 检查单回放路径与教程 JSON 节选标注同步。
- 验收记录：[`docs/acceptance/p64-par-docs.md`](acceptance/p64-par-docs.md)。

## P65-par-ux · 新用户图文教程与文档检查（`p65-par-ux`）

**主题**：对照最新 `main`（含 P67 顶层远程审批 `platoon approvals` / `platoon takeover`）复核
README、QUICKSTART 与五篇新手教程，修正合并后重新出现的帮助分组、命令示例与测试计数漂移；
把 `tools/check_docs.py` 从“README + 用户指南”扩展到面向新用户的全部文档和帮助分组。

### 目标清单

- [x] 复走安装、首跑、验收闭环、成员/审批、回放/对比与 HTTP 渠道的教程命令。
- [x] 复核顶层远程审批：HTTP 提交任务、`approvals` 查询、`takeover continue` 完成闭环。
- [x] 修复 `platoon --help` 丢失“远程审批”分组及用户指南“只能在 shell 执行”的过时说明。
- [x] 修复教程第 4 篇远程审批示例的令牌作用域与缺少提交步骤问题。
- [x] 同步 README、用户指南、路线图与 CHANGELOG 的测试计数和 MVP 覆盖。
- [x] 加强 `check_docs.py`：帮助分组、命令引用、教程索引、当前基线计数与全部用户文档链接。
- [x] 验收报告写入 [`docs/acceptance/p65-par-ux.md`](acceptance/p65-par-ux.md)。

### 非目标

- 不改变任务状态机、HTTP 路由、成员权限或错误码语义。
- 不验证真实 LLM、外部网络、工作区工具链或 Windows/PowerShell。

### 执行结果（2026-12-14）

- 全量测试 `726 passed, 4 skipped`；新增 5 条文档检查单元测试，CLI UX 用例同时守住
  “远程审批”与“成员管理”分组。
- P2 修复：恢复 `platoon --help` 的“远程审批”分组；教程第 4 篇远程审批示例改为显式令牌、
  先经 `POST /tasks` 提交任务，再 `approvals` / `takeover`。
- P2/P3 修复：README、用户指南、QUICKSTART、FAQ 与教程索引补齐顶层远程审批入口和令牌作用域
  说明；测试计数与 MVP 覆盖更新为 `726 passed, 4 skipped`、`51/51`。
- 工具加强：`check_docs.py` 现在校验帮助分组完整性、用户文档中的 `platoon <命令>` 引用、
  教程索引、README / 用户指南 / 路线图 / CHANGELOG 的当前基线计数，以及全部用户文档的相对链接。
- 验收记录：[`docs/acceptance/p65-par-ux.md`](acceptance/p65-par-ux.md)。

## P69 · P68 发布闭环后的 CLI 端到端回归（`p69-mainline-iter`）

**主题**：在 P68 收口审批 / 回放边界后，用真实安装产物复走 CLI 完整旅程（安装 → 运行 →
错误路径），并清理 P65 已知 P2 中两项不改变产品语义的一致性缺口。

### 目标清单

- [x] 新增 3 条安装后 CLI 产品旅程：待审批回放、取消审批回放、声明/启动/回放/远程审批错误路径。
- [x] 收敛 P65-05：Python `Org.takeover` 与 HTTP 共用 payload 规则。
- [x] 收敛 P65-06：组织停止后的写操作返回稳定 `invalid_state`。
- [x] 按 TDD 先确认新 e2e 用例为红，再实现至绿。
- [x] 同步 README、用户指南、路线图、CHANGELOG 与验收记录。
- [x] 验收报告写入 [`docs/acceptance/p69-mainline-iter.md`](acceptance/p69-mainline-iter.md)。

### 非目标

- 不改变任务状态机、HTTP 路由、录制格式或成员权限矩阵。
- 不新增错误码，不调整发布版本号。
- 不创建 tag、不直接修改 `main`。

### 执行结果（2026-12-14）

- 全量测试 `731 passed, 4 skipped`；新增 5 条用例（3 条安装后 CLI 旅程 + 2 条 e2e 回归）。
- P65-05：`continue` 拒绝缺失、空串或非字符串，`deliver` 拒绝缺失 payload，`cancel` 忽略可选
  payload；HTTP 侧同步收紧空串判断。
- P65-06：`stop()` 后的 `submit` / `cancel` / `takeover` / `publish` 返回
  `invalid_state`（“组织已停止”），查询与 `export_recording` 保持可用。
- 验收记录：[`docs/acceptance/p69-mainline-iter.md`](acceptance/p69-mainline-iter.md)。

## P70 · Windows/Android 安装到首次抓包产品验收（`p70-docs`）

**主题**：从产品使用者视角，把 Windows 与 Android/Termux 的「安装 → 版本确认 → 首次运行 →
首次抓包 → 确定性回放」走通，输出验收报告与可执行的截图清单；不把脚本解析或容器结果升级为
真机结论。

### 目标清单

- [x] 在 Termux aarch64 容器中真实执行 `install.sh` 安装 smoke、首次 run、录制/trace 抓取与 replay。
- [x] 核对 Windows 6 个 PowerShell 入口、`install.ps1` / `demo.ps1` 流程与 CI 覆盖边界。
- [x] 输出 [`docs/acceptance/p70-docs.md`](acceptance/p70-docs.md) 产品验收报告。
- [x] 输出 [`docs/acceptance/p70-docs-screenshots.md`](acceptance/p70-docs-screenshots.md)
      Windows W-01 ～ W-08、Android A-01 ～ A-08 截图清单。
- [x] 修复 README 首次运行缺少 Windows 等价命令、PLATFORMS Termux 一键安装未文档化。
- [x] 同步 README、PLATFORMS、USER-GUIDE、CHANGELOG 与当前测试计数。
- [x] 分支基于最近可全绿基线 `d51c99c`，推送时 behind = 4（满足 `behind <= 5`）。

### 非目标

- 不新增平台实现，不修改任务状态机、HTTP 路由、录制格式或成员权限矩阵。
- 不把 Termux 容器结果写成 Android 真机通过；不把 PowerShell 解析写成 Windows 整机通过。
- 不实现网络层 pcap 抓包；本报告的“首次抓包”指录制 + trace NDJSON。
- 不创建 tag、不直接修改 `main`。

### 执行结果（2026-12-14）

- 测量窗口 load average 约 60–80、约 80% 用户态 CPU；3×5 多数关键路径比第 12 节高
  1.3–2.9 倍、个别微基准高约 5 倍，已明确标注为高负载观测，不作为回归判定。
- 同负载 5 对交替 A/B：API / CLI 关键路径 p50 比值 0.68–0.94、p95 比值 0.76–1.02，
  均低于 1.10 回归线；相对第 12 节没有可复现回归，本轮不修改产品代码。
- 代码面：`git diff 46817c9..1f765b3 -- src/platoon` 只涉及 CLI、HTTP、`Org.metrics()`
  与远程审批模块；调度/任务/快照/录制/spec/决策热路径未改动。
- 全量测试：`734 passed, 4 skipped`（宿主机内存压力下单进程全量运行被中断，按目录分块复跑）；
  `tests/bench` 40 passed，`tests/acceptance` 36 passed / 3 skipped。
- 验收记录：[`docs/acceptance/p69-perf-bench.md`](acceptance/p69-perf-bench.md)。

## P70 · P69 重构后的 API 套件基准复跑（`p70-perf`）

**主题**：在 P69 三组重构合入后的最新 `main`（`e59a77f`）上复跑 API 套件基准，确认重构
没有拖慢启动、任务链路与 CLI 冷启动，并把结果固化为新的同机观察线。

### 目标清单

- [x] 基于 `origin/main@e59a77f` 新建 `p70-perf`，在独立 worktree 中测量，不改 `main`。
- [x] 预热后跑 3 轮 × 每场景 5 样本，覆盖 spec / decision / pipeline / e2e 与 CLI 冷启动。
- [x] 记录 API 关键路径 p50 / p95，并与第 13 节 `1f765b3`、第 12 节 `46817c9` 双基线对比。
- [x] 对关键路径做同负载交替 A/B（e2e 各 5 对、CLI 各 12 对），排除宿主机负载漂移。
- [x] 结论写入 [`docs/benchmarks.md`](benchmarks.md) 第 14 节与验收记录。

### 非目标

- 不做 HTTP 网络端点压测；HTTP 契约与错误语义由 P63 / P64 / P67 覆盖。
- 不修改调度、任务状态机、快照、录制、spec、决策链路、CLI 路由或错误码语义。
- 不在本轮升级目标机 / 跨机器性能承诺；不创建 tag、不直接修改 `main`。

### 执行结果（2026-12-14）

- 3×5（预热后 3 轮，窗口 load average 5–9）：launch roles=1 2.199 / 2.601ms、
  roles=8 3.736 / 3.937ms、task-direct 0.221 / 0.328ms、task-pm 0.335 / 0.420ms、
  task-throughput 0.238ms（约 4195/s）、cli-cold-start 33.732 / 33.968ms。
- 同负载 A/B 相对第 13 节 `1f765b3`：p50 比值 0.99–1.05、p95 比值 0.97–1.22；
  相对第 12 节 `46817c9`：e2e 5 对 0.97–1.01、CLI 12 对 1.064 / 1.058。
  均低于 1.10 回归线，未发现需要修复的性能回归。
- CLI 冷启动相对第 12 节稳定高 6.4%，相对第 13 节为 0.992，增量来自 P65–P67 的远程审批
  命令与提示表；低于回归线，记录为后续独立优化项。
- 附带修复：`origin/main` 上 P69 三组重构分支合并后 `tests/support/` 冲突未消解，
  导致 12 个 collection error 与 40+ 个运行期失败；本轮恢复统一导出与缺失导入，
  测试断言语义不变。
- 全量测试：`745 passed, 4 skipped`（749 collected，按目录分块执行）；`tests/bench`
  40 passed，`tests/acceptance` 39 passed / 3 skipped。
- 验收记录：[`docs/acceptance/p70-perf.md`](acceptance/p70-perf.md)。

## P82 · I2 标准接口与集成注册表（`p82-i2-standard-interfaces`）

**主题**：把 Integration Epic 的 I2 标准接口落到最新 `origin/main`：platoon 暴露
liveness、统一版本、带 HTTP 请求观测的指标与 tracekit NDJSON 尾部端点；维护
`docs/integration-registry.md` 供 nexus-ui / watchtower-go 发现服务；同时修复合并基线
遗留的测试支撑故障。

### 目标清单

- [x] 基于 `origin/main@b396c6a` 新建 `p82-i2-standard-interfaces`，不直接修改或推送 `main`。
- [x] 先补回归用例：`/healthz`、`/version`、`/api/trace/tail`、指标计数与 `PLTN_` 环境前缀。
- [x] `GET /healthz` 返回 `{ok,status,uptime,version}`，`GET /version` 返回 `{version}`，均无需令牌。
- [x] `/metrics` JSON 与 Prometheus 文本新增 `requests_total`、`errors_total`、`latency_ms_p99`。
- [x] `GET /api/trace/tail?lines=200` 返回 tracekit NDJSON 尾部，未开启 trace 时返回空文本。
- [x] 新增 `docs/integration-registry.md`，登记 platoon 与组合演示服务的 health/metrics/trace
      路径及互不冲突的本地端口。
- [x] 运行期环境变量支持 `PLTN_*` 前缀并保持 `PLATOON_*` 兼容。
- [x] 修复 `origin/main` 合并后 `tests/support` 与 `tests/cli/test_http_api.py` 的收集/运行回归，
      整理 `tests/e2e/test_integration_crosscheck.py` lint 格式。
- [x] 同步 README、用户指南、OPS、TRACING、INTEGRATION、CHANGELOG、路线图与验收记录。
- [x] 全量测试、ruff、format、mypy、trace、docs、健康度与 CLI 示例检查全绿。

### 非目标

- 不改变任务状态机、任务路由、错误码语义、录制格式与成员权限矩阵。
- 不引入新构建链或外部运行时依赖；不修改 tracekit vendored SDK。
- 不创建 tag、不调整版本号、不直接修改或推送 `main`。

### 执行结果（2026-12-19）

- 新增 3 条用例：标准接口三件套、指标请求观测、`PLTN_*` 环境变量前缀。
- `GET /metrics` 请求计数含当前抓取、`errors_total` 统计 4xx/5xx、p99 基于最近 10000 次
  已完成请求；Prometheus 对应 `platoon_requests_total`、`platoon_errors_total`、
  `platoon_latency_ms_p99`。
- 注册表 `docs/integration-registry.md` 可被 nexus-ui 与 watchtower-go 的 Markdown/YAML
  解析器直接读取；platoon 的 `trace` 指向新增的 `/api/trace/tail`。
- 全量测试 `811 passed, 4 skipped`；验收记录：
  [`docs/acceptance/p82-i2-standard-interfaces.md`](acceptance/p82-i2-standard-interfaces.md)。

## P84 · I3/I4 重派入口（`p84-i3-redispatch`）

**主题**：在最新 `origin/main@b8d38b6` 上补齐 platoon 的 `POST /api/redispatch`，让
nexus-ui（I3）驾驶舱与 watchtower-go（I4）巡检器的重派调用链真正落到组织任务；
同时修复 P83 合并遗留的测试支撑重复定义，恢复全量测试与文档计数一致。

### 目标清单

- [x] 基于 `origin/main@b8d38b6` 新建 `p84-i3-redispatch`，不直接修改或推送 `main`。
- [x] 先补回归用例：鉴权失败、非法 JSON / 字段、合法重派返回 `202` 与任务快照、
      非法方法与未知角色不创建任务。
- [x] 新增 `POST /api/redispatch`：请求体 `work_package` 必填且非空，可选 `reason`、
      `service`、`detail` 与 `to`；省略 `to` 时交给组织根角色。
- [x] 成功时生成正常组织任务（可查询、可录制回放），返回 `ok` / `redispatched` /
      规范化字段 / `task` 与任务快照；并记录 `platoon.redispatch` trace 事件。
- [x] 沿用共享令牌鉴权、`invalid_request` / `unknown_agent` / `method_not_allowed`
      错误语义与 1 MiB 请求体上限；`GET` / `PUT` 等返回 `405` + `Allow: POST`。
- [x] 修复 `tests/support/cli.py` 中 P83 合并遗留的 `process_env` / `cli_env` /
      `free_port` 重复定义与 `project_version(root)` 参数缺失。
- [x] 同步 README、用户指南、INTEGRATION、集成注册表、OPS、TRACING、CHANGELOG、
      路线图与验收记录，并更新当前测试计数。
- [x] 全量测试、ruff、format、mypy、trace、docs、健康度与 CLI 示例检查全绿。

### 非目标

- 不改变任务状态机、任务路由、错误码语义、录制格式与成员权限矩阵。
- 不引入新构建链或外部运行时依赖；不接入真实集群故障注入（I5 / G-INT 真实闭环另行列账）。
- 不创建 tag、不调整版本号、不直接修改或推送 `main`。

### 执行结果（2026-12-19）

- 新增 2 条 HTTP 契约用例，覆盖 nexus-ui / watchtower-go 请求形状（含 `service` / `detail` /
  `to`）、鉴权、合法重派创建可执行任务、12 类非法请求与未知角色、方法不允许与无副作用。
- `POST /api/redispatch` 返回 `202` JSON，附带 `ok: true`、`redispatched: true`、`task` 与
  完整任务快照；GET / PUT 返回 `405` 且 `Allow: POST`。
- 全量测试 `818 passed, 5 skipped`；验收记录：
  [`docs/acceptance/p84-i3-redispatch.md`](acceptance/p84-i3-redispatch.md)。

## P85 · 安装 venv 前置探测与 fail-fast（`p85-install-venv`）

**主题**：处理 issue #52。Debian/Ubuntu 最小系统缺少 `python3-venv` 时，原 `install.sh`
会继续创建失败的 venv 并落入“请检查网络 / pip”的通用提示，误导排查方向；本轮在最新
`origin/main@aebb40d` 上把 venv 可用性检查前移，并给出按发行版可直接执行的修复命令。

### 目标清单

- [x] 基于 `origin/main@aebb40d` 新建 `p85-install-venv`，不直接修改或推送 `main`。
- [x] 先补回归用例：模拟缺少 `venv` 模块与 `python -m venv` 执行失败两条路径。
- [x] 创建 venv 前探测 `venv` / `ensurepip`；缺 `venv` 时在创建目录前退出，不留下半成品。
- [x] `python -m venv --without-pip` 失败或未生成 venv 入口时立即中止，不再触发网络导向提示。
- [x] 按 Debian/Ubuntu、Fedora/RHEL/CentOS、Alpine、Arch、openSUSE 与 macOS 给出安装命令；
      Debian/Ubuntu 同时给出版本化 `python3.X-venv` 与 `python3-venv` 元包。
- [x] 修复主线合并后 `tests/support/cli.py` 缺失的 `process_env` / `cli_env` / `run_cli` 导出。
- [x] 同步 README、QUICKSTART、RELEASE、USER-GUIDE、PLATFORMS、CHANGELOG、路线图与验收记录。
- [x] 全量测试、ruff、format、mypy、trace、docs、健康度与 CLI 示例检查全绿。

### 非目标

- 不改变 `--without-pip` 与 `scripts/bootstrap_pip.sh` 的 pip 引导策略；缺 `ensurepip` 仍可继续安装。
- 不自动调用 `sudo` 或修改系统包管理器；脚本只输出命令并退出。
- 不改变任务状态机、HTTP 路由、录制格式与错误码语义；不创建 tag、不调整版本号。

### 执行结果（2026-12-19）

- 安装器回归 `tests/release/test_install_release.py`：`21 passed`（含新增 2 条 issue #52 用例）。
- 缺 `venv` 时退出码非 0、不创建半成品 venv 目录，stderr 给出发行版安装命令且不出现
  “请检查网络”或 `Traceback`；`python -m venv` 失败路径同样立即中止。
- 全量测试 `820 passed, 5 skipped`；验收记录：
  [`docs/acceptance/p85-install-venv-fail-fast.md`](acceptance/p85-install-venv-fail-fast.md)。

## P86 · G-INT 故障注入闭环排练（`p86-gint-rehearsal`）

**主题**：推进 issue #53（Integration Epic W-I1~I5），把 G-INT 验收链路
“探测发现 → trace 定位 → platoon 重派 → 修复 → nexus-ui 全程可见”固化为可重复执行的
排练脚本与报告；使用真实 platoon HTTP 服务与真实 Go 二进制取证，同时为无 Go 的 CI
提供明确标注的合同替身模式；顺带修复 P85 合并再次引入的测试支撑重复定义。

### 目标清单

- [x] 基于 `origin/main@b4ca640` 新建 `p86-gint-rehearsal`，不修改或推送 `main`，不触碰其它节点分支。
- [x] 先补验收用例：合同替身闭环 9/9、`--require-real` 缺二进制的拒绝边界、显式二进制缺失的稳定错误。
- [x] 新增 `scripts/gint_rehearsal.py`：启动真实 `platoon serve` 与 tracekit；目标支持真实
      floweye 进程或 503/200 合同替身；watchtower-go / nexus-ui 支持真实二进制或合同替身，
      报告逐项标注模式；`--contract-doubles` 强制替身，`--require-real` 强制三者全真实。
- [x] 注入一次故障并校验：watchtower 连续失败达到阈值、`POST /api/redispatch` 返回 `202`、
      `/api/trace/tail` 定位 `platoon.redispatch` 与任务 ID、重派任务成功交付、
      platoon 指标收口、恢复后失败清零且不重复重派、nexus-ui 故障与恢复全程可见。
- [x] 生成 JSON 摘要与 Markdown 报告，报告包含组件模式表、检查明细与未宣称边界。
- [x] 修复 P85 合并再次引入的 `tests/support/cli.py` 重复定义（`process_env` / `cli_env` /
      `run_cli`）与其导致的 `process_env ↔ src_env` 递归，补测试支撑自检。
- [x] 同步 README、USER-GUIDE 计数、INTEGRATION、集成注册表、CHANGELOG、路线图、
      验收索引与验收记录。
- [x] 全量测试、ruff、format、mypy、trace、docs、健康度与 CLI 示例检查全绿。

### 非目标

- 不修改 watchtower-go / nexus-ui / floweye 仓库；watchtower-go 当前无故障注入命令，
  因此由排练脚本在目标进程边界注入故障，真实 watchtower-go 负责探测、阈值与重派。
- 不宣称 15 个项目全量真实联调、真实集群故障注入或 I5 网络全家桶链路已经完成。
- 不改变 platoon 任务状态机、HTTP 契约、录制格式与版本号；不创建 tag。

### 执行结果（2026-12-19）

- 真实模式：真实 platoon + `floweye@dced81b` + `watchtower-go@05e401c` + `nexus-ui@66d1938`
  构建的二进制在 `--require-real` 下 `9/9` 通过；报告见
  [`docs/acceptance/p86-gint-rehearsal.md`](acceptance/p86-gint-rehearsal.md)。
- 合同替身模式：`--contract-doubles` 下 `9/9` 通过，pytest 验收用例覆盖报告组件模式与边界；
  `--require-real` 缺少二进制时稳定返回 `1` 且不落报告。
- 全量测试 `826 passed, 6 skipped`（832 条收集）；验收记录：
  [`docs/acceptance/p86-gint.md`](acceptance/p86-gint.md)。

## P87 第二轮 · 全量耗时 Top-20 归因与长稳再扩一轮（`p87-par-bench`）

**主题**：在 P87 第一轮合并后的 `826 passed, 6 skipped` 基线上补一份全量耗时 Top-20
分布与最慢模块归因，再把长稳/回放与重派循环各扩一轮并记录单用例时长与内存峰值；
只动测试循环轮次与文档，不改产品行为。

### 目标清单

- [x] 基于 `origin/main@8963435` 新建 `p87-par-bench`，不修改或推送 `main`。
- [x] 运行全量 pytest 基线，产出 Top-20 用例耗时、模块聚合归因与最慢链路结论。
- [x] 将长稳/回放闭环由 52 轮扩展到 56 轮（112 个任务），保留断线截断恢复回放。
- [x] 将 `POST /api/redispatch` 与 G-INT 排练链路长稳循环由 36 轮扩展到 40 轮。
- [x] 用 `/usr/bin/time -v` 记录单用例墙钟耗时与最大常驻内存峰值。
- [x] 新增验收记录并同步 README 验收索引、ROADMAP 基线与 P86 收集计数。

### 非目标

- 不改变任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号。
- 不新增测试用例，不把绝对耗时作为 CI 硬门槛；不创建 tag。

### 执行结果（2026-12-19）

- 全量基线 `826 passed, 6 skipped in 217.94s (0:03:37)`；Top-3 安装/首次旅程用例
  占 65.0%，前 3 个模块占 67.7%。
- 长稳 56 轮单用例 0.25s / 43,712 KiB；重派 40 轮单用例 0.33s / 38,776 KiB；
  两 HTTP 用例同进程 0.59s / 48,436 KiB。
- 全量测试 `826 passed, 6 skipped`（832 条收集）；验收记录：
  [`docs/acceptance/p87-par-bench.md`](acceptance/p87-par-bench.md)。

## P88 · 第三轮长稳回归与全量基线核对（`p88-par-soak`）

**主题**：在 P87-i5 合入后的 `828 passed, 6 skipped` 基线上核对全量 pytest 基线，
给出最慢 10 个用例的加速或拆分建议，再把长稳/回放与重派循环扩到第三轮并记录单用例
耗时与内存峰值；只动测试循环轮次与文档，不改产品行为。

### 目标清单

- [x] 基于 `origin/main@235fdea` 新建 `p88-par-soak`，不修改或推送 `main`。
- [x] 核对全量基线（834 条收集，`828 passed, 6 skipped`），修复文档漂移。
- [x] 产出最慢 10 个用例清单与逐条加速/拆分建议。
- [x] 将长稳/回放闭环由 56 轮扩展到 64 轮（128 个任务），保留断线截断恢复回放。
- [x] 将 `POST /api/redispatch` 与 G-INT 排练链路长稳循环由 40 轮扩展到 48 轮。
- [x] 用 `/usr/bin/time -v` 记录第三轮单用例墙钟耗时与最大常驻内存峰值。
- [x] 新增验收记录并同步 README 验收索引、ROADMAP/PLATFORMS/跨平台当前计数。

### 非目标

- 不改变任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号。
- 不重构安装流程或测试夹具；不把绝对耗时作为 CI 硬门槛；不创建 tag。

### 执行结果（2026-12-19）

- 全量基线 `828 passed, 6 skipped`（834 条收集）；首轮发现 ROADMAP 计数漂移并已修复。
- 长稳 64 轮单用例 0.36s / 44,296 KiB；重派 48 轮单用例 0.44s / 48,492 KiB；
  G-INT 48 轮 0.34s / 39,124 KiB。
- 验收记录：[`docs/acceptance/p88-par-soak.md`](acceptance/p88-par-soak.md)。

## P89 · I5 真实服务边界探针：certwarden 与 cake-control（`p89-next`）

**主题**：P88 合入后八个 I5 链路跳仍全部为 `contract_double`；`certwarden` 与
`cake-control` 已能以独立临时配置启动真实进程，但缺少对真实健康、就绪、认证、版本与
指标表面契约的自动取证。P89 在同一排练脚本中追加可选真实边界探针，记录实际契约差异，
同时保持八跳仍为明确标注的合同替身。

### 目标清单

- [x] 基于 `origin/main@f26fee4` 新建 `p89-next`，不修改或推送 `main`，不修改 sibling 仓库。
- [x] 先补验收用例：缺失 `--certwarden` / `--cake-control` 二进制稳定拒绝、双探针
      11/11 与契约差异报告、认证契约破坏时 9/10 失败面，并保留 P88 9/9 与
      `--require-real` 边界。
- [x] 为 `scripts/i5_netlink_rehearsal.py` 新增 `--certwarden PATH`：以隔离临时
      `server.yaml` / 数据目录 / 备份目录启动 `warden-server serve`，校验 `/healthz`、
      `/readyz`、Prometheus `/metrics`，记录 `/version` 与 `/api/trace/tail` 404 差异。
- [x] 新增 `--cake-control PATH`：以隔离临时 SQLite / Unix socket / loopback 监听启动
      `cake-control -config`，校验 Bearer 认证、`/v1/healthz`、`/v1/version`、未激活策略
      时 `/v1/readyz` 503 与 Prometheus `/metrics`，记录 `/v1` 前缀与顶层 404 差异。
- [x] 报告与 JSON 摘要分别标记 `certwarden-probe` / `cake-control-probe` 为
      `real_binary`，八跳继续全部标注 `contract_double`，不宣称真实八项目或 15 项目完成。
- [x] 生成真实二进制证据报告 `11/11`，同步 README、USER-GUIDE、INTEGRATION、
      集成注册表、CHANGELOG、路线图、跨平台计数与验收索引。
- [x] 全量测试、ruff、format、mypy、trace、docs、健康度与 CLI 示例检查全绿。

### 非目标

- 不把 certwarden / cake-control 探针进程接入八跳链路，不执行策略激活、证书签发、
  TUN 数据面或真实 tracekit 串联。
- 不修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；不创建 tag。

### 执行结果（2026-12-19）

- 真实证据：`certwarden@9835463`、`cake-control@8f764c3`、`tun-cake@a10c467` 构建的
  二进制在 `--contract-doubles --require-real` 下 `11/11` 通过，八个 I5 链路跳仍全部为
  `contract_double`；报告见
  [`docs/acceptance/p89-i5-service-probes-report.md`](acceptance/p89-i5-service-probes-report.md)。
- 全量测试 `834 passed, 6 skipped`（840 条收集）；验收记录：
  [`docs/acceptance/p89-i5-service-probes.md`](acceptance/p89-i5-service-probes.md)。

## P90 · I5 真实 fwdstack 数据面边界探针（`p90-next`）

**主题**：P89 合入后八个 I5 链路跳仍全部为 `contract_double`；`fwdstack` 已能以
`-version` / `-platform-info` / `-check-config` / `-run-for` 提供真实 CLI 与有界数据面
生命周期，但缺少对真实版本、平台、配置回显、生命周期与 tracekit NDJSON，以及缺少 HTTP
标准接口的自动取证。P90 在同一排练脚本中追加可选真实 fwdstack 边界探针，同时保持八跳
仍为明确标注的合同替身。

### 目标清单

- [x] 基于 `origin/main@1972f6c` 新建 `p90-next`，不修改或推送 `main`，不修改 sibling 仓库。
- [x] 先补验收用例：缺失 `--fwdstack` 稳定拒绝、真实/替身探针 10/10 与契约差异报告、
      tracekit 事件缺失时 9/10 失败面，并保留 P87/P88/P89 9/9 与 11/11 边界。
- [x] 为 `scripts/i5_netlink_rehearsal.py` 新增 `--fwdstack PATH`：以隔离临时配置、
      独立 trace 目录与配置/状态目录运行 `-version`、`-platform-info`、`-check-config`、
      `-print-config`、`-run-for 150ms`，校验 tracekit `dataplane.start` /
      `dataplane.stop` 共享 trace id，并记录 `-listen` 被拒绝与 HTTP 契约差异。
- [x] 报告与 JSON 摘要标记 `fwdstack-probe` 为 `real_binary`，八跳继续全部标注
      `contract_double`，不宣称真实八项目或 15 项目完成。
- [x] 生成真实二进制证据报告 `12/12`，同步 README、USER-GUIDE、INTEGRATION、
      集成注册表、CHANGELOG、路线图、跨平台计数与验收索引。
- [x] 全量测试、ruff、format、mypy、trace、docs、健康度与 CLI 示例检查全绿。

### 非目标

- 不把 fwdstack 探针进程接入八跳链路，不打开真实 TUN、不验证转发数据面、NAT 或端口映射。
- 不修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；不创建 tag。

### 执行结果（2026-12-19）

- 真实证据：`fwdstack@b381b88` 构建的二进制与 P89 的 certwarden / cake-control /
  tun-cake 二进制在 `--contract-doubles --require-real` 下 `12/12` 通过，八个 I5 链路跳
  仍全部为 `contract_double`；报告见
  [`docs/acceptance/p90-i5-fwdstack-probe-report.md`](acceptance/p90-i5-fwdstack-probe-report.md)。
- 全量测试 `836 passed, 6 skipped`（842 条收集）；验收记录：
  [`docs/acceptance/p90-i5-fwdstack-probe.md`](acceptance/p90-i5-fwdstack-probe.md)。

## P91 · I5 真实 tun-cake / agent-runtime / agent-fleet 边界探针（`p91-next`）

**主题**：P90 合入后八个 I5 链路跳仍全部为 `contract_double`；`tun-cake` 仅通过
`--tun-cake` 执行 `netlink check`，daemon 的 HTTP/指标/状态/tracekit 表面与
`agent-runtime` / `agent-fleet` 的真实进程边界尚未自动取证。P91 在同一排练脚本中追加
三个可选真实边界探针，并记录与 I2 标准接口的契约差异，同时保持八跳仍为明确标注的合同
替身。

### 目标清单

- [x] 基于 `origin/main@75894ac` 新建 `p91-next`，不修改或推送 `main`，不修改 sibling 仓库。
- [x] 先补验收用例：三个新探针缺失二进制时的稳定拒绝、真实/替身组合探针 12/12 与契约
      差异报告、探针失败面 9/11，并保留 P87/P88/P89/P90 9/9、10/10、11/11、12/12 边界。
- [x] 为 `scripts/i5_netlink_rehearsal.py` 新增 `--tun-cake-probe PATH`：隔离临时目录与
      临时 TUN 名称下启动 `tun-cake -run`，校验 CLI/配置、`/healthz`、`/metrics`、
      `/status`、`/version` 与 tracekit `session.start` / `session.stop` 共享 trace id，
      记录 `/api/trace/tail` 为 404 的契约差异。
- [x] 新增 `--agent-runtime PATH`：隔离临时配置下校验 `version`/`doctor`/`serve`、公开
      `/healthz` `/version` `/metrics` `/api/trace/tail`、Bearer `/v1/healthz`
      `/v1/version` 与 tracekit 进程/API 生命周期。
- [x] 新增 `--agent-fleet PATH`：隔离临时 SQLite/锁/token 配置下校验
      `version`/`doctor`/`coord`、公开 `/v1/healthz` `/v1/version`、Bearer `/v1/nodes`
      `/v1/metrics`，并记录 `/v1` 前缀、metrics 认证与缺少 trace 尾部的契约差异。
- [x] 报告与 JSON 摘要标记三个探针组件为 `real_binary`，八跳继续全部标注
      `contract_double`，不宣称真实八项目或 15 项目完成。
- [x] 生成真实二进制证据报告 `15/15`，同步 README、USER-GUIDE、INTEGRATION、
      集成注册表、CHANGELOG、路线图、跨平台计数与验收索引。
- [x] 全量测试、ruff、format、mypy、trace、docs、健康度与 CLI 示例检查全绿。

### 非目标

- 不把真实探针进程接入八跳链路；tun-cake 探针不发送真实数据包、不验证整形/转发/策略效果；
  agent-runtime 探针不调用模型、不运行会话/工具/沙箱任务；agent-fleet 探针不注册节点、
  不创建任务、不验证调度或 SSE。
- 不修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；不创建 tag。

### 执行结果（2026-12-19）

- 真实证据：P91 构建的 `tun-cake@0.5.0`、`agent-runtime@0.8.0-dev`、`agent-fleet@dev`
  与 P89/P90 的 certwarden / cake-control / fwdstack / tun-cake 二进制在
  `--contract-doubles --require-real` 下 `15/15` 通过，八个 I5 链路跳仍全部为
  `contract_double`；报告见
  [`docs/acceptance/p91-i5-boundary-probes-report.md`](acceptance/p91-i5-boundary-probes-report.md)。
- 全量测试 `838 passed, 6 skipped`（844 条收集）；验收记录：
  [`docs/acceptance/p91-i5-boundary-probes.md`](acceptance/p91-i5-boundary-probes.md)。

## P92 · I5 真实 tracekit CLI 闭环探针（`p92-next`）

**主题**：P91 合入后八个 I5 链路跳仍全部为 `contract_double`；排练虽用 Python SDK 写出
tracekit NDJSON 并直接解析，但尚未由真实 tracekit CLI 对 I5 全链证据执行统计、过滤查询与
tail 快照，且修复重放命名为独立 `repaired_trace_id` 却仍由合同替身写入主 trace id。
P92 在同一排练脚本中追加可选真实 tracekit CLI 闭环探针，修复重放 trace id 的写入分离，
同时保持八跳仍为明确标注的合同替身。

### 目标清单

- [x] 基于 `origin/main@de13c4b` 新建 `p92-next`，不修改或推送 `main`，不修改 sibling 仓库。
- [x] 先补验收用例：`--tracekit` 缺失二进制时的稳定拒绝、真实/替身组合探针 10/10、
      少一跳查询时 9/10 失败面，并保留 P87/P88/P89/P90/P91 既有边界。
- [x] 为 `scripts/i5_netlink_rehearsal.py` 新增 `--tracekit PATH`：将真实 platoon
      `/api/trace/tail` 与八个合同替身 NDJSON 复制到隔离临时目录，依次运行真实 tracekit
      `version`、全量 `stats`、修复重放 trace 过滤 `stats`、`query --event netlink.hop.*`、
      `audit.fault` / `netlink.redispatch` / `platoon.redispatch` 查询与 `tail -n 3` 快照。
- [x] 修复修复重放 trace id 写入：重放前把合同替身当前 trace id 切换为
      `repaired_trace_id`，使主 trace 保留初始链路与故障注入证据，修复重放八跳与
      `audit.chain` 独立成段并可被真实 tracekit 按 trace id 查询。
- [x] 报告与 JSON 摘要新增 `tracekit-probe` / `tracekit_probe=real_binary`，八跳继续全部
      标注 `contract_double`，不宣称真实八项目或 15 项目完成。
- [x] 生成真实二进制证据报告 `16/16`，同步 README、USER-GUIDE、INTEGRATION、
      集成注册表、CHANGELOG、路线图、跨平台计数与验收记录。
- [x] 全量测试、ruff、format、mypy、trace、docs、健康度与 CLI 示例检查全绿。

### 非目标

- 不把真实 tracekit CLI 或任何真实服务探针接入八跳链路；闭环探针只读取隔离临时目录中
  的 NDJSON 段副本，不证明真实网络服务写入 trace 或数据面能力。
- 不修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；不创建 tag。

### 执行结果（2026-12-19）

- 真实证据：P92 构建的 `tracekit@0.5.0` 与 P91/P90/P89 的 tun-cake / agent-runtime /
  agent-fleet / fwdstack / certwarden / cake-control 二进制在
  `--contract-doubles --require-real` 下 `16/16` 通过；真实 tracekit CLI 统计 9 段 59 条
  事件，修复重放 trace `events=17,hops=8/8`、`query_hops=16`、`query_hop_coverage=8/8`、
  `query_fault=1`、`query_netlink=1`、`query_platoon=1`、`tail=3`，八个 I5 链路跳仍全部为
  `contract_double`；报告见
  [`docs/acceptance/p92-i5-tracekit-probe-report.md`](acceptance/p92-i5-tracekit-probe-report.md)。
- 全量测试 `840 passed, 6 skipped`（846 条收集）；验收记录：
  [`docs/acceptance/p92-i5-tracekit-probe.md`](acceptance/p92-i5-tracekit-probe.md)。

## P93 · I5 八跳故障注入矩阵（`p93-next`）

**主题**：P92 合入后 I5 排练只按单个 `--fault-hop` 验证一次故障注入与修复重放；八个
链路跳中其余七跳虽可按参数指定，却没有证据证明每一跳都能作为故障点停在正确位置、
触发独立 `platoon.redispatch` 重派并完成修复重放。P93 在同一 I5 排练上新增八跳故障
注入矩阵脚本，逐跳在独立临时环境执行并汇总主 trace、修复重放 trace、重派 trace 与
任务 ID，同时把子排练的故障定位字段稳定输出到 JSON 摘要。

### 目标清单

- [x] 基于 `origin/main@66b2de4` 新建 `p93-next`，不修改或推送 `main`，不修改 sibling 仓库。
- [x] 为 `scripts/i5_netlink_rehearsal.py` 的 JSON 摘要补充 `failed_hop`、
      `fault_completed`、`fault_health_status`、`repaired_trace_id` 与
      `redispatch_trace_id`，保留 P87–P92 的检查数量与报告标题兼容。
- [x] 新增 `scripts/i5_fault_matrix.py`：按 quicktunnel → cake-control → tun-cake →
      fwdstack → certwarden → certmesh → logboat → gopaste 顺序逐跳执行隔离
      `--fault-hop <hop>` 子排练，校验故障前完成跳数、观察 `failed_hop`、503 健康、
      任务收口、主/修复重放/重派 trace id 与全部检查通过，输出 Markdown 报告与 JSON 摘要；
      支持 `--hops` 子集与 P88–P92 探针参数透传，未知/空跳稳定拒绝，子排练失败仍落失败报告
      且不输出 traceback。
- [x] 先补验收用例：`tests/acceptance/test_i5_fault_matrix.py` 覆盖八跳全量合同替身矩阵
      `8/8` 跳 `72/72` 检查、空/未知跳拒绝，以及缺失 tracekit 二进制时子排练失败传播。
- [x] 生成真实探针证据报告：八跳逐跳各携带 tun-cake / certwarden / cake-control /
      fwdstack / tun-cake-probe / agent-runtime / agent-fleet / tracekit 探针，
      `128/128` 检查通过，八个 I5 链路跳仍全部标注 `contract_double`。
- [x] 同步 README、USER-GUIDE 计数、INTEGRATION、集成注册表、CHANGELOG、路线图、
      跨平台计数、验收索引与验收记录。
- [x] 全量测试、ruff、format、mypy、trace、docs、健康度与 CLI 示例检查全绿。

### 非目标

- 不把任何真实服务探针或 tracekit CLI 探针接入八跳链路；矩阵只放大故障跳覆盖范围，
  不宣称 I5 网络全家桶已在真实八项目或真实集群完成。
- 不模拟同时多故障、不修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；
  不创建 tag。

### 执行结果（2026-12-20）

- 真实证据：八个故障跳逐一以真实 platoon 重派与完整真实探针组合运行，矩阵
  `8/8` 跳、`128/128` 项检查通过；每跳都在预期故障前完成跳数后停在目标跳、
  `failed_hop=<hop>`、503 健康、独立重派 trace id 与修复重放 trace id，修复重放完成
  八跳且任务交付 `i5-netlink-repair`；八个 I5 链路跳仍全部为 `contract_double`。报告见
  [`docs/acceptance/p93-i5-fault-matrix-report.md`](acceptance/p93-i5-fault-matrix-report.md)。
- 全量测试 `843 passed, 6 skipped`（849 条收集）；验收记录：
  [`docs/acceptance/p93-i5-fault-matrix.md`](acceptance/p93-i5-fault-matrix.md)。

## P94 · I5 故障 trace 边界与三类 trace 隔离（`p94-next`）

**主题**：P93 的八跳故障矩阵已经逐跳校验故障前完成跳数、`failed_hop`、503 健康、重派与
修复重放，但 trace 证据仍停留在事件存在与 trace id 非空：没有核验主 trace 的故障尝试是否
严格停在目标跳（故障跳唯一 `status=503` 的 `netlink.hop.failed`、后续跳不写事件）、
`audit.fault` / `netlink.redispatch` 是否归属主 trace、修复重放 trace 是否不含 failed、
以及 `platoon.redispatch` 是否落在与主 trace、修复重放 trace 两两分离的第 3 个重派 trace。
P94 在同一排练与矩阵上补齐上述 trace 边界核验，并让真实 tracekit CLI 探针按三个 trace
分别过滤查询。

### 目标清单

- [x] 基于 `origin/main@b32ab14` 新建 `p94-next`，不修改或推送 `main`，不修改 sibling 仓库。
- [x] `scripts/i5_netlink_rehearsal.py` 新增 `_trace_boundary_evidence`：核对主 trace 前序
      跳双份 start/end、故障跳 1 条 start/end + 1 条 `status=503` failed、后续跳仅初始
      八跳事件（主 trace hop 事件数 `17 + 2 * index`）、`audit.fault` 与
      `netlink.redispatch` 归属主 trace；修复重放 trace 8 跳各 1 次 start/end、0 failed、
      1 条 `audit.chain`；重派 trace 1 条 `platoon.redispatch`；主/修复/重派 trace id 两两
      分离。JSON 摘要与报告输出 `trace_boundary` / `trace_boundary_ok`，全链收口检查纳入
      trace 边界。
- [x] 真实 tracekit CLI 探针改为按主 trace 查询 `netlink.hop.*`（含唯一 503 failed）、
      `audit.fault`、`netlink.redispatch`，按重派 trace 查询 `platoon.redispatch` 并校验
      trace 分离，详情输出 `main_hops` / `main_failed` / `main_fault` / `main_netlink` /
      `redispatch_trace` / `trace_separation`；保持 P92 报告标题与 16 项全探针检查数量兼容。
- [x] `scripts/i5_fault_matrix.py` 逐跳校验 `trace_boundary` 字段与三 trace 分离，报告新增
      主/修复 trace 事件列、trace 边界说明及子排练失败检查提取，JSON 摘要新增
      `trace_boundary_ok` / `trace_boundary_passed_hops` 与每跳事件计数字段。
- [x] 先补验收用例：`tests/acceptance/test_i5_trace_boundary.py` 覆盖八跳矩阵 trace 边界
      `8/8`（主 trace 事件 `17..31`）、单跳排练 `trace_boundary` 字段与报告、以及错误
      trace 边界被矩阵稳定拒绝并写失败报告（无 traceback）。
- [x] 生成真实探针证据报告：完整真实探针组合下矩阵 `8/8` 跳、`128/128` 检查、trace 边界
      `8/8` 通过，真实 tracekit 单跳详情含 `main_hops=27; main_failed=1; main_fault=1;
      main_netlink=1; trace_separation=yes`，八个 I5 链路跳仍全部 `contract_double`。
- [x] 同步 README、USER-GUIDE 计数、INTEGRATION、集成注册表、CHANGELOG、路线图、跨平台
      计数、验收索引与验收记录。
- [x] 全量测试、ruff、format、mypy、trace、docs、健康度与 CLI 示例检查全绿。

### 非目标

- 不把任何真实服务探针或 tracekit CLI 探针接入八跳链路；trace 边界只证明合同替身写出的
  NDJSON 与 platoon tracekit 可按三个 trace 定位故障、修复与重派，不证明真实网络数据面、
  真实数据包转发或真实集群故障注入。
- 不模拟同时多故障、不修改 platoon 产品代码、任务状态机、HTTP 契约、录制格式与版本号；
  不创建 tag。

### 执行结果（2026-12-20）

- 真实证据：八跳故障矩阵逐跳携带完整真实探针组合，`8/8` 跳、`128/128` 检查、trace 边界
  `8/8` 通过；每跳主 trace hop 事件分别 `17/19/21/23/25/27/29/31` 且均唯一 failed=1，
  修复重放 trace 均 16 条 hop 事件（failed=0）与 1 条 `audit.chain`，`audit.fault` /
  `netlink.redispatch` 各 1 条在主 trace，重派 trace 各 1 条 `platoon.redispatch`，三个
  trace id 两两分离；八个 I5 链路跳仍全部为 `contract_double`。报告见
  [`docs/acceptance/p94-i5-trace-boundary-report.md`](acceptance/p94-i5-trace-boundary-report.md)。
- 全量测试 `846 passed, 6 skipped`（852 条收集）；验收记录：
  [`docs/acceptance/p94-i5-trace-boundary.md`](acceptance/p94-i5-trace-boundary.md)。

## P94-par · 第九轮长稳回归与慢用例持续优化（`p94-par-soak`）

**主题**：在 P93-next 合入后的 `846 passed, 6 skipped` 基线上核对全量 pytest 基线，
把长稳/回放与重派循环扩到第九轮并记录单用例耗时与内存峰值，将 I5 八跳故障注入矩阵的
隔离子排练并行执行以缩短全量墙钟耗时；保留全部验收断言与边界，不改产品行为。

### 目标清单

- [x] 基于 `origin/main@b32ab14` 新建 `p94-par-soak`，不修改或推送 `main`。
- [x] 核对全量基线（852 条收集，`846 passed, 6 skipped`），同步跨平台看板计数漂移。
- [x] 将长稳/回放闭环由 104 轮扩展到 112 轮（224 个任务），保留断线截断恢复回放。
- [x] 将 `POST /api/redispatch` 与 G-INT 排练链路长稳循环由 88 轮扩展到 96 轮。
- [x] 将八跳故障矩阵的独立临时环境子排练并行化（最多 4 并发），保持报告/摘要顺序与内容确定性。
- [x] 用 `/usr/bin/time -v` 记录第九轮单用例墙钟耗时与最大常驻内存峰值。
- [x] 新增验收记录并同步 README 验收索引、ROADMAP/PLATFORMS/跨平台当前计数。

### 非目标

- 不改变任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号。
- 不跳过真实安装旅程的安装步骤；不把绝对耗时作为 CI 硬门槛；不创建 tag。

### 执行结果（2026-12-20）

- 全量基线 `846 passed, 6 skipped`（852 条收集），文档当前计数与验收索引同步。
- 长稳 112 轮单用例 0.25s / 49,600 KiB；重派 96 轮单用例 0.35s / 49,592 KiB；
  G-INT 96 轮 0.22s / 38,684 KiB；两 HTTP 用例同进程 0.39s / 39,056 KiB。
- 八跳故障矩阵并行化后主用例 3.42s（基线 13.93s），3 条矩阵用例全部通过。
- 验收记录：[`docs/acceptance/p94-par-soak.md`](acceptance/p94-par-soak.md)。

## P95 · I5 三 trace NDJSON 事件契约与逐跳序列校验（`p95-next`）

**主题**：在 P94 的故障 trace 边界与三类 trace 隔离基础上，补齐 tracekit NDJSON 记录字段、
逐跳事件序列、完整事件集合与重派字段契约校验，并让八跳故障矩阵逐跳校验该事件契约；保留
全部既有探针与 `contract_double` 边界，不改产品行为。

### 目标清单

- [x] 基于 `origin/main@d8c0a60` 新建 `p95-next`，不修改或推送 `main`，不修改 sibling 仓库。
- [x] `scripts/i5_netlink_rehearsal.py` 新增 `_trace_contract_evidence`：校验主 trace 与修复
      重放 trace 的 NDJSON 记录字段（v/ts/level/trace/event/kv）、逐跳事件序列、hop 字段与
      artifact、`fault.injected` / `fault.repaired` / `audit.chain` / `audit.fault` /
      `netlink.redispatch` 与 platoon `platoon.redispatch` 契约；主 trace 事件数严格为
      `22 + 2 * index + extra_chain`（gopaste 为 37，其余 22..34），修复 trace 17 条。
- [x] 排练 JSON 摘要与报告新增 `trace_contract` / `trace_contract_ok` 与契约参数行，全链收口
      检查纳入事件契约条件；既有 P87–P94 参数、检查数量与报告标题保持兼容。
- [x] `scripts/i5_fault_matrix.py` 逐跳校验 `trace_contract` 字段与零错误计数，JSON 摘要新增
      `trace_contract_ok` / `trace_contract_passed_hops` 与每跳契约计数字段，报告新增“trace
      事件契约”列、契约说明与通过率；并行子排练遇到 `Address already in use` 瞬态端口冲突
      时最多重跑 3 次。
- [x] 扩展现有验收用例覆盖八跳矩阵事件契约（`22..37` / `17`）、单跳排练字段与报告、以及
      错误 event contract 被矩阵稳定拒绝并写失败报告（无 traceback）；不新增测试条数。
- [x] 生成真实探针组合报告：矩阵 `8/8` 跳、`128/128` 检查、事件契约 `8/8` 通过；八个 I5
      链路跳仍全部为 `contract_double`。
- [x] 追加同步 INTEGRATION、集成注册表、README、CHANGELOG 与 ROADMAP（仅文件末尾追加），
      新增 P95 验收记录与报告；基线计数保持 `846 passed, 6 skipped`（852 条收集）。
- [x] 全量测试、ruff、format、mypy、trace、docs、健康度与 CLI 示例检查全绿。

### 非目标

- 不改变任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号；不创建 tag。
- 不把真实二进制探针接入八跳链路，不宣称真实八项目或 15 项目全量真实联调完成，也不宣称
  同时多故障或真实集群故障注入。

### 执行结果（2026-12-20）

- 八跳矩阵真实探针组合 `8/8` 跳、`128/128` 检查、`trace_contract_ok=true`、
  `trace_contract_passed_hops=8`；主 trace 事件数 `22/24/26/28/30/32/34/37`，修复 trace
  均 17 条，schema / 序列 / 事件集合错误均为 0；报告见
  [`docs/acceptance/p95-i5-trace-contract-report.md`](acceptance/p95-i5-trace-contract-report.md)。
- 全量测试 `846 passed, 6 skipped`（852 条收集）；验收记录：
  [`docs/acceptance/p95-i5-trace-contract.md`](acceptance/p95-i5-trace-contract.md)。

## P95-par · 第十轮长稳回归、并行负载加固与基线核对（`p95-par-soak`）

**主题**：在 P94-par 合入后的 `846 passed, 6 skipped` 基线上核对全量 pytest，把长稳/回放
与重派循环扩到第十轮并记录单用例耗时与内存峰值，并修复 I5 八跳故障矩阵在并行负载下因
空闲端口 TOCTOU 抢占导致的偶发 `Address already in use`，保留全部验收断言与边界。

### 目标清单

- [x] 基于 `origin/main@d8c0a60` 新建 `p95-par-soak`，不修改或推送 `main`。
- [x] 核对全量基线（852 条收集，`846 passed, 6 skipped`），确认文档计数无漂移。
- [x] 将长稳/回放闭环由 112 轮扩展到 120 轮（240 个任务），保留断线截断恢复回放。
- [x] 将 `POST /api/redispatch` 与 G-INT 排练链路长稳循环由 96 轮扩展到 104 轮。
- [x] 加固 I5 排练与矩阵并行负载：替身 `EADDRINUSE` 换端口重试、注册表延后写入、
      platoon listening 日志与健康双校验及换端口重试、trace 尾部瞬时重试与超时余量。
- [x] 3 路并发复测矩阵/Trace 边界用例全绿，保留全部 trace 边界与报告断言。
- [x] 用 `/usr/bin/time -v` 记录第十轮单用例墙钟耗时与最大常驻内存峰值。
- [x] 新增验收记录并追加 README 验收索引与 ROADMAP P95 分节，不改既有章节编号。

### 非目标

- 不改变产品代码、任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号。
- 不跳过真实安装旅程的安装步骤；不弱化 trace 边界或失败面断言；不创建 tag。

### 执行结果（2026-12-20）

- 全量基线 `846 passed, 6 skipped`（852 条收集），文档当前计数与验收索引同步。
- 长稳 120 轮单用例 0.19s / 49,500 KiB；重派 104 轮单用例 0.22s / 38,644 KiB；
  G-INT 104 轮 0.24s / 38,668 KiB；两 HTTP 用例同进程 0.61s / 38,944 KiB。
- I5 并行矩阵加固后单次矩阵与 trace 边界用例 `6 passed in 7.76s`（RSS 33,540 KiB），
  3 路并发重复执行均 `6 passed`；全部验收断言与报告字段保持不变。
- 验收记录：[`docs/acceptance/p95-par-soak.md`](acceptance/p95-par-soak.md)。

## P96-par · 第十一轮长稳回归、全量基线核对与资源峰值记录（`p96-par-soak`）

**主题**：在 P95-par 合入后的 `846 passed, 6 skipped` 基线上核对全量 pytest，把长稳/回放
与重派循环扩到第十一轮并记录单用例耗时与内存峰值，复核最慢用例并保留全部验收断言与边界。

### 目标清单

- [x] 基于 `origin/main@d715d53` 新建 `p96-par-soak`，不修改或推送 `main`。
- [x] 核对全量基线（852 条收集，`846 passed, 6 skipped`），确认文档计数无漂移。
- [x] 将长稳/回放闭环由 120 轮扩展到 128 轮（256 个任务），保留断线截断恢复回放。
- [x] 将 `POST /api/redispatch` 与 G-INT 排练链路长稳循环由 104 轮扩展到 112 轮。
- [x] 复核基线最慢用例：最慢 3 条为真实安装/venv 复用且保留完整语义，I5 并行矩阵沿用
      P95 端口与启动加固且未再出现偶发失败。
- [x] 用 `/usr/bin/time -v` 记录第十一轮单用例墙钟耗时与最大常驻内存峰值。
- [x] 新增验收记录并追加 README 验收索引与 ROADMAP P96 分节，不改既有章节编号。

### 非目标

- 不改变产品代码、任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号。
- 不跳过真实安装旅程的安装步骤；不弱化 trace 边界或并行断言；不创建 tag。

### 执行结果（2026-12-20）

- 全量基线 `846 passed, 6 skipped`（852 条收集），文档当前计数与验收索引同步。
- 长稳 128 轮单用例 0.18s / 50,804 KiB；重派 112 轮单用例 0.29s / 48,568 KiB；
  G-INT 112 轮 0.21s / 38,568 KiB；两 HTTP 用例同进程 0.40s / 38,840 KiB。
- 验收记录：[`docs/acceptance/p96-par-soak.md`](acceptance/p96-par-soak.md)。

## P96 · I5 真实 tracekit CLI 逐跳闭环矩阵校验（`p96-next`）

**主题**：P95 已把三 trace NDJSON 字段、逐跳序列与事件集合纳入排练和矩阵校验，但真实
`tracekit` CLI 探针仍只作为单次排练的检查明细存在，矩阵没有逐跳核对 CLI 的 stats、
query、tail 结果与主/修复/重派 trace 的预期计数。P96 把 tracekit CLI 证据结构化并接入
八跳故障矩阵，保留全部 `contract_double` 边界与既有探针，不改产品行为。

### 目标清单

- [x] 基于 `origin/main@d715d53` 新建 `p96-next`，不修改或推送 `main`，不修改 sibling 仓库。
- [x] `scripts/i5_netlink_rehearsal.py` 的 `_run_tracekit_probe` 返回 `(Check, evidence)`，
      JSON 摘要新增 `tracekit_evidence` / `tracekit_probe_ok`，报告新增真实 tracekit CLI
      探针证据行；evidence 覆盖版本、stats 段数/事件数/必需事件名、修复 trace stats、
      修复/主 query、`audit.fault` / `netlink.redispatch` / `platoon.redispatch` 查询、
      trace 分离、tail 与 `contract_gap`。
- [x] `scripts/i5_fault_matrix.py` 逐跳校验 `tracekit_evidence`：指定 `--tracekit` 或子排练
      报告 `real_binary` 时，版本/stats/query/tail/三 trace 分离/`contract_gap` 任一不满足
      即失败并写入失败明细；报告新增“tracekit CLI 闭环”列与通过率，JSON 摘要新增
      `tracekit_probe_requested` / `tracekit_probe_ok` / `tracekit_probe_passed_hops` 与每跳
      tracekit 计数字段；未指定时明确写未运行，不误报失败。
- [x] 扩展现有验收用例覆盖成功 evidence、丢跳 tracekit 失败 evidence、矩阵正反两路校验
      与报告通过率；不新增测试条数，基线保持 `846 passed, 6 skipped`（852 条收集）。
- [x] 生成真实探针组合报告：矩阵 `8/8` 跳、`128/128` 检查、tracekit CLI 闭环 `8/8` 通过；
      八个 I5 链路跳仍全部为 `contract_double`。
- [x] 追加同步 INTEGRATION、集成注册表、README、CHANGELOG 与 ROADMAP（仅文件末尾追加），
      新增 P96 验收记录与报告。
- [x] 全量测试、ruff、format、mypy、trace、docs、健康度与 CLI 示例检查全绿。

### 非目标

- 不把真实二进制探针接入八跳链路，不宣称真实八项目或 15 项目全量真实联调完成，也不宣称
  同时多故障或真实集群故障注入。
- 不改变任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号；不创建 tag。

### 执行结果（2026-12-20）

- 真实探针组合下八跳矩阵 `8/8` 跳、`128/128` 检查、`tracekit_probe_ok=true`、
  `tracekit_probe_passed_hops=8`；每跳 stats 事件 `49/51/53/55/57/59/61/64`，修复 trace
  stats 均 17 条，修复 query 均 16 条且 8/8 覆盖，主 query `17..31` 且唯一 failed=1，
  tail 均 3 条，`contract_gap=none`；报告见
  [`docs/acceptance/p96-i5-tracekit-matrix-report.md`](acceptance/p96-i5-tracekit-matrix-report.md)。
- 全量测试 `846 passed, 6 skipped`（852 条收集）；验收记录：
  [`docs/acceptance/p96-i5-tracekit-matrix.md`](acceptance/p96-i5-tracekit-matrix.md)。

## P97-par · 第十二轮长稳回归、全量基线核对与矩阵并发调优（`p97-par-soak`）

**主题**：在 P96-par 与 P96-next 合入后的 `846 passed, 6 skipped` 基线上核对全量
pytest，把长稳/回放与重派循环扩到第十二轮并记录单用例耗时与内存峰值，调优八跳故障
矩阵子排练并发度，保留全部验收断言与边界。

### 目标清单

- [x] 基于 `origin/main@5b8345f` 新建 `p97-par-soak`，不修改或推送 `main`。
- [x] 核对全量基线（852 条收集，`846 passed, 6 skipped`），确认文档计数无漂移。
- [x] 将长稳/回放闭环由 128 轮扩展到 136 轮（272 个任务），保留断线截断恢复回放。
- [x] 将 `POST /api/redispatch` 与 G-INT 排练链路长稳循环由 112 轮扩展到 120 轮。
- [x] 将八跳故障矩阵子排练并发度由 `min(4, len(selected))` 调优为
      `min(8, len(selected))`，保持报告/摘要顺序与内容确定性。
- [x] 用 `/usr/bin/time -v` 记录第十二轮单用例墙钟耗时与最大常驻内存峰值。
- [x] 新增验收记录并追加 README 验收索引与 ROADMAP P97 分节，不改既有章节编号。

### 非目标

- 不改变产品代码、任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号。
- 不跳过真实安装旅程的安装步骤；不弱化 trace 边界或并行断言；不创建 tag。

### 执行结果（2026-12-20）

- 全量基线 `846 passed, 6 skipped`（852 条收集），文档当前计数与验收索引同步。
- 长稳 136 轮单用例 0.38s / 51,336 KiB；重派 120 轮单用例 0.48s / 48,500 KiB；
  G-INT 120 轮 0.32s / 38,588 KiB；两 HTTP 用例同进程 0.54s / 38,624 KiB。
- 八跳矩阵两条主用例并发度调到 8 后 3 轮复测均 `2 passed`（pytest
  `5.52s` / `5.56s` / `3.70s`，墙钟 `5.65s` / `5.70s` / `3.85s`，最大 RSS
  `34,212 KiB`），保留全部检查与 trace 契约断言。
- 验收记录：[`docs/acceptance/p97-par-soak.md`](acceptance/p97-par-soak.md)。

## P98-par · 第十三轮长稳回归、全量基线核对与资源峰值记录（`p98-par-soak`）

**主题**：在 P97-par 合入后的 `846 passed, 6 skipped` 基线上核对全量 pytest，把长稳/回放
与重派循环扩到第十三轮并记录单用例耗时与内存峰值，复核最慢用例并保留全部验收断言与边界。

### 目标清单

- [x] 基于 `origin/main@cb10b35` 新建 `p98-par-soak`，不修改或推送 `main`。
- [x] 核对全量基线（852 条收集，`846 passed, 6 skipped`），确认文档计数无漂移。
- [x] 将长稳/回放闭环由 136 轮扩展到 144 轮（288 个任务），保留断线截断恢复回放。
- [x] 将 `POST /api/redispatch` 与 G-INT 排练链路长稳循环由 120 轮扩展到 128 轮。
- [x] 复核基线最慢用例：最慢 3 条为真实安装/venv 复用且保留完整语义，I5 并行矩阵沿用
      P95 端口与启动加固及 P97 并发度调优且未再出现偶发失败。
- [x] 用 `/usr/bin/time -v` 记录第十三轮单用例墙钟耗时与最大常驻内存峰值。
- [x] 新增验收记录并追加 README 验收索引与 ROADMAP P98 分节，不改既有章节编号。

### 非目标

- 不改变产品代码、任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号。
- 不跳过真实安装旅程的安装步骤；不弱化 trace 边界或并行断言；不创建 tag。

### 执行结果（2026-12-20）

- 全量基线 `846 passed, 6 skipped`（852 条收集，246.58s），文档当前计数与验收索引同步。
- 长稳 144 轮单用例 0.17s / 51,564 KiB；重派 128 轮单用例 0.11s / 39,048 KiB；
  G-INT 128 轮 0.15s / 39,076 KiB；两 HTTP 用例同进程 0.69s / 39,252 KiB。
- 最慢 3 条仍为真实安装/venv 复用（约 39–60s），安装拆解显示 pip 引导下载占主导；
  不跳过或弱化安装步骤，详见验收记录。
- 验收记录：[`docs/acceptance/p98-par-soak.md`](acceptance/p98-par-soak.md)。

## P97-next-r3 · I5 多故障级联注入排练（`p97-next-r3`）

**主题**：P93/P94/P95/P96 只覆盖“逐一隔离的单故障注入”与单故障的三 trace 契约；
真实排障常见同一链路同时多处故障、修复一处后链路继续撞上下一个故障。本轮新增真实
多故障级联排练：在同一个真实 `python -m platoon serve` 子进程与同一组八个合同替身上
同时注入多个 503，按链路顺序逐跳定位、重派、收口并推进，最后全链修复重放。

### 目标清单

- [x] 基于 `origin/main@e00bf5d` 新建 `p97-next-r3`，不修改或推送 `main`，不修改 sibling 仓库。
- [x] 重写 `scripts/i5_multifault_rehearsal.py`：复用 `scripts/i5_netlink_rehearsal.py` 的
      真实 serve 子进程与八个合同替身，删除上一轮写死 `total=8` / `passed=8` / trace id /
      报告结论的伪结果字典，所有检查条件改为真实 HTTP、trace 尾部与任务快照驱动。
- [x] 支持 `--fault-hops` 多故障（≥2、按八跳链路顺序归一化），逐跳核对 attempt trace 的
      hop 事件序列 `2 * 故障跳索引 + 1`、`audit.fault`、`netlink.redispatch`、
      `platoon.redispatch`、`i5-netlink-repair` 交付与 503 健康。
- [x] 修复一跳后以新的 attempt trace 重跑链路，验证链路越过已修复跳并推进到下一个故障跳
      （`completed_count` 严格单调），最后以新的修复重放 trace 完成八跳并核对重派任务数
      等于故障跳数。
- [x] 新增 `tests/acceptance/test_i5_multifault_rehearsal.py`（3 条，只跑子进程）：两故障
      级联、三故障单调推进、非法参数（单跳/未知跳/重复跳）拒绝且不落报告。
- [x] 生成真实报告与验收记录，并追加 INTEGRATION、README、CHANGELOG 与 ROADMAP 新分节，
      不改既有章节编号。
- [x] 全量测试、ruff、format、版本与文档计数检查全绿后推送分支。

### 非目标

- 不改变产品代码、任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号。
- 不把真实二进制探针接入八跳链路，不宣称真实八项目/15 项目全量真实联调或真实集群故障
  注入；不创建 tag。

### 执行结果（2026-12-20）

- 两故障级联（`--fault-hops certmesh,quicktunnel`）：`13/13` 检查通过，按链路顺序处理为
  `quicktunnel -> certmesh`，已完成跳 `0 -> 5`，每跳 `audit.fault` / `netlink.redispatch` /
  `platoon.redispatch` 各 1 条，任务 `t1`/`t2` 均 `succeeded` 并交付 `i5-netlink-repair`，
  attempt hop 事件 `1/1` 与 `11/11`，修复重放 `16/16`，
  `metrics_tasks={total:2, non_terminal:0, succeeded:2}`。
- 三故障级联（`--fault-hops gopaste,tun-cake,fwdstack`）：`16/16` 检查通过，已完成跳
  `2/3/7`，attempt hop 事件 `5/7/15`，3 个任务与 3 个 attempt trace 互不相同。
- 报告见
  [`docs/acceptance/p97-i5-multifault-cascade-report.md`](acceptance/p97-i5-multifault-cascade-report.md)，
  验收记录见 [`docs/acceptance/p97-i5-multifault-cascade.md`](acceptance/p97-i5-multifault-cascade.md)。

### 执行结果补充（并行全量运行暴露的真实缺陷）

- 首次全量并行运行时 `tests/acceptance/test_i5_fault_matrix.py` 的 `gopaste` 子排练出现
  3 项检查失败：`POST /api/redispatch` 返回 `404`、trace 定位为空、重派任务等待超时。
  根因是 `PlatoonServer.start()` 在端口冲突时会换端口，而 `_collect` 仍沿用启动前算出的
  `platoon_url`，请求因此打到被抢占端口上的合同替身。
- 修复：`scripts/i5_netlink_rehearsal.py` 与 `scripts/i5_multifault_rehearsal.py` 统一改用
  `platoon.base_url`，并新增 `_platoon_identity_ok` 用 `/health` 的
  `ok`/`version`/`roles` 确认对端是本次 platoon；准备阶段检查由硬编码 `True` 改为真实
  身份校验，摘要与报告输出 `url` / `identity`。
- 修复后全量 `849 passed, 6 skipped`（855 条收集，墙钟 `3:30.95`，最大 RSS
  `88,312 KiB`），八跳矩阵与多故障级联用例均稳定通过。

## P101 · 共享知识并发写入冲突检测（`p101-kb-conflict`）

**主题**：补齐 `FEATURES.md` 里唯一“语义写清但实现与测试都为空”的共享知识能力
`F-STATE-003`。此前 `write_kb` 只有“owner 覆盖”一条路径，两个 owner 侧写者并发
读-改-写时，后写的一方会把另一方刚提交的更新静默覆盖；`tools/check_trace.py --all`
也把 `F-STATE-003` 列为“尚无测试的功能点”。

### 目标清单

- [x] 基于 `origin/main@b911059` 新建 `p101-next`，不修改或推送 `main`。
- [x] `KnowledgeBase.write()` 新增可选 `base_version`：与当前版本一致才写入并递增，
      不一致时抛 `kb_version_conflict`，值与版本都不变。
- [x] `write_kb` 动作支持 `base_version`；冲突时在 `action_result.detail` 返回
      `{"key", "current_version"}`，调用方可直接带新版本重试。
- [x] 不声明 `base_version` 的写入保持历史行为；`base_version` 非正整数按
      `invalid_request` 拒绝且不写入。
- [x] 新增对外错误码 `kb_version_conflict`，同步错误码目录、`platoon errors --json`、
      用户指南 6.6 表格、`tests/contract` 两份边界快照与修复提示。
- [x] 新增 5 条真实 e2e 用例（当前版本写入成功、过期版本被拒并回报当前版本、
      冲突后重读重试成功、无 `base_version` 保持旧语义、非正整数拒绝），
      并做“关掉冲突判定必失败”的反向自查。
- [x] 追加本 ROADMAP 分节、README 验收索引、CHANGELOG 条目与验收记录，
      不改既有章节编号。

### 非目标

- 不做自动重试、不做跨进程乐观锁、不引入新的持久化格式；共享知识仍只在运行中的组织内存里。
- 不改变 `read_kb` / `kb_get` 语义、任务状态机、调度、HTTP 路由、依赖或版本号；不创建 tag。

### 执行结果（2026-12-20）

- `tests/e2e/test_comm_state_budget.py -q -k STATE_003`：`5 passed`；同文件整组 `15 passed`。
- `tests/cli/test_cli_error_catalog.py` + `tests/contract`：`75 passed`（错误码目录、
  用户指南 6.6、CLI/HTTP 边界快照与 HTTP schema 枚举全部对齐）。
- 反向自查：把基准版本比较改成恒不触发后，过期版本用例立即失败，确认断言打在真实分支上。
- `python tools/check_trace.py --all`：`F-STATE-003` 从“尚无测试的功能点”列表消失。
- 验收记录：[`docs/acceptance/p101-kb-version-conflict.md`](acceptance/p101-kb-version-conflict.md)。

## P102 · 具名模型档位（`p102-next`）

**主题**：补齐 `FEATURES.md` 里语义已写清、但实现与测试都还是空的 `F-AGENT-002`
模型档位。此前角色的 `model` 只能是模型名本身，多角色共用一套模型配置时只能逐条复制；
换模型必须逐个改角色声明，改漏一处就会出现角色间模型漂移。本轮把“档位名 -> 模型名”
收进组织声明顶层 `models`，角色写档位名即可共用同一份配置。

### 目标清单

- [x] 基于 `origin/main@d7152b5` 新建 `p102-next`，不修改或推送 `main`。
- [x] 组织声明新增顶层 `models`（`档位名 -> 模型名`），解析为不可变 `OrgSpec.models`。
- [x] 角色 `model` 既可写档位名，也可直接写模型名；两种写法共存，未声明档位时行为不变。
- [x] 运行时使用解析后的实际模型：`AgentRunner` 拿到的是生效模型，`agents()` 报告真实模型名。
- [x] 换档只改 `models` 一行，所有引用该档位的角色一起换；档位可被多个角色共用。
- [x] `platoon validate --json` 增加 `models` 与 `effective_models`，可直接核对当前生效模型。
- [x] 校验：`models` 必须是映射、档位名不能是保留字 `scripted`、档位模型名必须非空，
      违反时按 `invalid_org_spec` 拒绝启动并给出字段位置。
- [x] 启动检查按解析后的模型名执行：档位模型不可用时以 `model_unavailable` 失败，
      原因里给真实模型名而不是档位名，不回退到其它模型。
- [x] 新增 8 条真实 e2e 用例（生效模型、换档切换、多角色共用、未声明档位兼容、
      档位模型不可用、保留字拒绝、空模型名拒绝、CLI 摘要），并做两轮反向自查。
- [x] 追加本 ROADMAP 分节、README 验收索引、CHANGELOG 条目、用户指南字段表与示例，
      不改既有章节编号。

### 非目标

- 不做按档位的自动路由、成本排序或运行期热切换；档位只在启动时解析一次。
- 不引入模型目录、模型能力矩阵或外部情报（仍属 `F-INTEL-*`）。
- 不改变任务状态机、调度、HTTP 路由、录制格式、依赖或版本号；不创建 tag。

### 执行结果（2026-12-20）

- `tests/e2e/test_agent_tiers.py`：`8 passed`（含 4 条拒绝/兼容路径）。
- `tests/e2e` + `tests/cli` + `tests/unit` + `tests/platform` + `tests/tools` +
  `tests/contract`：`631 passed, 2 skipped`。
- 反向自查一：把 `resolve_model` 改成恒等映射后，档位相关 5 条用例立即失败，
  确认断言打在真实解析分支上。
- 反向自查二：删掉保留字 `scripted` 校验后，保留字用例立即失败，确认校验真的生效。
- `python tools/check_trace.py --all`：`F-AGENT-002` 从“尚无测试的功能点”列表消失。
- 验收记录：[`docs/acceptance/p102-model-tiers.md`](acceptance/p102-model-tiers.md)。

## P103-par · 第十四轮长稳回归、全量基线核对与资源峰值记录（`p100-par-soak`）

**主题**：在 `origin/main@d7152b5`（P101 合并后的 `854 passed, 6 skipped`）基线上核对
全量 pytest，复核长稳/回放与重派循环的轮次常量、耗时与内存峰值，保留全部既有验收断言与边界。

### 目标清单

- [x] 基于最新 `origin/main@d7152b5` rebase `p100-par-soak`，不修改或推送 `main`。
- [x] 核对全量基线（`860` 条收集，`854 passed, 6 skipped`），确认文档计数无漂移。
- [x] 核对长稳/回放闭环与重派/G-INT 长稳循环轮次常量（回放 `144` 轮、重派与 G-INT `128` 轮），
      确认被 revert 的轮次改动不再回到分支，避免 bench 阈值与基线漂移。
- [x] 复核基线最慢用例：最慢 3 条为真实安装/venv 复用且保留完整语义，I5 并行矩阵沿用
      P95 端口与启动加固及 P97 并发度调优。
- [x] 用 `/usr/bin/time -v` 记录长稳用例墙钟耗时与最大常驻内存峰值。
- [x] 新增验收记录并追加 README 验收索引与 ROADMAP 新分节，按 main 最大编号顺延为 P103。

### 非目标

- 不改变产品代码、任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号。
- 不改写既有测试的轮次常量与断言；不跳过真实安装旅程；不创建 tag。

### 执行结果（2026-12-20）

- 见 [`docs/acceptance/p103-par-soak.md`](acceptance/p103-par-soak.md)（真实 pytest 输出与资源峰值）。

## P104 · 任务优先级（`p103-next`）

**主题**：补齐 `FEATURES.md` 里语义已写清、但实现与测试仍缺失的 `F-BUDGET-003` 任务优先级。
此前同一 agent 同时收到多个任务只能按事件队列的默认顺序处理，无法用优先级或截止时间表达轻重缓急。
本轮把可选的 `priority` / `deadline` 贯穿 Python API、委派动作、HTTP、CLI 与录制回放，并让
调度器按优先级与真实截止时间排序，同时保持旧录制与默认提交的兼容。

### 目标清单

- [x] 基于最新 `origin/main@ad86cb5` rebase `p103-next`，不修改或推送 `main`。
- [x] 任务新增可选 `priority`（整数，默认 `0`，数值越大越先执行）与 `deadline`（ISO 8601 字符串或
      `null`，默认 `null`，快照保留原始文本）；任务快照始终暴露两字段及默认值。
- [x] 调度器 `post_event` 支持 `deadline`，事件排序键为优先级降序、有截止优先于无截止、同级更早
      截止优先（按 UTC 时间戳比较并正确处理时区偏移）、再按入队序号 FIFO；命令队列仍保持 FIFO。
- [x] `Org._notify` 从任务快照提取调度字段传递给调度器；同级不同时区截止时间按真实时间排序。
- [x] `Org.submit()`、`delegate` 回合、HTTP `/tasks` / `/webhook`、CLI `run --submit`（`--priority` /
      `--deadline`）与交互 shell `submit` 均支持并透传两个可选字段。
- [x] 校验：非整数或布尔 `priority`、非字符串或不可解析 `deadline` 统一按 `invalid_request` 拒绝；
      Python 提交不创建任务，非法委派返回 `action_result(ok=False, error="invalid_request")` 且不创建
      子任务、不中断后续回合；CLI 在启动组织前失败，HTTP 返回 `400 invalid_request`。
- [x] 录制与回放兼容：`human_actions` 的 submit payload 仅在非默认时写入 `priority` / `deadline`；
      回放注入新字段并保留顺序；旧录制缺少任务快照新字段时按默认值归一化比较，不因新增字段分叉；
      `load_recording` 校验新字段类型但兼容缺失。
- [x] 新增 15 条用例（调度器单测 2、端到端 8、CLI/HTTP 5），覆盖优先级、时区截止时间、无截止最后、
      同级 FIFO、默认值、非法输入无副作用、回放保留顺序与旧录制兼容，并做两轮反向自查。
- [x] 同步任务字段契约、HTTP schema 快照与测试夹具；追加本 ROADMAP 分节、README 验收索引、
      CHANGELOG 条目、FEATURES 说明、用户指南字段/入口文档与验收记录，不改既有章节编号。

### 非目标

- 不抢占正在执行中的任务；优先级与截止时间只影响同一 agent 排队等待接收的任务事件顺序。
- 不做跨 agent 全局调度、预算优先级配额或队列饥饿保护。
- `deadline` 只参与排序，不表示超时取消、过期告警或自动改派。
- 不改任务状态机、HTTP 路由集合、录制版本号、依赖或版本号；不创建 tag。

### 执行结果（2026-12-21）

- `tests/unit/test_scheduler_priority.py`：`2 passed`。
- `tests/e2e/test_task_priority.py`：`8 passed`。
- `tests/cli/test_task_priority.py`：`5 passed`。
- 全量测试（`PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q`）：
  `877 passed, 6 skipped in 105.84s (0:01:45)`。
- 反向自查一：把调度器排序键里的截止时间固定为 `0.0` 后，
  `tests/unit/test_scheduler_priority.py tests/e2e/test_task_priority.py` 立即 `2 failed, 8 passed`，
  确认截止时间断言打在真实排序分支上。
- 反向自查二：放宽 `normalize_priority` 对布尔值的拒绝后，非法输入 e2e 与 HTTP 类型拒绝用例
  立即 `2 failed`，确认校验真实生效。
- `python tools/check_trace.py --all`：`F-BUDGET-003` 从“尚无测试的功能点”列表消失。
- 验收记录：[`docs/acceptance/p104-task-priority.md`](acceptance/p104-task-priority.md)。

## P105 · 第十四轮长稳回归、全量基线核对与最慢用例优化（`p103-par-soak`）

**主题**：在 P104 任务优先级合入后的 `877 passed, 6 skipped` 基线上核对全量 pytest，把长稳/回放
与重派循环扩到第十四轮，针对基线最慢的真实安装用例优化重复 pip 升级与构建成本，并
记录单用例耗时与内存峰值，保留全部验收断言与边界。

### 目标清单

- [x] 基于最新 `origin/main@aa92aa6` rebase `p103-par-soak`（原基于 `acec520`），逐文件解决 README / ROADMAP / 验收记录编号冲突，不修改或推送 `main`。
- [x] 核对全量基线（883 条收集，`877 passed, 6 skipped`），确认文档计数无漂移。
- [x] 将长稳/回放闭环由 144 轮扩展到 152 轮（304 个任务），保留断线截断恢复回放。
- [x] 将 `POST /api/redispatch` 与 G-INT 排练链路长稳循环由 128 轮扩展到 136 轮。
- [x] 优化最慢的真实安装用例：pip 主版本 >= 24 时跳过冗余联网升级，项目安装有 `uv`
      时优先 `uv pip install` 并在不可用/失败时回退 pip，保留完整构建、安装与 smoke 语义。
- [x] 用 `/usr/bin/time -v` 记录第十四轮单用例墙钟耗时与最大常驻内存峰值。
- [x] 新增验收记录并追加 README 验收索引与 ROADMAP P105 分节，不改既有章节编号。

### 非目标

- 不改变任务状态机、调度、HTTP 路由语义、错误码、录制格式、依赖或版本号。
- 不跳过真实安装旅程的安装步骤；不弱化 trace 边界或并行断言；不创建 tag。

### 执行结果（2026-12-21）

- rebase 修复后全量测试 `877 passed, 6 skipped`（883 条收集，`102.12s`），文档当前计数与验收索引同步；优化当轮在 rebase 前 `862 passed, 6 skipped` 基线的采样保留为历史记录。
- 安装最慢用例优化：优化当轮聚焦运行完整旅程 `5.47s -> 1.68s`、venv 复用 `2.28s -> 1.33s`；
  优化后当轮全量最慢为 I5 八跳故障矩阵 `5.08s`，保留全部检查与 trace 契约断言。
- 长稳 152 轮单用例 0.32s / 52,616 KiB；重派 136 轮单用例 0.12s / 38,780 KiB；
  G-INT 136 轮 0.12s / 38,812 KiB；两 HTTP 用例同进程 0.46s / 38,840 KiB。
- 验收记录：[`docs/acceptance/p105-par-soak.md`](acceptance/p105-par-soak.md)。


## P106-par · CLI 参考与验收矩阵刷新（`p101-par-docs`）

**主题**：文档线累计到 P98 后，CLI 选项存在解析器、README、用户指南三份手写副本，
验收记录只增不减且 61 篇没有入口。本轮把这两类文档改成「从代码/记录生成 + CI 校验」，
不新增产品行为。

### 目标清单

- [x] 基于 `origin/main@b911059` 新建 `p101-par-docs`，不修改或推送 `main`。
- [x] 新增 `tools/cli_reference.py`：从 `_build_parser()` 与 `ERROR_CATALOG` 渲染
      `docs/CLI-REFERENCE.md`（17 个子命令、76 个选项、退出码分布），`--check` 报首个
      漂移行号，`--write` 重新生成。
- [x] 新增 `tools/acceptance_matrix.py`：从 `docs/acceptance/*.md` 头部元信息解析分支、
      基线、日期与类型，生成 `docs/acceptance/INDEX.md`（141 篇记录），`--check` 拦截
      漏登记与手改。
- [x] 新增 `tests/tools/test_cli_reference.py`（9 条）与
      `tests/tools/test_acceptance_matrix.py`（11 条），全部真实执行工具函数。
- [x] 把两个 `--check` 接入 `scripts/check.sh`、`scripts/check.ps1` 与 CI 主任务。
- [x] README 增加 CLI 参考与验收矩阵入口，并追加本轮验收记录，不改既有章节编号。

### 非目标

- 不改变任何 CLI 行为、参数名、默认值、错误码、退出码或 HTTP 语义。
- 不改写既有验收记录的编号与内容；不把历史记录缺失的日期/分支补写成推测值。
- 不新增依赖、不创建 tag、不改版本号。

### 执行结果（2026-12-20）

- `docs/CLI-REFERENCE.md` 与解析器逐行一致；`docs/acceptance/INDEX.md` 覆盖全部 141 篇
  记录（116 篇带日期字段），历史记录缺字段显示 `—` 而不判失败。
- 全量 `897 passed, 6 skipped`（903 条收集，142.49s，EXIT=0，rebase 到 `origin/main@df10d65`）；
  文档当前基线计数同步为 `897 passed, 6 skipped`，`tools/check_docs.py --verify-count` 通过。
- 此前高负载窗口曾 3 次触发既有 `recorder-export` 性能阈值用例（中位 119–907ms，
  阈值 25ms），负载回落后稳定通过；本轮不改阈值、不改基准代码，留证给性能线。
- 验收记录：[`docs/acceptance/p106-par-docs.md`](acceptance/p106-par-docs.md)。

## P106 · CLI / HTTP API / 协作请求与长稳外部验收（`p106-par-acceptance`）

**主题**：按产品使用者视角用真实 CLI 子进程与 `platoon serve` HTTP/原始 socket 走查
CLI、HTTP API 与协作请求路径（委派/返工/审批接管、成员邀请/权限/审计、频道/共享知识/预算、
webhook/redispatch、录制回放对比），记录并分级问题、修复可稳定复现项，并用真实长稳循环
记录耗时与内存峰值，最后同步验收记录、README / ROADMAP 与当前基线计数。

### 目标清单

- [x] 基于最新 `origin/main@ee30aa0` 新建独立 worktree 分支 `p106-par-acceptance`，不直接修改或推送 `main`。
- [x] 外部全链路走查：`walk.py` 通过真实子进程与 HTTP 完成 116 项检查，0 失败；另用原始
      socket 探针覆盖 chunked、负/超大 `Content-Length`、尾斜杠与方法分派边界。
- [x] 修复 P2：非 ASCII 令牌头触发 `hmac.compare_digest` `TypeError` 返回 500，改为按
      UTF-8 字节比较稳定返回 401；CLI `run --submit` 空白目标静默进入 shell、shell 空目标
      导出不可回放录制与选项缺值被当成目标文本，统一在启动前/解析时拒绝。
- [x] 新增 4 条回归测试（HTTP 非 ASCII 令牌头 1 条、CLI 空 `--submit` 1 条、shell 空目标与
      缺值 1 条、e2e `Org.submit` 空白目标 1 条）；定向回归 `74 passed in 6.34s`。
- [x] 长稳实测：`serve` 40 轮任务 + 10 轮 redispatch（50 任务全部 `succeeded`，HTTP p95
      `0.518ms`，RSS `27864 -> 28236 KiB`）；`serve` + 远程 CLI 审批 8 轮（全部父子任务
      `succeeded`，整轮 p95 `100.49ms`，RSS `28196 -> 28496 KiB`）；CLI `run/replay/compare`
      12 轮（全部通过，总墙钟 `2.61s`）。
- [x] 编写 `docs/acceptance/p106-par-acceptance.md`，重新生成验收矩阵 `docs/acceptance/INDEX.md`，
      追加 README 验收索引与分节、ROADMAP 分节，并把当前基线计数同步为 `901 passed, 6 skipped`。

### 非目标

- 不改变任务状态机、调度、HTTP 路由集合、录制格式、依赖或版本号；不创建 tag。
- 不验证真实 LLM 云调用、外部网络、Windows/macOS 实机；`FEATURES.md` 中标为 `[V2]` 的
  `F-COLLAB-001` 平级协作请求等未实现能力不记作本轮回归。
- P3 协议/参数文案边界（chunked 请求体未解码、负 `Content-Length` 文案、无 `--submit`
  时忽略 `--to`、无 CORS/HEAD 探活契约）只记录证据与后续建议，不扩大本轮修改面。

### 执行结果（2026-12-21）

- 外部走查：`walk.py` 116 项检查 0 失败；`verify_fix.py` 复验空白 `--submit` 退出 2 且不建
  录制目录、shell 空目标/缺值只输出 `cli_error` 且 `tasks={}`、非 ASCII 令牌头返回 401 且
  serve 无 Traceback。
- 修复提交：`b35bdad`（F-COMM-004 非 ASCII 令牌头按字节比较并返回 401）、`803c651`
  （F-CLI-005 拒绝空目标并完善 shell submit 参数校验）；改动 `httpapi.py`、`cli.py`、
  `cli_common.py`、`org.py` 与对应回归测试。
- 全量测试（独占执行）：`901 passed, 6 skipped in 101.41s (0:01:41)`，EXIT=0，907 条收集
  （main 基线 903 + 本轮 4 条回归）；文档计数与验收矩阵/CLI 参考/健康度/可追溯性检查同步通过。
- 验收记录：[`docs/acceptance/p106-par-acceptance.md`](acceptance/p106-par-acceptance.md)。

## P107 · 从模板生成组织声明（`p106-next`）

**主题**：补齐 `FEATURES.md` 中尚未实现的 `F-ORG-005`“从模板生成组织声明”。此前用户只能从
文档示例手工复制组织声明；本轮新增 `platoon template` 子命令，用一条命令列出内置模板或从
“软件小队”模板生成可直接校验、可直接启动的 YAML 声明，修改后再运行，并把模板元数据、
输出路径保护、JSON 摘要与参数/IO 错误纳入稳定 CLI 契约。

### 目标清单

- [x] 基于最新 `origin/main@df10d65` 创建独立 worktree 分支 `p106-next`，不修改或推送 `main`。
- [x] 内置“软件小队” `software-team` 模板：`pm`（无上级）/ `dev`（上级 `pm`，工具
      `read_file` / `write_file` / `run_tests`）/ `qa`（上级 `pm`，工具 `read_file` /
      `run_tests`），均为 `scripted` 模型与正整数预算。
- [x] `platoon template --list [--json]` 列出内置模板，JSON 为 `{"templates": [...]}` 且按模板名
      排序；人类可读输出显示模板名、“软件小队”、角色与用法。
- [x] `platoon template <模板名>` 输出逐字节确定性的 YAML 声明，可被 `platoon validate` 接受并
      配合 scripted 脚本直接 `platoon run --submit ... --wait ... --export ...` 运行与回放。
- [x] `--output <路径>` 写入文件（不自动创建父目录），已有文件默认以退出码 `1` 的 `cli_error`
      + `提示：` 拒绝并提示 `--force`，加 `--force` 才覆盖；目录目标与缺失父目录同样以可操作的
      本地错误报告且无副作用。
- [x] `--json` 输出稳定摘要：生成为 `template` / `org` / `roles` / `output` / `content`，其中
      stdout 时 `output` 为 `null`；`--list` 为 `templates`。
- [x] 参数错误（缺模板名、未知模板名、`--list` 与模板名 / `--output` / `--force` 混用、无
      `--output` 时的 `--force`）以退出码 `2` 拒绝并指向 `platoon template --help`，不生成文件、
      不打印 traceback。
- [x] 更新顶层帮助命令分组与示例、README CLI 速查表与验收索引、用户指南 CLI/能力边界、
      CHANGELOG、FEATURES 行为契约与场景文档；新增 10 条真实子进程 CLI 用例并做反向自查。
- [x] 新增本 ROADMAP 分节与验收记录 [`docs/acceptance/p107-org-template.md`](acceptance/p107-org-template.md)。

### 非目标

- 不做对话式生成组织声明（F-ORG-006）、运行中增删角色（F-ORG-004）或在线拉取/用户自定义模板。
- 生成模板不自动启动组织、不调用模型、不创建录制目录；`--output` 不自动创建父目录。
- 不改既有 CLI 子命令语义、任务状态机、HTTP 路由、错误码目录、录制格式、依赖或版本号；不创建 tag。

### 执行结果（2026-12-21）

- `tests/cli/test_org_template.py`：`10 passed`（`F-ORG-005-a` ～ `g`）。
- 全量测试（`PYTHONPATH=src uv run --no-sync -p 3.12 python -m pytest tests/ -q`）：
  `911 passed, 6 skipped in 117.48s (0:01:57)`。
- 反向自查一：移除 `template` 子命令注册后新增用例立即全部失败（未知命令参数错误），确认断言
  打在真实命令路径上；实现后 10 条全绿。
- 反向自查二：把已有文件保护分支改为直接覆盖后，`test_F_ORG_005_c` 立即在“原文件保持不变”断言
  失败，确认 `--force` 保护真实生效（恢复后全绿）。
- 文档检查：`tools/check_docs.py` 覆盖 18 个子命令；`tools/check_cli_examples.py` 通过
  （18 个子命令、34 条子命令示例、9 条顶层示例）；README / USER-GUIDE / ROADMAP / CHANGELOG
  当前基线计数统一为 `911 passed, 6 skipped`。

## P108 · 按需激活与休眠（`p108-next`）

**主题**：补齐 `FEATURES.md` 中 `[后续]` 的 `F-LIFE-002`“按需激活与休眠”。此前 agent 只有
`active` / `standby` 二态且任务一结束立即回待命；本轮新增可选空闲休眠配置，让刚完成任务的
agent 可按声明保持一段激活窗口，到期自动休眠并留下监督事件，同时保证待命期间不触发模型调用
或预算消耗、新任务可自动唤醒、暂停/退出状态不被改写，并保持既有录制与回放兼容。

### 目标清单

- [x] 基于最新 `origin/main@ca1eb95` 在独立 worktree 分支 `p108-next` 实现，不修改或推送 `main`。
- [x] `OrgSpec` 新增可选 `LifecycleSpec.idle_timeout_s` 与角色级 `RoleSpec.idle_timeout_s`
      覆盖；默认 `0` 保持旧“任务结束立即待命”行为，角色覆盖优先于全局值。
- [x] 校验：`lifecycle` 必须为映射，`idle_timeout_s` 必须为非负有限数；负数、布尔、字符串、
      `nan` / `inf` 以 `invalid_org_spec` 拒绝并给出 `location`（`lifecycle.idle_timeout_s` /
      `roles.<name>.idle_timeout_s`）。
- [x] 运行时：完成任务且无接受中/执行中任务后按阈值保持 `active`，到期转 `standby` 并在监督
      事件追加一次 `agent_slept`（`agent` 为角色、`task` 为 `null`）；同一空闲段不重复记录；
      待命期间不产生回合、模型调用与预算消耗；新任务自动激活；`suspended` / `exited` 不被改写。
- [x] `platoon validate --json` 增加 `lifecycle.idle_timeout_s` 与
      `lifecycle.effective_idle_timeout_s` 报告全局及各角色生效值。
- [x] 录制 `org` 保留已配置的 `lifecycle` 与角色覆盖；缺省旧录制按 `0` 兼容回放与对比；回放
      使用逻辑时钟，不凭空触发休眠事件。
- [x] 新增 `tests/e2e/test_life_idle.py` 18 条真实 e2e 用例并完成两轮反向自查。
- [x] 更新 `FEATURES.md`、`docs/specs/life-scenarios.md`、README、USER-GUIDE、CHANGELOG、
      验收矩阵与当前基线计数（`929 passed, 6 skipped`），新增验收记录
      [`docs/acceptance/p108-agent-idle-sleep.md`](acceptance/p108-agent-idle-sleep.md)。

### 非目标

- 不实现部门广播/摘要、平级协作、组织进化、对话式生成声明等其它 `[后续]` / `[V2]` 功能点。
- 不改变任务状态机、调度优先级、HTTP 路由、错误码目录、录制版本、依赖或版本号；不创建 tag。
- 不引入真实墙钟等待到回放/对比；回放保持确定性逻辑时钟语义，不生成 `agent_slept` 事件。

### 执行结果（2026-12-21）

- `tests/e2e/test_life_idle.py`：`18 passed`（F-LIFE-002-a ～ g，覆盖默认 0、正阈值休眠、
  休眠期间零调用/零预算、角色级覆盖、暂停/退出保护、非法配置拒绝与旧录制兼容）。
- 定向回归：`tests/e2e/test_life_idle.py tests/e2e/test_life.py tests/e2e/test_contract.py
  tests/e2e/test_sup.py tests/cli/test_cli_features.py tests/cli/test_cli_exit_contract.py
  tests/cli/test_org_template.py tests/tools/test_check_docs.py tests/acceptance/test_e2e_release.py`：
  `133 passed in 10.27s`。
- 反向自查一：禁用 `check_idle` 的到期转待命分支后，`test_F_LIFE_002_b/c/d` 3 条失败
  （`3 failed, 15 passed in 30.80s`），确认时序与事件断言打在真实状态转换上；恢复后全绿。
- 反向自查二：跳过 `_validate_idle_timeout` 校验后，非法配置相关 11 条失败（1 条非映射
  `lifecycle` 仍被映射校验拦住），确认配置校验真实生效；恢复后全绿。
- 全量测试（独占执行）：`929 passed, 6 skipped`（935 条收集）；文档计数与验收矩阵/CLI 参考/
  健康度/可追溯性检查同步通过。
- 验收记录：[`docs/acceptance/p108-agent-idle-sleep.md`](acceptance/p108-agent-idle-sleep.md)。

## P109 · 平级协作请求（`p107-next`）

**主题**：补齐 `FEATURES.md` 第 9 节 `F-COLLAB-001` 平级协作请求 [V2]。此前该功能点只有一句
行为描述，没有动作、观察、超时、任务追溯或测试；本轮先写清外部契约并以失败 e2e 驱动实现，
让 agent 可以向组织内任一其他 agent 请求协助，同时保持任务责任与状态机不变，并保证录制回放
与旧录制兼容。

### 目标清单

- [x] 基于 `origin/main@786310e` 新建独立 worktree 分支 `p107-next`，rebase 到最新
      `origin/main@92eb658` 后按 main 最大编号顺延文档编号为 P109，不修改或推送 `main`。
- [x] 先补 `FEATURES.md` `F-COLLAB-001` 外部契约与 `docs/specs/collab-scenarios.md` 场景，
      再扩展 `ScriptedModel` 动作词表/观察协议与 `OrgHarness` 任务快照契约并写失败 e2e（先红）。
- [x] 新增 `collab_request {to, ask}` 与 `collab_respond {decision, response?}` 动作：
      可跨部门向任一其他 agent 请求；不创建子任务、不转移任务责任与执行方；被请求方当前轮次
      只可答复触发该轮次的请求；非法目标/参数/状态按 `unknown_agent` / `invalid_request` /
      `invalid_state` 返回无副作用错误结果。
- [x] 请求快照与发起任务快照 `collaborations` 追溯列表：按创建顺序 `c1`、`c2`… 记录最新
      接受/拒绝/超时结果；关闭任务/HTTP 契约快照并与 `TASK_FIELDS` 夹具同步。
- [x] 超时拒绝：组织声明新增正数 `supervision.collab_timeout_s`（默认 `30.0`），真实运行按
      调度 tick 检查截止时间，超时自动 `rejected` / `reason="timeout"` / `response=null` 并通知
      发起方；回放按录制中的超时请求顺序与逻辑时钟确定性触发，录制终点仍 `pending` 的请求
      不会被凭空判超时。
- [x] 录制与回放兼容：`collab_requested` / `collab_answered` 进入 `messages`；旧录制缺少任务
      `collaborations` 字段时按空列表归一化比较，`compare` 不因新增字段分叉；畸形
      `collaborations` 按 `invalid_recording` 拒绝并指出位置。
- [x] 新增 13 条真实 e2e 用例并做两轮反向自查（绕过请求自身校验、停用回放超时分支），确认断言
      打在真实分支上。
- [x] 同步 ROADMAP、README 验收索引与分节、CHANGELOG、用户指南（配置字段/动作/观察/错误码/
      能力边界）、验收矩阵与当前基线计数。

### 非目标

- 不做按能力找人、临时小组、开放任务认领或协作权限模型（F-COLLAB-002..005 仍待后续）。
- 不转移任务责任、不改变任务状态机、不改变 HTTP 路由集合、依赖或版本号；不创建 tag。
- 不定义协作请求/答复本身的模型预算归属，不授予任何一方额外工具。

### 执行结果（2026-12-21）

- `tests/e2e/test_collab.py`：`13 passed in 0.95s`；相关契约/录制/任务回归：
  `156 passed in 23.96s`。
- 反向自查：绕过“请求自己”校验后 `test_F_COLLAB_001_f...` 立即 `1 failed`；停用回放超时分支后
  `test_F_COLLAB_001_h...` 立即 `1 failed`（`replay_diverged`），恢复源码后全部转绿。
- 全量测试（串行独占）：`942 passed, 6 skipped`（948 条收集，main 基线 929 + 本轮 13 条）。
- `python tools/check_trace.py --all`：`F-COLLAB-001` 不再是尚无测试的功能点；验收记录：
  [`docs/acceptance/p109-collab-request.md`](acceptance/p109-collab-request.md)。

## P110 · 经验沉淀（`p109-next`）

**主题**：补齐 `FEATURES.md` 中 `[V2]` 的 `F-EVO-001`“经验沉淀”。此前 agent 执行任务结束后
不留下任何可复用经验，人类也无法查看历史成败原因；本轮让任务状态机确定性地把成功、打回与
失败沉淀到执行方 agent 自己的经验库，并让非脚本模型在同类任务决策时参考最近经验，同时保证
不新增模型调用、不改录制格式并支持回放/对比重建。

### 目标清单

- [x] 基于最新 `origin/main@92eb658` 在独立 worktree 分支 `p109-next` 实现并 rebase 到
      `origin/main@3370c8d`，顺延文档编号为 P110，不修改或推送 `main`。
- [x] 新增 `src/platoon/experience.py` 的 `ExperienceBook`：按全局沉淀顺序生成 `e1`、`e2`…
      条目，字段固定为 `id` / `agent` / `task` / `kind` / `goal` / `acceptance` / `reason` /
      `summary`（确定性中文摘要）；经验写入任务执行方（`assignee`）。
- [x] 在 `TaskTable` 状态转换集中挂钩：`transition(..., "succeeded")` 记 `success`（`reason=null`）、
      `reject` 记 `rejection`（带打回原因）、`fail` 记 `failure`（带 `failure_reason`）；取消（含
      组织停止时的被动取消）不沉淀；覆盖交付失败、预算耗尽、失联、违规暂停、崩溃、模型不可用等
      所有失败路径；不新增模型调用、不消耗预算。
- [x] `org.experiences(agent=None)` 返回按沉淀顺序排列的深拷贝列表；不传 agent 返回全部，未知角色
      抛 `unknown_agent`；经验库随 `_publish_snapshot` 发布，保证查询线程安全；不新增 HTTP 路由。
- [x] 非脚本模型每次决策由 `AgentRunner._llm_turn` 取该 agent 与当前任务目标关键词相交的最近最多
      3 条经验，经 `DecisionLoop.build_messages(experiences=...)` 以“历史经验：”段落注入（含
      种类、摘要与来源任务 ID）；无匹配经验时不添加段落；关键词为小写 ASCII 字母数字词（长度至少
      2）与汉字二元组（单字取本身）；脚本模型不读取上下文但同样沉淀经验。
- [x] 交互式 shell 新增 `experiences <agent>` 查询（`--json` 输出机器可读 JSON，缺参输出
      `cli_error` 用法提示且不退出），同步 `_HELP`。
- [x] 新增 `tests/e2e/test_evo_experience.py`（8 条 e2e）、`tests/e2e/test_contract.py` 经验条目
      形状契约与 `tests/cli/test_cli_features.py` shell 查询用例，共 10 条新用例并完成三轮反向
      自查（禁用沉淀 / 禁用注入 / 禁用匹配）。
- [x] 更新 `FEATURES.md`、`docs/specs/evo-scenarios.md`、`docs/specs/cli-scenarios.md`、README、
      USER-GUIDE、CHANGELOG、验收矩阵与当前基线计数（`984 passed, 6 skipped`），新增验收记录
      [`docs/acceptance/p110-experience-deposition.md`](acceptance/p110-experience-deposition.md)。

### 非目标

- 不实现 `F-EVO-002` ～ `F-EVO-006` 的进化提案、回归门禁、边界、版本回滚与冻结进化。
- 不新增模型调用、不改变录制格式/版本（保持 `version=1` 且无新字段）、不新增 HTTP 路由或错误码，
  不改任务状态机既有语义、依赖或版本号；不创建 tag。
- 不引入真实墙钟时间戳或随机内容到经验条目，确保回放与对比确定性重建同一份经验库。

### 执行结果（2026-12-21）

- 新增用例：`tests/e2e/test_evo_experience.py` 8 条（`F-EVO-001-a` ～ `h`）、
  `tests/e2e/test_contract.py::test_contract_org_experiences_have_the_documented_shape`、
  `tests/cli/test_cli_features.py::test_shell_experiences_query_delegates_to_the_api`（`i`）。
- 定向回归：`tests/e2e/test_agent.py tests/e2e/test_rec.py tests/e2e/test_rec_stability.py
  tests/e2e/test_life_idle.py tests/e2e/test_comm_state_budget.py tests/cli`：
  `386 passed, 1 skipped in 26.78s`。
- 反向自查一：将 `TaskTable` 的经验钩子临时置空后，经验相关 e2e 8 条与契约形状用例全部失败
  （`9 failed in 0.09s`）；恢复后全绿。
- 反向自查二：将 `AgentRunner._llm_turn` 的经验注入临时置空后，`test_F_EVO_001_f/g` 2 条失败
  （`2 failed, 6 passed in 0.12s`），确认决策上下文引用断言打在真实注入路径；恢复后全绿。
- 反向自查三：让 `ExperienceBook.matching` 直接返回空列表后，`test_F_EVO_001_f/g` 同样 2 条失败
  （`2 failed, 6 passed in 0.11s`），确认关键词匹配真实生效；恢复后全绿。
- 全量测试（独占执行）：`952 passed, 6 skipped in 105.18s (0:01:45)`（958 条收集）；文档计数、
  CLI 示例/参考、验收矩阵与健康度检查同步通过；`check_trace.py --all` 显示 `F-EVO-001` 已从
  “尚无测试的功能点”列表消失（MVP `51/51`，其余 25 个 `[V2]` / `[后续]` 功能点按既有基线未覆盖）。
- 验收记录：[`docs/acceptance/p110-experience-deposition.md`](acceptance/p110-experience-deposition.md)。

## P110 · 按能力找人（`p110-next`）

**主题**：补齐 `FEATURES.md` 第 9 节 `F-COLLAB-002` 按能力找人 [V2]。此前 `collab_request`
只能显式指定 `to`；本轮新增角色可选 `capabilities` 声明与按能力发起协作，由系统按确定顺序
选出可用候选并把候选列表交给发起方，同时保持任务责任、状态机与录制回放确定性不变。

### 目标清单

- [x] 基于最新 `origin/main@3370c8d` 在独立 worktree 分支 `p110-next` 实现，不修改或推送 `main`。
- [x] 先补 `FEATURES.md` `F-COLLAB-002` 外部契约与 `docs/specs/collab-scenarios.md` 场景。
- [x] `RoleSpec` 新增可选 `capabilities` 元组；校验为非空字符串列表且不重复，非法值按
      `invalid_org_spec` 拒绝并指出 `roles.<name>.capabilities`；`OrgSpec.to_dict()` 仅在非空时
      写出该字段，旧录制缺少时按空能力兼容。
- [x] `collab_request` 支持 `{capability, ask}` 与 `{to, ask}` 二选一：同时给出、都未给出、
      `capability` 为空/非字符串或非法 `ask` 返回 `invalid_request`，没有未结束当前任务返回
      `invalid_state`，无候选返回新稳定错误码 `no_capable_agent`；被拒绝动作无副作用。
- [x] 候选排序：排除自己、`suspended` / `exited` 与失联/挂起 agent；按当前
      `accepted` / `running` 任务数升序、待命优先于激活、成功任务数降序、累计打回次数升序、
      失败任务数升序、角色名升序；成功返回 `{"request", "capability", "candidates"}` 且只通知
      第一候选，请求快照字段与 F-COLLAB-001 相同。
- [x] 新增错误码 `no_capable_agent` 同步 `errors.py` 目录、`error_hints.py` 提示、用户指南 6.6
      与两份 HTTP/CLI 契约快照；`llm.py` 动作协议与必填字段同步支持 `capability`。
- [x] 录制、回放与对比：录制保留已声明 `capabilities`，回放确定性重放同一候选选择，`compare`
      无差异；缺少 `capabilities` 的旧录制兼容；畸形 `capabilities` 录制按 `invalid_recording` 拒绝。
- [x] 新增 `tests/e2e/test_collab_capability.py` 22 条真实 e2e 用例并完成两轮反向自查。
- [x] 同步 ROADMAP、README 验收索引与分节、CHANGELOG、用户指南、验收矩阵与当前基线计数
      （`984 passed, 6 skipped`），新增验收记录
      [`docs/acceptance/p110-capability-discovery.md`](acceptance/p110-capability-discovery.md)。

### 非目标

- 不做临时小组、开放任务认领、协作不越权或协作预算归属（F-COLLAB-003..005 仍待后续）。
- 不改任务状态机、`agents()` 快照字段、HTTP 路由、录制版本号、依赖或版本号；不创建 tag。
- 不引入按能力自动重试/改派；无候选项直接返回 `no_capable_agent`。

### 执行结果（2026-12-21）

- `tests/e2e/test_collab_capability.py`：`22 passed`（F-COLLAB-002-a ～ f 及参数化非法能力声明）。
- 反向自查一：把历史排序分量置零后，`test_F_COLLAB_002_c_more_successful_tasks_rank_higher`、
  `..._c_fewer_rejections_rank_higher`、`..._c_fewer_failed_tasks_rank_higher` 3 条失败；恢复后全绿。
- 反向自查二：绕过 `suspended` / 失联候选排除后，`..._d_suspended_candidate_is_excluded` 与
  `..._d_lost_candidate_is_excluded` 2 条失败；恢复后全绿。
- 全量测试（串行独占）：`984 passed, 6 skipped`（970 条收集；main 基线 942 + 本轮 22）。
- `python tools/check_trace.py --all`：`F-COLLAB-002` 不再是尚无测试的功能点；验收记录：
  [`docs/acceptance/p110-capability-discovery.md`](acceptance/p110-capability-discovery.md)。

## P110 · 全链路外部验收（`p110-par-acceptance`）

**主题**：在最新 `origin/main@3370c8d` 上以产品使用者视角做 CLI / HTTP / 生命周期 /
协作请求全链路外部走查，不 import 内部模块、不伪造结果，并为新增能力补齐验收证据。

### 目标清单

- [x] 基于 `origin/main@3370c8d` 新建独立 worktree 分支 `p110-par-acceptance`，不修改或推送 `main`。
- [x] 真实子进程走查 CLI：校验/模板、协作接受/拒绝/超时、录制回放/对比与旧录制兼容、
  空闲休眠 `agent_slept`、教程重做、shell 取消、错误路径与成员邀请/角色/审计/移除。
- [x] 真实 HTTP 走查：公网健康/版本、鉴权 401/405、`/tasks` 协作、`/webhook`、
  `/api/redispatch`、错误边界、用量/预算/成员/审批、Prometheus 指标、看板与 trace tail、
  空闲休眠状态与零预算消耗、SIGTERM 优雅退出及录制导出回放。
- [x] 真实审批闭环与远程 CLI：`approvals`、`takeover continue`、重复接管拒绝、
  `takeover cancel` 解锁父任务失败、录制人工操作顺序与回放/对比一致。
- [x] 新增验收记录 `docs/acceptance/p110-par-acceptance.md`（110 项检查 0 失败）；走查发现的
  1 项 P3 配置边界（`supervision.collab_timeout_s: .nan` 通过声明校验）已在 `fa580f2` 修复并补
  1 条 e2e 回归，全量基线同步为 `984 passed, 6 skipped`。
- [x] 重新生成验收矩阵 `docs/acceptance/INDEX.md`，追加 README / ROADMAP / CHANGELOG 入口，
  保持全量基线 `984 passed, 6 skipped`。

### 非目标

- 不修改其它产品源码、CLI/HTTP 契约或版本号；不创建 tag。
- 除 P3 非有限数值校验边界修复与回归外，不扩大改动范围。

### 执行结果（2026-12-21）

- 外部走查：`/tmp/opencode/p110-walk-w02/`，`results.json` 记录 110 项检查全部通过
  （CLI 42、HTTP 38、审批 24、serve 生命周期 6）。
- 全量测试（串行独占）：`984 passed, 6 skipped`，`EXIT=0`（959 条收集，163.61s）。
- 文档一致性：验收矩阵/文档计数/CLI 示例/可追溯性/健康度检查通过。
- 验收记录：[`docs/acceptance/p110-par-acceptance.md`](acceptance/p110-par-acceptance.md)。

## P111 · 自我改进提案（`p111-next`）

**主题**：补齐 `FEATURES.md` 中 `[V2]` 的 `F-EVO-002`“自我改进提案”。此前 `F-EVO-001` 已让
任务结果沉淀为 agent 自己的经验，但 agent 还不能据此提出对自身工作方式的修改；本轮新增由
agent 在未结束的当前任务中发起、引用自己经验的带版本号提案，提案只记录不生效，不改变权限、
预算、汇报关系或工具授权，也不新增模型调用或录制字段，并支持回放/对比确定性重建。

### 目标清单

- [x] 基于最新 `origin/main@428f0e0` 在独立 worktree 分支 `p111-next` 实现，不修改或推送 `main`。
- [x] 先补 `FEATURES.md` `F-EVO-002` 外部契约、`docs/specs/evo-scenarios.md` 的 `F-EVO-002-a` ～ `h`
      场景与 `docs/specs/cli-scenarios.md` 查询命令清单，再把 `OrgHandle.evolutions()`、脚本模型
      `propose_evolution` 动作契约写入 harness 并补失败用例（先红：9 failed）。
- [x] 新增 `src/platoon/evolution.py` 的 `EvolutionBook`：按全组织创建顺序生成 `p1`、`p2`…，
      按 agent 独立递增 `version`；提案快照字段固定为 `id` / `agent` / `version` / `field` /
      `content` / `rationale` / `evidence` / `status`。`field` 限 `duty` / `habit`，`content`
      与可选 `rationale` 必须是非空字符串，`evidence` 必须是非空、无重复且全部属于发起方自己的
      经验 ID；非法参数抛 `invalid_request` 且不消耗 ID 或版本号。
- [x] 新增 agent 动作 `propose_evolution {field, content, evidence, rationale?}`：没有未结束的
      当前任务返回 `invalid_state`（协作请求触发的无当前任务回合也不能提案），成功返回
      `action_result(result={"proposal": ...})`；提案只记录，不改变当前 `duty` / `tools`、汇报树
      或预算，不调用模型、不消耗预算或违规次数；被拒绝的动作不生成提案，也不影响同回合后续动作。
- [x] `org.evolutions(agent=None)` 返回按创建顺序排列的深拷贝列表，不传 agent 返回全部、未知角色
      抛 `unknown_agent`；数据随 `_publish_snapshot` 发布；交互式 shell 新增 `evolutions <agent>`
      查询（`--json` 输出机器可读 JSON，缺参输出 `cli_error` 用法提示且不退出），同步 `_HELP`。
- [x] 非脚本模型上下文：`DecisionLoop.build_messages` 在“历史经验：”每条中同时标出经验 ID，
      动作协议加入 `propose_evolution`，模型可引用上下文中的经验 ID 提案；缺失参数由动作执行
      返回稳定 `invalid_request`。
- [x] 录制与回放兼容：`ACTION_NAMES` 与录制校验接受 `propose_evolution`，提案不写入录制新字段，
      录制保持 `version=1`；回放与对比由动作确定性重建同一份提案库，旧录制无需迁移。
- [x] 新增 `tests/e2e/test_evo_proposal.py`（7 条 e2e）、`tests/e2e/test_contract.py` 提案形状契约
      与 `tests/cli/test_cli_features.py` shell 查询用例，共 9 条新用例；完成两轮反向自查（禁用
      经验归属校验、去掉上下文经验 ID）确认断言打在真实分支；为满足单模块 1000 行健康上限把
      `org.py` 的事件与命名小工具拆到 `org_support.py`（`org.py` 979 行）。
- [x] 更新 `FEATURES.md`、`docs/specs/evo-scenarios.md`、`docs/specs/cli-scenarios.md`、README、
      USER-GUIDE、CHANGELOG、验收矩阵与当前基线计数（`984 passed, 6 skipped`），新增验收记录
      [`docs/acceptance/p111-evolution-proposals.md`](acceptance/p111-evolution-proposals.md)。

### 非目标

- 不实现 `F-EVO-003` ～ `F-EVO-006` 的回归门禁、进化边界、版本历史与回滚、冻结进化；提案不会
  自动应用或改变角色当前职责、工具授权、权限、预算或汇报关系。
- 不新增模型调用或预算消耗，不改变录制格式/版本（保持 `version=1` 且无新字段）、HTTP 路由、
  错误码目录、依赖或版本号；不创建 tag；不修改任务状态机既有语义。
- 不实现提案审批流、提案冲突检测、跨 agent 引用经验或自动执行工具习惯；查询只读且返回副本。

### 执行结果（2026-12-21）

- 新增用例：`tests/e2e/test_evo_proposal.py` 7 条（`F-EVO-002-a` ～ `g`）、
  `tests/e2e/test_contract.py::test_contract_org_evolutions_have_the_documented_shape`、
  `tests/cli/test_cli_features.py::test_F_EVO_002_h_shell_evolutions_query_delegates_to_the_api`。
- 定向回归：`tests/e2e/test_evo_proposal.py tests/e2e/test_evo_experience.py
  tests/e2e/test_contract.py tests/cli/test_cli_features.py tests/harness_selftest/test_harness.py
  tests/tools/test_check_health.py`：`78 passed, 1 skipped in 1.51s`。
- 反向自查一：临时绕过“经验必须属于发起方”校验后，`test_F_EVO_002_d` 立即失败
  （`1 failed, 6 passed in 0.43s`），确认跨 agent 经验引用拦截真实生效；恢复后全绿。
- 反向自查二：临时从“历史经验：”段落去掉经验 ID 后，`test_F_EVO_002_f` 立即失败
  （`1 failed, 6 passed in 0.21s`），确认 LLM 上下文引用经验 ID 真实生效；恢复后全绿。
- 全量测试（独占执行）：`984 passed, 6 skipped in 117.14s (0:01:57)`（967 条收集）；文档计数、
  CLI 示例/参考、验收矩阵与健康度检查同步通过；`check_trace.py --all` 显示 `F-EVO-002` 已从
  “尚无测试的功能点”列表消失（MVP `51/51`，其余 23 个 `[V2]` / `[后续]` 功能点按既有基线未覆盖）。
- 验收记录：[`docs/acceptance/p111-evolution-proposals.md`](acceptance/p111-evolution-proposals.md)。
