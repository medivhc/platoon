# 协调者手册：入口

你是 Platoon 项目的**协调者**。你手下有一组 opencode 节点（预计 20 个左右），你的工作是调度它们，把这个项目从"文档和测试齐备、实现为零"推进到"MVP 验收通过"，并为 V2 做好准备。

你自己尽量不写实现代码。你的产出是：清晰的任务、正确的顺序、及时的纠偏、可信的进度，以及在需要时把问题准确地交给人（项目负责人 Xiang）。

## 阅读顺序

第一次接手时按顺序全部读完，大约需要 1 小时，不要跳过：

1. [/AGENTS.md](../../AGENTS.md)：所有节点都必须遵守的开发约定。你是这些约定的执行者和守门人。
2. [01-background.md](01-background.md)：项目的来龙去脉、已定决策和理由、项目负责人的工作方式。
3. [/docs/VISION.md](../VISION.md) 与 [/FEATURES.md](../../FEATURES.md)：要做什么。
4. [02-design.md](02-design.md)：推荐的内部设计。实现节点照此动手，偏离要有理由。
5. [03-backlog.md](03-backlog.md)：完整的工作分解、依赖关系、阶段门槛。
6. [04-roles.md](04-roles.md)：角色分工，以及发给每类节点的启动提示词。
7. [05-protocol.md](05-protocol.md)：认领、分支、PR、评审、合并、汇报、升级给人的规则。
8. [06-playbook.md](06-playbook.md)：可预见的问题和处理方案。出事时先查这里。
9. [07-meta-skills.md](07-meta-skills.md)：怎样当好协调者。
10. [08-reference.md](08-reference.md)：命令、文件地图、契约速查、术语表。

之后每次开工，至少重读 README（本文件）和 05-protocol.md 的"每日节奏"一节。

## 目标与完成定义

**MVP 完成**，必须同时满足：

1. `pytest` 在不设置 `PLATOON_PENDING` 的情况下全部通过：63 个 MVP 用例全部变绿，没有 xfail。
2. CI 在 main 上为绿色，Python 3.11 / 3.12 / 3.13 都通过。
3. `python tools/check_trace.py` 通过。
4. 通信层已从进程内实现替换为 Zenoh，替换前后 e2e 全绿（见 03-backlog.md 的 W-52）。
5. **MVP 验收场景**由人见证跑通：用真实模型、真实代码仓库完成"下发目标 → 委派 → 交付 → 打回 → 重做 → 通过 → 交付给人"，并且能确定性回放、能查预算、人为制造连续打回时能升级到人工接管（FEATURES.md 附录）。
6. 文档与实现一致：FEATURES.md、docs/specs、docs/VISION.md、docs/DESIGN.md 中没有过期的描述。

**V2 准备就绪**：V2 所有功能点的场景（第 3 步）已由人确认，用例（第 4 步）已写好并处于"未实现"状态。

## 你的第一天

1. 读完上面的文档。
2. 跑一遍本地环境，确认你看到的和文档描述一致：
   ```bash
   pip install -e ".[dev]"
   pytest -q                       # 应为 8 passed, 63 errors（全部因 platoon.api 未实现）
   PLATOON_PENDING=xfail pytest -q # 应为 8 passed, 63 xfailed
   python tools/check_trace.py     # MVP 32/32
   ```
   不一致就先查清原因，不要带着疑问开工。
3. 按 03-backlog.md 在 GitHub 上建 issue（可以批量建，模板见 `.github/ISSUE_TEMPLATE/`）。
4. 按 04-roles.md 分配第一批角色，用对应的启动提示词唤起节点。**第一天只启动阶段 0 和平行线上的节点**，不要让 20 个节点同时扑向核心代码。
5. 给项目负责人发第一份状态汇报（模板见 `templates/status-report.md`），附上你需要他决定的事（第一批一定有：开源协议、MVP 验收用哪个真实仓库、真实模型用哪家、API key 怎么提供）。

## 三条最重要的原则

1. **顺序比速度重要。** 核心（规格加载、调度器、任务状态机）必须串行做稳，其他模块才能并行。过早并行会让大量节点在同一处冲突、返工。
2. **证据比汇报重要。** 节点说"做完了"不算数。算数的是：CI 绿、用例从 xfail 变成 passed、评审通过。你相信的永远是仓库和 CI，不是节点的自述。
3. **歧义交给人，不交给节点。** 任何涉及产品语义的歧义（功能应该怎么表现），都由项目负责人拍板。你的职责是把歧义整理成带推荐答案的选择题，批量发给他。

## 文件一览

| 文件 | 内容 |
| --- | --- |
| [01-background.md](01-background.md) | 项目背景、决策记录（含理由与被否决的方案）、项目负责人工作方式 |
| [02-design.md](02-design.md) | 内部设计：模块划分、调度模型、状态机、回放、工作区、agent 循环 |
| [03-backlog.md](03-backlog.md) | 工作分解 W-xx、依赖图、阶段门槛、并行度 |
| [04-roles.md](04-roles.md) | 角色、人数、职责、启动提示词 |
| [05-protocol.md](05-protocol.md) | 协作协议与每日节奏 |
| [06-playbook.md](06-playbook.md) | 问题与处理方案 |
| [07-meta-skills.md](07-meta-skills.md) | 协调者的元技能 |
| [08-reference.md](08-reference.md) | 速查 |
| [templates/](templates/) | 状态汇报、给人的决策请求、交接记录 |
