# P8 代码审查：org / recorder / replay

- 审查分支：`p8-review`（基于 `fd7d17a`）
- 审查范围：`src/platoon/org.py`、`src/platoon/recorder.py`、`src/platoon/replay.py`
- 审查方式：逐行阅读 + 对照 `docs/DESIGN.md` 第 6/9/13/15 节与 `tests/e2e/test_rec.py`，并对可疑路径写了临时探针（未进入仓库）
- 结论：三个模块的主干设计是清楚的（单线程写录制、快照缓存、原子导出、按输入序号回放、确定性 ID），当前测试全绿。但回放对“非纯脚本化”的录制仍有实质性缺口；本次只做了行为不变的低风险重构，风险项保留在下面。

## 严重度定义

| 级别 | 含义 |
| --- | --- |
| Blocker | 主线功能错误、数据损坏或测试必红，必须立即修 |
| Major | 合法场景下行为错误或契约不满足，应排期修 |
| Minor | 边界、诊断、健壮性问题，不阻塞当前验收 |
| Nit | 可读性、重复、死代码 |

本次没有发现 Blocker。

## 发现汇总

| ID | 严重度 | 位置 | 问题一句话 |
| --- | --- | --- | --- |
| P8-01 | Major | `org.py::_on_tick` / `LogicalClock` / `replay.py::run` | 回放无法重现“hang → 失联 → `assignee_lost`”的录制 |
| P8-02 | Major | `replay.py::ReplayModel.next_turn` / `agent.py` 回放分支 | 回放不还原模型成本与运行期模型故障，LLM 录制会分叉 |
| P8-03 | Minor | `org.py::_takeover` 的 `deliver` 分支 | 人工交付子任务后不通知 issuer，上级可能永久等待 |
| P8-04 | Minor | `org.py::_apply_replay_actions` | `after_seq < current_seq` 时静默延后注入，直到结果比对才报错 |
| P8-05 | Minor | `recorder.py::load_recording` | 文件不存在/不可读时泄漏原始 `OSError`，不是稳定错误码 |
| P8-06 | Minor | `recorder.py::load_recording` | 缺少 `version` 时默认按当前版本接受 |
| P8-07 | Minor | `recorder.py::load_recording` | `messages` 元素、`model_calls.turn/observation` 类型未校验 |
| P8-08 | Minor | `replay.py::Replayer.run` | 每次回放创建的临时目录从不清理 |
| P8-09 | Minor | `replay.py` + `agent.py` 回放分支 | 回放导出的录制 `model_calls` 为空，无法再次回放 |
| P8-10 | Minor | `replay.py::_drive_to_end` | 固定 10s 超时且超时被报成 `replay_diverged` |
| P8-11 | Minor | `org.py::stop` / `export_recording` | 同步命令无超时，长时间动作会卡住 stop/export；`_stop` 抛错时跳过 `scheduler.stop()` |
| P8-12 | Minor | `replay.py::Replayer.run` | 失败清理里的 `org.stop()` 若再抛错会掩盖原始异常 |
| P8-13 | Nit | `org.py` / `recorder.py` | 接管决策集合在两处硬编码，存在漂移风险 |
| P8-14 | Nit | `recorder.py::ModelCall` | 局部 dataclass 只做中转，构造后立即拆回 dict |
| P8-15 | Nit | `replay.py::_INVALID` | 哨兵 action 与真实回合共用一个命名空间 |
| P8-16 | Nit | `recorder.py::export` | JSON 序列化失败时会留下 `.tmp` 文件 |
| P8-17 | Nit | `org.py::_stop` | 回放时 `stop` 的额外 payload 字段不会被保留 |

---

## Major

### P8-01 回放无法重现心跳失联

**位置**：`src/platoon/org.py` `_on_tick`（心跳检查）、`Org.__init__` 中 `LogicalClock`；`src/platoon/replay.py` `Replayer.run`。

**问题**：回放使用冻结的 `LogicalClock`，而 `check_heartbeats` 依赖 `now - last_seen > heartbeat_timeout_s`。被 `hang` 的 agent 在 `last_seen` 冻结后，逻辑时间也永远不前进，因此回放永远不会产生 `assignee_lost`。录制里的 `hang` 回合会被重放，但随后应出现的 `failed` 任务事件永远不会出现。

**实测**（临时探针，`heartbeat_timeout_s=0.05`）：

```text
original task state: failed reason: assignee_lost
task_events: accepted → running → failed
replay raised: replay_diverged
  回放与录制不一致：task_events 长度不一致：录制 3，回放 2
```

**影响**：`DESIGN.md` §15.3 明确要求“失联/超时以录制中的事件重现”，但当前只要录制包含 hang，回放就无法通过；这是回放保真度的功能缺口。

**建议**：二选一，并补 e2e（现有 `tests/e2e/test_rec.py` 未覆盖 hang 回放）：

1. 回放模式不跑真实心跳，而是把录制中的 `failed/assignee_lost` 当作输入事件，在与录制一致的输入边界触发；
2. 或让 `LogicalClock` 随录制输入/超时事件推进，使 `check_heartbeats` 在回放时复现同一判定。

不建议直接在现有测试上放宽 `_verify`，那会把“未重现”变成“静默通过”。

### P8-02 回放不还原模型成本与运行期模型故障

**位置**：`src/platoon/replay.py` `ReplayModel.next_turn`；`src/platoon/agent.py` `AgentRunner.run_turn` 的 `if self._replay` 分支。

**问题**：

- 录制里 `model_calls[].cost` 有值，但回放分支不调用 `BudgetBook.charge`。脚本化 `spend` 动作会重放，LLM 的 token 成本不会。
- 运行期模型故障在录制里表现为 `turn=None`、`text="model_unavailable: ..."`，同时任务被以 `model_unavailable` 失败。回放只把 `turn=None` 当成“本轮结束”，不会失败任务，后续事件链因此与录制不同。

**实测**：

```text
# LLM 正常交付
original child: succeeded  budget dev: {'used': 1, 'limit': 10000}
replayed child: succeeded  budget dev: {'used': 0, 'limit': 10000}

# 运行期模型故障
original child: failed model_unavailable
replay raised: replay_diverged
  录制中还有 1 次模型调用，但回放已无事件可处理
```

**影响**：`budget()` 是对外可查询状态，回放结果与录制不一致；模型故障录制完全无法回放。当前 MVP `F-REC-002` 只覆盖纯脚本化，所以测试没红，但设计与“录制可回放”的一般承诺不满足。

**建议**：在录制中明确“决策尝试的结局”（正常回合 / 无效输出 / 模型故障），回放时：

- 正常回合按 `cost` 扣费；
- 无效输出沿用现有 `__invalid__` 逻辑；
- 模型故障按录制中的原因让当前任务失败并通知 issuer。

若短期不做，应在 `DESIGN.md` / harness 契约里明确“回放只保证脚本化、无模型成本的闭环”，避免把限制留给用户猜。

---

## Minor

### P8-03 人工交付子任务后不通知 issuer

`org.py::_takeover` 的 `deliver` 分支只做 `set_result` + `transition("succeeded")`。正常 `deliver`（`actions.py::_deliver`）在 issuer 是 agent 时会发 `task_delivered`。如果人类接管的是一个**子任务**，它的上级不会收到交付事件，任务图可能停在 `running`。

`DESIGN.md` §9.4 只写了“任务直接 `succeeded`”，没有写通知语义；建议产品确认后补 `_notify(issuer, task.observation("task_delivered"))`（issuer 为 human 时自然没有收件 agent）。同样值得确认 `cancel` 嵌套任务时是否需要通知 issuer。

### P8-04 人类操作越界时静默延后注入

`org.py::_apply_replay_actions` 只在 `after_seq > current_seq` 时返回；当 `after_seq < current_seq` 时会直接把操作注入到更晚的边界。现有 `human_actions` 逐项比对通常能兜住（回放记录的 `after_seq` 会变成当前值），但错误会表现为后面的“人类操作分叉”，诊断不指向真正的越界点。

建议在 `after_seq < current_seq` 时立即抛 `replay_diverged`，并在 `load_recording` 中校验 `human_actions.after_seq` 非递减、动作按边界有序。

### P8-05 录制文件读取失败泄漏原始 `OSError`

`recorder.py::load_recording` 只捕获 `ValueError`（JSON 解析），`FileNotFoundError` / `IsADirectoryError` / `PermissionError` 会原样抛出：

```python
load_recording("/missing.rec")  # FileNotFoundError, code=None
```

CLI 会把它归类为 `cli_error`（exit 1），而结构错误是 `invalid_recording`（exit 2）。是否要把“文件不存在”也映射成 `invalid_recording` 属于产品语义，建议确认后统一；至少应在文档里写明。

### P8-06 缺少 `version` 时被静默接受

`data.get("version", RECORDING_VERSION)` 把“没有版本字段”当成当前版本。版本字段是回放兼容性的关键，建议缺失即 `invalid_recording`；如果确实要兼容早期无版本文件，应写清理由并加注释。

### P8-07 录制元素校验不完整

`load_recording` 已校验 `task_events` 和 `human_actions` 的结构，但：

- `messages` 只校验是列表，元素是否含 `source/target/event` 未校验；
- `model_calls` 只校验三个键存在和 `role` 是字符串，`turn` 不是 dict 时 `ReplayModel` 会静默返回 `None`（被当成正常结束回合），而不是 `invalid_recording`。

回放目前不消费 `messages`，风险较低；但 `model_calls.turn` 的类型错误会变成“回放分叉”，诊断成本高。

### P8-08 回放临时目录泄漏

`Replayer.run` 用 `tempfile.mkdtemp(prefix="platoon-replay-")` 作为 `record_dir`，但 `Replayer`/`Org.stop()` 都不会删除它。每次成功或失败的回放都会在 `/tmp` 留下一个目录。建议：

- 在 `Org` 上记录“该目录由回放临时创建”，`stop()` 时清理；或
- 回放默认不写盘，只有调用 `export_recording` 才使用用户指定路径。

### P8-09 回放导出的录制无法再次回放

回放分支不写 `model_calls`，因此 `replayed.export_recording(...)` 得到的是 `model_calls: []` 的录制。用它再调 `api.replay` 会报：

```text
replay_diverged: 回放产生了录制中不存在的 1 次模型调用（首个角色 pm）
```

现有用例只比较回放导出的人类操作位置，没有二次回放，所以没红。若希望“导出 → 回放 → 再导出”闭环成立，应在回放时把消费的模型调用原样写回新录制；否则应在文档中说明回放导出仅用于审计。

### P8-10 回放超时：硬编码且错误码不精确

`_drive_to_end(timeout=10.0)` 是硬编码；大录制或慢 CI 可能误判，而且超时统一报 `replay_diverged`，与“录制确实分叉”混在一起。建议把超时作为可配置参数，并用更明确的 reason（例如“回放超时，最后 seq=…”）；同时保留“空闲但仍有未消费调用”时立即报分叉的现有行为。

### P8-11 stop / export 可能被长动作阻塞

`Org.stop()` 和 `Org.export_recording()` 都通过 `scheduler.call` 同步投递命令，没有超时。若调度线程正在执行最长 120s 的 `run_tests`，stop/export 会一直等。`stop()` 里 `scheduler.call(self._stop)` 若抛错，后面的 `scheduler.stop()` 不会执行，调度线程可能残留（当前 `_stop` 内部清理大多不会抛，但这是结构性风险）。

建议：至少用 `try/finally` 保证 `scheduler.stop()` 一定执行；是否给 `call` 加超时属于调度器契约调整，单独评估。

### P8-12 回放失败清理可能掩盖原始异常

`Replayer.run`：

```python
except BaseException:
    org.stop()
    raise
```

如果 `org.stop()` 自身再抛错，原始 `replay_diverged` / 校验错误会被替换。测试夹具对 stop 做了 `suppress`，回放路径没有。建议 `contextlib.suppress(Exception)` 包住清理，保留原始异常（清理失败可另记日志）。

---

## Nit

- **P8-13**：`org.py::takeover` 的 `{"continue","deliver","cancel"}` 与 `recorder.py::_TAKEOVER_DECISIONS` 重复。建议收敛到一个公开常量，避免未来只改一处。
- **P8-14**：`recorder.ModelCall` 只是 `record_model_call` 内的临时中转，构造后马上拆成 dict；可以直接构造 dict，减少一层。
- **P8-15**：`replay._INVALID = {"action": "__invalid__"}` 用普通 action 名做哨兵。当前 `ACTION_NAMES` 不含它，风险低；更稳妥的是独立字段（如 `{"__replay_invalid__": True}`）。
- **P8-16**：`Recorder.export` 先写 `<name>.tmp` 再 `replace`。若 `json.dumps` 或 `write_text` 失败，`.tmp` 可能残留（目标文件不会被破坏）。可在 `except` 中清理临时文件。
- **P8-17**：回放 `stop` 时 `_stop()` 固定记录 `payload={}`，录制中 `stop` 的额外 payload 字段（校验允许）不会保留，逐项比对会分叉。建议 `_stop` 接收并透传 payload。

---

## 正向观察

- `Recorder` 单写者模型与 `Org` 的“调度线程内改状态、查询读快照”配合清楚；`_snapshot` 整体替换，读侧深拷贝，避免了大部分锁问题。
- `task._task_snapshots` 按 `revision` 缓存，避免每个事件深拷贝全部历史任务，是有效的性能优化；`TaskTable` 是唯一状态转换点，边界清晰。
- `Recorder.export` 使用临时文件 + `replace`，正常路径下不会产生半份录制。
- 回放按 `(role, 第 n 次)` 消费回合，配合 `task_events` / `human_actions` 逐项比对，能在大多数分叉上给出第一处差异；`after_seq` 越界也会在空闲时快速失败，不等超时。
- `stop()` 的幂等性和 `non_terminal()` 快照下的终态跳过是必要的：父任务先取消会连带取消子任务，循环里必须跳过已变终态的子任务。

## 本次低风险重构（行为不变）

1. `Org._record_human_action(action, payload)`：把 5 处重复的
   `record_human_action(after_seq=current_seq)` + `next_input_seq()` 收口，降低以后新增人类操作时忘记推进序号的概率。
2. 删除 `recorder.HumanAction` 死代码（全仓库无引用）。
3. 给 `Org._stop` 的终态跳过补注释，说明它不是冗余判断，而是父任务递归取消后的必要保护。

未修的风险项（P8-01/02/03/04 等）都需要行为或契约变更，按仓库 TDD 约定应先补失败用例并与负责人确认语义，因此只记录不修改。

## 验证

基线（重构前后一致）：

```text
PLATOON_PENDING=xfail python3.13 -m pytest tests/ -q
117 passed, 1 skipped

ruff check / ruff format --check / mypy（三个目标文件）
全部通过
```

复现探针使用 `mvp_org()` + `ScriptedModel` / `FakeLLM`，临时脚本放在 `/tmp/opencode`，未提交到仓库。建议后续把 P8-01、P8-02、P8-03 分别补成 e2e 用例后再修。

## 后续处理（P14，2026-12-12）

- **P8-06 已修复**：`version` 缺失即 `invalid_recording`，不再默认当前版本。
- **P8-07 已修复**：校验 `messages` 元素字段，以及 `model_calls` 的 `observation` / `turn` /
  `invalid` / `text` / `cost` / `messages` 类型；类型错误在回放前拒绝。
- **P8-05 保持现语义并补文档**：文件不存在/不可读仍是 CLI `cli_error`（退出码 1），
  文件存在但结构损坏才是 `invalid_recording`（退出码 2）。
- 新增损坏 JSON、版本不匹配、缺必需列表、元素字段错误与修复后重放用例，见
  [`p14-p3-loop.md`](../acceptance/p14-p3-loop.md)。
