# W-82 GA v3 准备验收

- 分支：`w82-ga-v3`（rebase 后基线 `origin/main@3140f13`；原始开发基线 `origin/main@a9b544e`）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.12.16（rebase 后复验）；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。Open issue 与已知欠账已盘点；完整发布演练 11/11 通过；新增 1 条组织角色
  E2E 旅程，并修复旅程暴露的回放成员身份丢失问题。rebase 后全量测试 `340 passed, 4 skipped`。

> 版本口径：派工单写 `0.9.0 GA`，仓库当前版本元数据为 `1.0.0`。本次不擅自改版本号，
> 发布号与 tag 方案记录在
> [`docs/coordinator/w82-ga-v3-candidates.md`](../coordinator/w82-ga-v3-candidates.md)。

## 1. 范围

W-82 做三件事，不改变 MVP 功能点范围：

1. 盘点 `main` 上的 open issues 与已知欠账，产出 GA v3 候选清单。
2. 跑完整发布演练，修复演练暴露的问题，留下验收证据。
3. 新增 1 条组织角色相关的真实用户 E2E 旅程。

## 2. Open issue 与欠账盘点

盘点结果见
[`docs/coordinator/w82-ga-v3-candidates.md`](../coordinator/w82-ga-v3-candidates.md)。摘要：

| 分类 | 数量 | 处理建议 |
| --- | ---: | --- |
| 已完成、建议关闭 | 20 | 逐条确认后关闭，避免 GA 清单被历史 issue 淹没 |
| V2 场景 / 契约 / 用例（#25 ～ #31） | 7 | 不在 GA v3 范围，保留到 1.x |
| 阶段五路线图（#22 / #21 / #20） | 3 | Zenoh、人见证、真实模型适配器按产品决策处理 |
| 合计 | 30 | — |

GA 前需要负责人拍板的第一项是版本号：当前 `1.0.0` 与任务口径 `0.9.0` 冲突。其余已知欠账
包括 W-81 审计持久化的 O(N²) 退化、`compare()` 偶发竞态、Windows `install.ps1 --reuse`、
`serve` 审批提示、真实模型冒烟，均已按 P0 / P1 / P2 分级。

## 3. 完整发布演练

### 3.1 首次演练发现的问题

首次运行 `full` 演练时，`format` 步骤失败：

```text
unformatted: File would be reformatted
   --> src/platoon/replay.py:129:33
1 file would be reformatted, 177 files already formatted
```

原因是新增的人类操作比较函数换行方式不符合 Ruff 格式。执行
`.venv/bin/ruff format src/platoon/replay.py` 后复跑，11/11 通过。该失败说明演练的格式门槛
确实在守护新增代码，不是空跑。

### 3.2 最终结果

命令：

```bash
.venv/bin/python scripts/rehearse_release.py --profile full \
  --report /tmp/opencode/w82-rehearsal-final.md --json
```

结果：`ok=true`，11/11 通过，退出码 0。

| # | 步骤 | 状态 | 退出码 | 耗时 s |
| --- | --- | --- | ---: | ---: |
| 1 | version · 版本一致性 | 通过 | 0 | 0.022 |
| 2 | trace · 可追溯性 | 通过 | 0 | 0.015 |
| 3 | lint · `ruff check .` | 通过 | 0 | 0.023 |
| 4 | format · `ruff format --check .` | 通过 | 0 | 0.022 |
| 5 | types · `mypy` | 通过 | 0 | 0.124 |
| 6 | tests · `pytest -q` | 通过 | 0 | 28.208 |
| 7 | build · `python -m build` | 通过 | 0 | 3.922 |
| 8 | wheel · `verify_release.py` | 通过 | 0 | 5.374 |
| 9 | smoke · `smoke_e2e.py --source` | 通过 | 0 | 0.243 |
| 10 | install · `install.sh` 临时 venv | 通过 | 0 | 3.949 |
| 11 | e2e · `e2e_release.py` | 通过 | 0 | 0.799 |

## 4. 全量测试

rebase 到 `origin/main@3140f13` 后复验：

```bash
PLATOON_PENDING=xfail uv run --extra dev -p 3.12 python -m pytest tests/ -q
# 340 passed, 4 skipped in 27.46s
```

W-82 原始验收（rebase 前，基线 `a9b544e`）曾覆盖 3.11 / 3.12 / 3.13，均为
`324 passed, 4 skipped`：

| Python | 结果 |
| --- | --- |
| 3.11 | `324 passed, 4 skipped in 29.57s` |
| 3.12 | `324 passed, 4 skipped in 28.48s` |
| 3.13 | `324 passed, 4 skipped in 28.00s` |

4 个跳过项均为预期跳过：3 条 `tests/acceptance/test_windows_scripts.py` 的 Windows +
PowerShell 专用用例，以及 `tests/harness_selftest/test_harness.py:88` 的
“`platoon.api` 已存在”自检。W-82 原始基线为 `322 passed, 4 skipped`，加入本工作项的 2 条用例后为
`324 passed, 4 skipped`；rebase 合入 P30/P31/P32/P33 后为 `340 passed, 4 skipped`。

## 5. 新增组织角色 E2E 旅程

用例：
`tests/acceptance/test_user_journey_pack.py::test_member_submit_task_and_owner_audit_journey`

旅程只通过 `install.sh` 安装后的 `platoon` 子进程工作：

1. 用包含 owner / admin / member 的组织声明启动 `run`，以 `--as carol`（member）向 `pm`
   下发任务。
2. 任务进入 `delivered`，快照的 `issuer` 是 `carol`，交付结果是 `member-task-1`，并导出录制。
3. owner `alice` 查询审计，只能看到一条 `task.submit`，`actor=carol`、`target=t1`、`outcome=ok`。
4. member `carol` 读取审计被拒绝，稳定错误码 `permission_denied`。
5. 用导出录制执行 `replay --json`，回放后任务 `issuer` 仍为 `carol`，状态仍为 `delivered`。

这条旅程把“成员身份 → 任务归属 → 审计权限 → 录制回放”串成了一个用户可见闭环。

## 6. 旅程暴露的回放缺陷与修复

首跑新旅程时，`replay` 报 `replay_diverged`：

```text
messages 在第 0 项分叉：
录制 {'source': 'carol', 'target': 'pm', ... 'issuer': 'carol' ...}
回放 {'source': 'alice', 'target': 'pm', ... 'issuer': 'alice' ...}
```

根因：`human_actions` 只记录动作、payload 与输入位置，没有记录执行成员；回放时统一使用
`MemberRegistry.default_actor`（第一个 owner），所以成员提交的任务在回放中变成 owner 提交。

修复：

- `Recorder.record_human_action()` 增加可选 `actor` 字段；
- `Org._record_human_action()` 在提交、取消、接管、发布时写入执行成员；
- 回放优先使用录制中的 `actor`，旧录制缺少该字段时退回默认成员，保持兼容；
- 人类操作比较对 `actor` 做“录制有才比较”的兼容处理，避免旧录制误报分叉。

回归用例：
`tests/e2e/test_rec.py::test_F_REC_002_s_replay_preserves_the_submitting_member`。

## 7. 改动文件

| 文件 | 改动 |
| --- | --- |
| `docs/coordinator/w82-ga-v3-candidates.md` | 新增 GA v3 候选清单与 issue / 欠账盘点 |
| `docs/acceptance/w82-ga-v3.md` | 本验收记录 |
| `tests/acceptance/test_user_journey_pack.py` | 新增组织角色 E2E 旅程 |
| `tests/e2e/test_rec.py` | 新增回放成员身份回归用例 |
| `src/platoon/recorder.py` | 人类操作记录可选 `actor` |
| `src/platoon/org.py` | 提交 / 取消 / 接管 / 发布记录成员，回放按成员注入 |
| `src/platoon/replay.py` | 人类操作比较兼容 `actor` |
| `README.md` / `docs/USER-GUIDE.md` | 测试计数同步为 rebase 后实测的 `340 passed, 4 skipped` |
| `docs/release-checklist.md` | 增加 W-82 第 0 节 |
| `CHANGELOG.md` | 记录 W-82 盘点、旅程、回放修复与文档同步 |

## 8. 残余风险

- **版本号 / tag**：`0.9.0` 与仓库 `1.0.0` 冲突，发布前必须由负责人确认。
- **审计性能**：W-81 的全量重写仍是已知 O(N²) 退化，W-82 未修改；GA 是否阻塞由负责人决定。
- **`compare()` 偶发竞态**：W-73 记录的负载相关偶发问题仍存在，建议在下一个修复窗口处理。
- **外部动作**：PyPI 上传、GitHub Release、tag 推送、真实模型人见证仍需协调者 / 负责人执行。

## 9. 复现

```bash
# 全量测试（三版本）
PLATOON_PENDING=xfail uv run --extra dev -p 3.11 python -m pytest -q
PLATOON_PENDING=xfail uv run --extra dev -p 3.12 python -m pytest -q
PLATOON_PENDING=xfail uv run --extra dev -p 3.13 python -m pytest -q

# 新增旅程与回归
pytest -q tests/acceptance/test_user_journey_pack.py -k member_submit
pytest -q tests/e2e/test_rec.py -k submitting_member

# 完整发布演练
python scripts/rehearse_release.py --profile full \
  --report /tmp/opencode/w82-rehearsal-final.md --json
```
