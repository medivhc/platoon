# AGENTS.md

给在本仓库里工作的 agent（以及人）的开发约定。动手之前先读完这份文件。

> 多个节点协作时：协调者从 [docs/coordinator/README.md](docs/coordinator/README.md) 开始；其他节点除本文件外，还必须遵守 [docs/coordinator/05-protocol.md](docs/coordinator/05-protocol.md) 的协作协议。

## 项目是什么

Platoon 把 L4 智驾中间件的工程方法（发布订阅、Action、心跳与安全状态机、远程接管、录制回放、资源调度）用到多 agent 协作上，让一组 agent 像公司一样工作。背景和取舍见 [docs/VISION.md](docs/VISION.md)。

## 核心方法：spec-driven TDD

所有功能开发都按六步走，顺序不能跳：

| 步骤 | 产出 | 位置 |
| --- | --- | --- |
| 1. 维护功能文档 | 只写外部可观察行为的功能点 | `FEATURES.md` |
| 2. 搭端到端测试框架 | 测试接缝、夹具、约定 | `tests/e2e/harness/`、`tests/e2e/conftest.py` |
| 3. 拆功能点、写自然语言场景 | Given / When / Then | `docs/specs/` |
| 4. 场景转成具体测试用例 | 可执行的 pytest 用例 | `tests/e2e/test_*.py` |
| 5. 严格 TDD 实现 | 让用例由红变绿的最少代码 | `src/platoon/` |
| 6. 重构 | 不改变行为的结构改进 | 同上 |

**铁律：任何一行实现代码写之前，必须已经存在一个能证明它应该存在、并且确实失败过的测试。**

### 第 1 步：FEATURES.md 只写行为，不写实现

- 每条功能点回答"系统对外表现出什么行为"，不回答"怎么实现"。
- 自检：一句话里出现了具体的库名、数据结构、协议细节、内部模块名，就是越界了，挪到设计文档。
  - 不要写："用 Zenoh 的 queryable 实现任务委派"
  - 应该写："agent 可以向其直接下级发起任务，发起方能看到任务进入已接受状态"
- 每个功能点有稳定 ID：`F-<模块>-<三位编号>`，如 `F-TASK-005`。ID 一旦发布不改、不复用；废弃的功能点标注"已废弃"而不是删除。
- 每个功能点标注范围：`[MVP]`、`[V2]`、`[后续]`。
- 新增或修改功能，**第一步永远是改 FEATURES.md 并让人确认**，确认后才往下走。

### 第 2 步：测试只通过接缝驱动系统

- e2e 测试只通过 `tests/e2e/harness/harness.py` 里的 `OrgHarness` 驱动系统，**不 import `platoon` 的任何内部模块**。
- 系统必须对外提供的接口写在 `harness.py` 的 `PlatoonAPI` / `OrgHandle` 里。这是测试和实现之间唯一的契约：实现怎么重构都不应该动测试。
- 修改契约（新增接口、状态、错误代码）属于第 2 步的工作，要同步更新 FEATURES.md 和受影响的场景。

### 第 3 步：场景要能让人一眼看懂

- 场景写在 `docs/specs/`，ID 形如 `F-TASK-005-b`。
- 每个功能点至少覆盖正常路径和 1–2 个边界或异常情况。
- 写完必须请人确认，并把发现的语义歧义列在文末让人拍板，不要自己默默选一个。

### 第 4 步：用例与场景一一对应

- 用例文件按模块命名，用例名以场景 ID 开头再接行为描述：`test_F_SUP_002_a_third_rejection_degrades_and_stops_retrying`。
- 每个用例都要有 `@pytest.mark.feature("F-XXX-000")`，以及 `mvp` / `v2` / `later` 中的一个标记。
- 时间相关的等待一律用 `wait_until` / `wait_*` 轮询；断言"某事不会发生"用 `stays`。不要写固定时长的 `sleep`。
- 时间阈值通过组织声明压短（见 `OrgSpec.with_supervision`），不在用例里硬编码。

### 第 5 步：红 → 绿 → 重构

1. 选**一个**场景的用例，运行它，**确认失败，并且失败原因是"功能未实现"**。如果是测试自身写错、导入失败、断言写反，先修测试，再确认是合理的红。
2. 写**最少**的实现让它变绿。不要顺手实现 FEATURES.md 之外的东西，也不要提前实现下一个场景。
3. 运行全部测试，确认这个用例变绿、之前的用例没有回归。
4. 需要时重构，重构后再跑一遍全绿。
5. 一个场景做完再做下一个，不要同时开着一堆红灯。

**绝不**为了让测试变绿而修改测试的预期。如果认为测试的预期本身错了，停下来回到第 1 或第 3 步，和人确认后再改。

如果因为时间等原因跳过了红灯确认，要在提交说明里写明跳过了哪些。

## 脚本化模型：测试里不调用真实大模型

- e2e 测试中，每个 agent 的行为由 `ScriptedModel` 按预先写好的回合决定，结果完全确定。
- 动作词表、参数、观察协议写在 `tests/e2e/harness/scripted_model.py` 的模块文档里，实现必须遵守。
- 一个 agent 的回合是一串连续的指令。一轮在以下情况结束：取不到回合、执行完 `deliver` 或 `hang`、遇到 `wait`。一个 agent 要分多轮处理不同事件（例如先委派、之后处理交付）时，用 `WAIT` 分隔。

## 可追溯性

- `python tools/check_trace.py`：列出还没有测试引用的 MVP 功能点，以及测试里引用了但 FEATURES.md 中不存在的 ID。提交前应当通过。
- 实现代码中与某个功能点直接相关的地方，可以在注释里写上功能点 ID，方便反查。
- 提交说明里写上涉及的功能点 ID 或所处的步骤。

## 常用命令

```bash
pip install -e ".[dev]"
pre-commit install              # 提交前自动跑 lint、类型检查、可追溯性检查
pytest                          # 全部
pytest -m mvp                   # 只跑 MVP
pytest -k F_TASK_005            # 只跑某个功能点
pytest tests/harness_selftest   # 只验证测试基础设施
python tools/check_trace.py     # 可追溯性检查
ruff check . && ruff format --check . && mypy   # lint 与类型检查
```

## CI 与代码规范

- 每次推送到 main 和每个 PR 都会跑 CI（`.github/workflows/ci.yml`）：
  - **Lint 与类型检查**：`ruff check`、`ruff format --check`、`mypy`。规则配置在 `pyproject.toml`。
  - **测试**：Python 3.11 / 3.12 / 3.13 三个版本，外加可追溯性检查。CI 摘要里有按模块统计的实现进度。
- **未实现不算失败**：CI 设置了 `PLATOON_PENDING=xfail`，因"功能未实现"而失败的用例记为 xfail，其它任何失败照常让 CI 变红。"功能未实现"只包括两种情况：
  - `platoon.api` 还不存在；
  - 实现代码对尚未做的部分抛出 `NotImplementedError`。

  所以实现时，**尚未实现的接口必须抛 `NotImplementedError`**，不要返回占位值、不要 `pass`，否则会把"未实现"变成"实现错误"，或者更糟，让测试意外通过。
- 本地默认不设置 `PLATOON_PENDING`，红灯照常显示，便于做 TDD。
- CI 必须保持绿色。CI 变红说明有真实的失败，优先修复，不要靠跳过或标记 xfail 绕过。

## 技术约定

- 语言：Python 3.11+。
- 通信层：Zenoh。先用进程内实现把行为跑通，再把通信替换为 Zenoh，作为一个独立步骤，替换前后 e2e 测试都必须全绿。
- 与 ROS2 / Cyber RT 的打通属于远期，通过桥接完成，不进入核心。

## 文档约定

- 文档用中文，代码标识符和用例名用英文。
- 已定的产品决策记在 `docs/VISION.md` 的"已定决策"里；需要讨论的问题记在"待讨论"里。不要把决策只留在聊天记录或提交说明里。
- 改动波及哪份文档，就在同一次提交里一起改。

## 提交约定

- 一次提交只做一件事：一个功能点的红绿重构、一次文档修订、一次契约调整。
- 提交前：`pytest` 中除尚未实现的用例外全部通过，lint、类型检查和 `check_trace.py` 通过（装了 pre-commit 会自动检查）。
- 提交说明第一行用 `docs:` / `test:` / `feat:` / `refactor:` / `chore:` 开头，正文写清楚改了什么、对应哪些功能点。

## 不要做的事

- 不要在没有失败测试的情况下写实现代码。
- 不要为了让测试通过而修改测试的预期。
- 不要在测试里 import `platoon` 的内部模块，也不要在测试里调用真实大模型。
- 不要在 FEATURES.md 里写实现细节。
- 不要自行决定产品语义上的歧义：列出来，交给人确认。
