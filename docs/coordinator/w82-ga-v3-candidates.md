# W-82 GA v3 候选清单（任务口径 0.9.0）

- 工作项：W-82（分支 `w82-ga-v3`，基线 `origin/main@a9b544e`）
- 盘点日期：2026-12-13
- 盘点范围：`origin/main` 全部 open issues、仓库内验收/审计报告里记录的已知欠账
- 目标：给协调者一份可签核的 GA v3 候选清单，区分“发布前必须完成”“可带条件发布”
  与“明确不在本版本范围”

> **版本口径提醒**：派工单写的是 `0.9.0 GA`，但仓库当前 `pyproject.toml` /
> `src/platoon/__init__.py` 已经是 `1.0.0`，且已有指向旧提交的 `v1.0.0` tag。
> 继续使用 `0.9.0` 会与既有 tag 和语义化版本倒序冲突。本清单按“GA v3”组织内容，
> 发布号建议由负责人在 `1.1.0`（包含当前 `Unreleased`）和重新定义 `0.9.0` 之间拍板；
> 在拍板前不修改版本元数据。

## 1. 结论

当前 `main` 已经满足“可安装、可运行、可回放、可发布演练”的工程门槛，**可以作为 GA v3 候选**，
但还不是“零欠账 GA”：

- 发布工程：`scripts/rehearse_release.py --profile full` 在基线与 W-82 分支上均为 11/11 通过。
- 功能范围：MVP 49/49 已实现，组织成员/角色/审计（W-81）、用户旅程硬化（P28）、
  基准与文档刷新（P29）、发布演练加固（W-80 续作）都已合入。
- 阻塞项：没有“跑不起来/装不上/回放不确定”级别的已知缺陷。
- 条件项：审计持久化的 O(N²) 性能退化、`compare()` 的偶发竞态、版本号/tag 口径、
  对外发布动作仍需要负责人或协调者决策。

## 2. Open issues 盘点

盘点时 `medivhc/platoon` 共有 30 个 open issue。按当前代码与文档证据分为四类。

### 2.1 已完成、建议关闭（20 个）

这些 issue 的目标已经进入 `main`，并且有验收记录或测试证据；建议协调者逐条确认后关闭，
避免 GA 候选清单被历史 issue 噪声淹没。

| Issue | 标题 | 证据 |
| ---: | --- | --- |
| #48 | W-81 组织成员、角色权限、邀请与审计 | `docs/acceptance/w81-org-roles.md`、`F-MEMBER-001` ～ `005` |
| #47 | W-80 阶段二续作：一键发布演练脚本 | `docs/acceptance/w80-release-rehearsal.md`、`scripts/rehearse_release.py` |
| #34 | W-72 Zenoh 技术验证 | `docs/research/zenoh-spike.md` |
| #32 | W-70 竞品调研 | `docs/research/competitors.md` |
| #24 | W-54 文档收尾 | README / DESIGN / VISION 已与实现同步 |
| #23 | W-53 CLI 功能点与实现 | `FEATURES.md` F-CLI-001 ～ 009、`docs/acceptance/w53-cli.md` |
| #19 | W-42 工作区与工具 | `tests/e2e/test_agent.py`、`tests/harness_selftest/test_workspace.py` |
| #18 | W-41 LLM 循环 | `tests/e2e/test_agent.py`、`src/platoon/llm.py` |
| #17 | W-40 模型接入 | `tests/e2e/test_agent.py`、`docs/acceptance/w40-platforms.md` |
| #16 | W-31 确定性回放 | `tests/e2e/test_rec.py`、`src/platoon/replay.py` |
| #15 | W-30 录制与 load_recording | `tests/e2e/test_rec.py`、`src/platoon/recorder.py` |
| #14 | W-25 违规与暂停 | `tests/e2e/test_sup.py` |
| #13 | W-24 降级与接管 | `tests/e2e/test_sup.py` |
| #12 | W-23 心跳与失联 | `tests/e2e/test_sup.py` |
| #11 | W-22 预算 | `tests/e2e/test_usage.py`、`tests/e2e/test_budget` 相关用例 |
| #10 | W-21 频道 | `tests/e2e/test_comm_state_budget.py` |
| #9 | W-20 共享知识 | `tests/e2e/test_comm_state_budget.py` |
| #3 | W-10 规格加载 | `tests/e2e/test_org.py`、`src/platoon/spec.py` |
| #2 | W-02 骨架 | `platoon.api` 与全部模块已实现 |
| #1 | W-01 设计定稿 | `docs/DESIGN.md` 已合入 |

### 2.2 V2 场景与契约（7 个，明确延期）

| Issue | 标题 | 处理 |
| ---: | --- | --- |
| #25 ～ #31 | W-60 ～ W-66：V2 场景、契约与用例 | 不属于 GA v3 范围；保留 issue，作为 1.x 的 V2 输入 |

当前 `docs/specs/` 只有 MVP、阶段二、阶段三与 CLI 场景，没有 `v2-*.md`；这些 issue 的依赖
（场景确认 → 契约 → 用例）尚未启动，不能算 GA 欠账。

### 2.3 阶段五路线图（3 个，按产品决策处理）

| Issue | 标题 | 判断 |
| ---: | --- | --- |
| #22 | W-52 通信层替换为 Zenoh | 不在 GA v3 范围；当前进程内通信已满足单机产品闭环 |
| #21 | W-51 MVP 验收：真实仓库人见证 | 需要负责人参与；发布说明里继续列为外部动作 |
| #20 | W-50 真实模型适配器与冒烟测试 | 需要负责人提供 key；GA 候选保留 `LLMProvider` 接口，不内置云厂商 |


## 3. 已知欠账

### 3.1 P0：GA 签核前必须处理

1. **版本号与 tag 口径**（仓库审计已记录）
   - `pyproject.toml` 与 `__init__.py` 是 `1.0.0`，`v1.0.0` tag 指向旧提交。
   - 当前 `Unreleased` 已包含 P27 ～ W-82 的大量增量。
   - 行动：负责人确认发布号（建议 `1.1.0`），同步三处版本、更新 CHANGELOG、补 release notes，
     再创建新 tag。未确认前不要发布 `0.9.0`。

2. **发布文档测试计数漂移**
   - W-82 前 README / 用户指南写 `317 passed, 4 skipped`，加入本工作项后为
     `324 passed, 4 skipped`；rebase 到 `origin/main@3140f13` 后同步为 `340 passed, 4 skipped`。
   - 行动：W-82 已同步；后续每次增加用例都要在发布前用 `pytest -q` 复核。

### 3.2 P1：可带条件发布，但应排入下一个修复窗口

1. **W-81 审计持久化的端到端退化**（P29 基准已量化）
   - `MemberRegistry._transaction()` 每次动作全量重写 `record_dir/members.json`，
     连续提交任务时退化为约 O(N²)。
   - P29 实测：`task-direct` 中位约 0.39–0.42ms（W-81 前约 0.10–0.12ms）；
     `task-throughput` 约 500–570 tasks/s（W-81 前约 5600–6200 tasks/s）。
   - 影响：真实模型延迟下不致命，但批量脚本、长会话和 500 条以上顺序任务会明显变慢。
   - 建议：审计改为追加式 JSONL（`record_dir/members.audit.jsonl`）或批量合并写盘；
     成员/邀请变更保留快照。修复后目标 `task-direct ≈ 0.1ms`、吞吐 ≥ 3000 tasks/s。

2. **`compare()` 偶发竞态**（W-73 稳定性复测记录）
   - `src/platoon/compare.py::_drive_to_rest()` 只要求调度器空闲 20ms；回放首个 tick 尚未
     注入人类操作时可能提前返回，把“还没开始回放”误判成“回放完成”。
   - 20 次全套运行中出现 1 次，单测 600 次未复现，属于负载相关偶发。
   - 建议：等待条件改为“所有录制人类操作已注入且调度器空闲”，或在首次 tick 前不做完成判定。

3. **P28 剩余缺口**
   - `install.ps1` 没有等价的 `--reuse`；Windows 仍走完整安装。
   - `serve` 渠道仍由调用方轮询任务状态，没有 `run --submit` 的审批提示。
   - `approvals` 不包含审批原因摘要；需要继续用 `task <id>` / `supervisor` 查看详情。

4. **真实模型冒烟未进 CI**
   - `LLMProvider` 接口、启动检查和决策循环已就绪，但仓库内不绑定云厂商，也没有带 key 的
     真实模型回归。发布说明应继续把它列为“用户自备适配器”的边界。

### 3.3 P2：明确不在 GA v3 范围

- Zenoh 通信层替换（W-52）。
- V2 / 后续功能点：部门广播与摘要、模型档位、组织进化、自动回归门禁、模型分配等。
- 工作区/工具外部副作用的确定性回放；当前只承诺纯组织行为可回放。
- PyPI 上传、GitHub Release 页面、tag 推送等需要外部凭据的动作。

## 4. GA v3 候选门槛

### 4.1 必须全绿（P0）

- [ ] `PLATOON_PENDING=xfail pytest -q` 在 Python 3.11 / 3.12 / 3.13 全部通过，
      跳过项仅为 3 条 Windows/PowerShell 用例和 1 条 harness 自检。
- [ ] `python scripts/rehearse_release.py --profile full` 11/11 通过，退出码 0。
- [ ] `ruff check .`、`ruff format --check .`、`mypy` 通过。
- [ ] `python tools/check_trace.py` 为 MVP 49/49；`python tools/check_version.py` 三处一致。
- [ ] README、用户指南、CHANGELOG、发布检查清单的测试计数与当前 `main` 一致。
- [ ] 版本号与 tag 口径由负责人确认，release notes 与 CHANGELOG 对应同一个发布号。
- [ ] 已完成 issue 关闭；V2 / 阶段五 issue 明确标注“不在 GA v3 范围”。

### 4.2 建议完成（P1，可带条件发布）

- [ ] 审计持久化改为追加式或批量写盘，吞吐回到 ≥ 3000 tasks/s。
- [ ] 修复 `compare()` 的偶发竞态，并补一条负载下的回归或稳定性守护。
- [ ] Windows `install.ps1 --reuse`、`serve` 审批提示、`approvals` 原因摘要。
- [ ] 至少一次真实模型最小任务冒烟，结果只存档、不进 CI。

### 4.3 证据归档

- W-82 验收：`docs/acceptance/w82-ga-v3.md`
- 发布演练：`scripts/rehearse_release.py --report docs/acceptance/w82-ga-v3-rehearsal.md`
  （或临时报告 + 验收文档摘要）
- 发布检查清单：`docs/release-checklist.md` 第 0 节

## 5. 建议的签核顺序

1. 负责人确认发布号与 tag 方案（优先解决 P0-1）。
2. 关闭已完成 issue，给 V2 / 阶段五 issue 打上 `deferred` 或版本标签。
3. 决定 P1 中的审计性能修复是否进入本次 GA；如果进入，修复后重跑基准与 full 演练。
4. 协调者执行版本提升、release notes、tag、PyPI / GitHub Release。
5. 用 `docs/release-checklist.md` 做最终签核，并把 W-82 验收文档作为证据链接。
