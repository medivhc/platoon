# P39 审计持久化性能验收

- 分支：`p39-audit-perf`（基线 `origin/main@1c73ee6`，含 P34 / P35 / P36）
- 日期：2026-12-13
- 环境：Linux 5.15 x86_64；Python 3.12.11 / 3.11.13；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。审计改为追加式 `members.audit.jsonl`，纯审计动作不再重写
  `members.json`；顺序任务吞吐从约 390 tasks/s 回到约 3688 tasks/s。全量
  `420 passed, 4 skipped`，lint / format / mypy / trace / version 全绿。

## 1. 问题

W-82 GA 候选清单把“审计持久化 O(N²)”列为 P1 欠账，P29 的基准也量化了退化：

- `MemberRegistry._transaction()` 每次动作都重写 `record_dir/members.json`；
- 审计条目随任务增长，而每次重写都包含完整 `audit` 数组；
- `Org.submit` / `cancel` / `takeover` / `publish` 都会走这条路径，连续任务因此退化为
  约 O(N²)。

W82 建议改为追加式日志，并给出目标：`task-throughput ≥ 3000 tasks/s`。P29 记录的 W81
前直接交付中位为 0.10–0.12ms，退化后为 0.39–0.42ms。

## 2. 改动

| 文件 | 改动 |
| --- | --- |
| `src/platoon/membership.py` | 成员/邀请继续写 `members.json` 快照；新增 `members.audit.jsonl` 追加日志，按文件偏移增量读取 |
| `src/platoon/membership.py` | `_transaction()` 只在成员/邀请变化时重写快照，纯审计动作只追加 sidecar |
| `src/platoon/membership.py` | 旧格式 `members.json` 中的 `audit` 自动迁移到 sidecar；sidecar 损坏返回 `invalid_membership` |
| `tests/unit/test_membership.py` | 新增 6 条守护：快照不随审计增长、跨 registry 可见、并发追加序号、旧格式迁移、与已有 sidecar 合并、损坏 sidecar |
| `FEATURES.md` | F-MEMBER-005 去掉实现文件路径，只保留“持久化在 record_dir、文件锁、重启可查”的行为 |
| `docs/USER-GUIDE.md` | 成员/邀请快照与审计 sidecar 的文件说明、错误排查提示 |
| `docs/benchmarks.md` | 刷新 6.3.4 端到端/阶段数字，更新 6.4 观察线与 6.5 修复记录 |
| `CHANGELOG.md` | Unreleased / 改进记录 P39 |

### 2.1 存储布局

```text
<record-dir>/
  members.json             # 成员、邀请快照；audit 固定为空数组
  members.audit.jsonl      # 每行一个审计条目，只追加
  members.json.lock        # 进程间文件锁
```

定序保证：

1. 所有读写仍先拿 `members.json.lock` 的 `flock`；
2. 事务开始刷新 `members.json` 与审计 sidecar，按 `seq` 合并新条目；
3. 事务结束先追加审计，再按需原子替换成员快照；
4. 纯审计动作不替换快照，避免把历史审计重新写一遍。

审计文件读取按字节偏移增量进行；崩溃留下的半行会在下一次追加前回退到最后一条完整
JSONL，避免污染后续条目。

## 3. 红灯证据

先写 4 条用例，确认旧实现失败：

```text
$ PYTHONPATH=src:. python -m pytest tests/unit/test_membership.py -q
............F.FF.....
FAILED tests/unit/test_membership.py::test_audit_is_appended_to_sidecar_log_without_growing_snapshot
FAILED tests/unit/test_membership.py::test_legacy_audit_snapshot_is_migrated_to_sidecar
FAILED tests/unit/test_membership.py::test_corrupt_audit_sidecar_is_rejected
3 failed, 18 passed
```

失败原因分别是：sidecar 不存在、旧格式不会迁移、损坏 sidecar 不会被识别。随后补了并发
追加用例，实现后与其余用例一起转绿。

## 4. 绿灯证据

```text
$ PYTHONPATH=src:. python -m pytest tests/unit/test_membership.py -q
23 passed

$ PYTHONPATH=src:. python -m pytest tests/ -q          # Python 3.11
420 passed, 4 skipped in 57.16s

$ PLATOON_PENDING=xfail PYTHONPATH=src:. python -m pytest tests/ -q  # Python 3.12
420 passed, 4 skipped in 42.64s

$ python -m ruff check .
All checks passed!

$ python -m ruff format --check .
192 files already formatted

$ python -m mypy
Success: no issues found in 40 source files

$ python tools/check_trace.py
功能点 83 个，其中 MVP 49 个；已有测试覆盖的 MVP：49/49

$ python tools/check_version.py
version: 1.0.0
sources: pyproject.toml, src/platoon/__init__.py, CHANGELOG.md
```

Python 3.11 / 3.12 全量均为 `420 passed, 4 skipped`。

## 5. 性能对比

同一台机器、同一命令、同一时段，基线 `1c73ee6` 与分支各跑一次：

```bash
PYTHONPATH=src:. python -m tests.bench --suite e2e \
  --repeat 30 --throughput-tasks 500 --throughput-rounds 5
```

| 场景 | 修复前中位 / p95 | 修复后中位 / p95 | 变化 |
| --- | ---: | ---: | ---: |
| `task-direct` | 0.336 / 0.411ms | 0.205 / 0.330ms | -39% / -20% |
| `task-pm` | 0.489 / 0.603ms | 0.372 / 0.527ms | -24% / -13% |
| `task-throughput` | 1.756ms（约 390 tasks/s） | 0.270ms（约 3688 tasks/s） | 9.5× |
| `launch` 1 / 8 角色 | 1.80 / 3.29ms | 1.77 / 3.29ms | 噪声内 |

顺序吞吐达到 W82 建议的 `≥ 3000 tasks/s`。`task-direct` 仍高于 W81 前的
0.10–0.12ms，剩余成本来自追加式审计的文件锁/写入与调度线程通信；关键是它不再随历史
任务数增长。基准机器是共享容器，上表是在外部 Go 基准结束后采集的安静时段结果；随后
同机另一节点跑 pytest、另有 Go 构建时，复跑吞吐降到约 1744–2108 tasks/s、
`task-direct` 0.225–0.257ms，仍是修复前的 4.5–5.4 倍。绝对值只用于同机对比。

## 6. 兼容性

- CLI、`platoon.api`、审计查询的字段与排序不变；`audit` 仍按 `seq` 递增。
- 旧 `members.json` 中带 `audit` 数组的部署可直接启动：首次读取保留旧审计，下一次动作
  一次性迁移到 `members.audit.jsonl`。
- `members.json` 继续作为成员/邀请快照，旧版本读取时 `audit` 为空数组；本分支不承诺
  降级后仍能读到新审计。
- 未修改 `FEATURES.md` 的外部行为，仅移除 F-MEMBER-005 中的实现文件路径。
