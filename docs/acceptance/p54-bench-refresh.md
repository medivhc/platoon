# P54 性能基准刷新验收

- 分支：`p54-bench-refresh`（基于 `origin/main@8d5d695`，含 P52）
- 对照基线：`a5225ea`（P41 基线，独立 worktree；未修改 `src/`）
- 日期：2026-12-13
- 基准环境：Linux 5.15 x86_64；12th Gen Intel i7-12700（20 逻辑核，共享容器）；
  Python 3.12.11（uv）；PyYAML 6.0.4；scripted 模型
- 校验环境：Python 3.13.5；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。未发现超过 10% 的真实回归；同时修复了成员审计持久化路径在并发/长会话下
  的回归，任务提交、PM 链路与并发会话吞吐明显改善。

## 1. 方法

在 `origin/main@8d5d695` 上创建 `p54-bench-refresh`，并用 `a5225ea` 的独立 worktree 作为
基线。基线与分支交替运行，避免“先跑基线、后跑分支”带来的负载漂移；每轮取中位数，表中再取
各轮中位数的中位数，p95 取各轮 p95 的中位数（workspace 的 `p95all` 为合并样本的 p95）。

```bash
# 端到端任务链路与启动：每轮 repeat=50，吞吐 500 任务 × 5 轮
python -m tests.bench --suite e2e --repeat 50 \
  --throughput-tasks 500 --throughput-rounds 5

# 任务链路独立进程：每轮 repeat=100
python tools/bench.py --tasks --repeat 100

# 启动与 workspace worktree
python tools/bench.py --agents 1 3 8 --repeat 200
python tools/bench.py --workspace --agents 1 3 8 --repeat 100

# CLI 冷启动：每轮 50 个样本
python tools/bench.py --cli --repeat 50

# 50 路并发会话：每轮 10 轮
python tools/bench.py --throughput --sessions 50 --rounds 10

# spec / decision / pipeline 分层基准
python -m tests.bench --suite spec --suite decision --suite pipeline --repeat 50

# 安装：干净 venv + wheel + 安装后 smoke
python scripts/journey_e2e.py --python <python>
```

端到端场景走 `tests.bench` 的公开 API；CLI 使用真实子进程；安装使用
`scripts/journey_e2e.py` 的 install 阶段。容器与宿主机上的并行构建、语言服务器等负载会让单次
结果抖动，因此结论以交替多轮的中位数与 p95 为准。

## 2. 结果

| 场景 | 指标 | P41 分支 | 本轮基线 | 本分支 | 本分支 vs 基线 | 本分支 vs P41 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| task-direct | 中位 / p95 ms | 0.1973 / 0.3456 | 0.2141 / 0.2779 | 0.1647 / 0.2367 | -23.1% / -14.8% | -16.5% / -31.5% |
| task-pm | 中位 / p95 ms | 0.3884 / 0.5040 | 0.4073 / 0.4486 | 0.3504 / 0.4174 | -14.0% / -7.0% | -9.8% / -17.2% |
| task-throughput | 单任务中位 ms | 0.2707（3694/s） | 0.2983（3303/s） | 0.2409（4113/s） | -19.2% / +24.5% | -11.0% / +11.3% |
| launch | roles=1 中位 ms | 1.7853 | 1.8323 | 1.8471 | +0.8% | +3.5% |
| launch | roles=8 中位 ms | 3.2532 | 3.4057 | 3.4256 | +0.6% | +5.3% |
| cli-cold-start | `--version` 中位 / p95 ms | 21.556 / 23.237 | 23.135 / 24.016 | 23.108 / 23.964 | -0.1% / -0.2% | +7.2% / +3.1% |
| install | 干净 venv + smoke 秒 | 3.78 | 4.11 | 3.96 | -3.6% | +4.8% |

补充结果（采样轮数见括号）：

| 场景 | 本轮基线 | 本分支 | 变化 |
| --- | ---: | ---: | ---: |
| 50 路并发会话（交替 8 轮） | 720.9 tasks/s，轮延迟 51.4ms | 1658.0 tasks/s，轮延迟 19.8ms | +130.0% / -61.5% |
| 50 路并发会话（较早稳定 5 轮） | 2297.9 tasks/s，轮延迟 21.8ms | 2770.0 tasks/s，轮延迟 15.1ms | +20.5% / -30.7% |
| launch（9 轮 × 200，roles=1/3/8） | 0.51 / 0.73 / 1.27ms | 0.50 / 0.71 / 1.30ms | -1.4% / -1.8% / +2.3% |
| launch p95all（9 轮 × 200） | 0.91 / 1.39 / 2.28ms | 0.97 / 1.31 / 2.43ms | +6.9% / -6.1% / +6.3% |
| launch-workspace（9 轮 × 100） | 5.30 / 8.57 / 10.41ms | 4.53 / 6.65 / 10.83ms | -14.6% / -22.4% / +4.0% |
| launch-workspace p95all（9 轮 × 100） | 22.66 / 26.37 / 36.71ms | 11.86 / 17.11 / 37.87ms | -47.7% / -35.1% / +3.2% |

并发会话的绝对吞吐对共享容器负载非常敏感；同一时段的 A/B 对照方向稳定，但不同批次的绝对
数字可以从数百到数千 tasks/s 变化。这里保留两组观测，避免把单次高负载下的绝对值当作承诺。

## 3. 回归根因与修复

初筛在并发会话与长会话审计追加上发现明显退化。根因在 W-81/P45 引入的成员与审计持久化路径：

- 每次 `require()` 都通过 `_read()` 获取跨进程文件锁并刷新审计 sidecar；高频权限检查因此
  反复打开锁文件与审计文件。
- 每次 `record()` 的 flush 都会扫描整份 `_audit` 列表挑出未落盘条目；长会话下退化为
  O(N²)，并伴随重复读取未变化的 sidecar。

修复集中在 `src/platoon/membership.py`，不改变对外契约：

1. 读取路径（`require` / 成员查询）只使用进程内锁并只刷新成员快照；跨进程文件锁留给写入
   事务。`audit_log()` 仍显式刷新审计，保持跨进程可见性。
2. 审计 sidecar 的文件指纹未变化时直接复用内存条目，跳过重复读取。
3. `_flush_audit_locked` 从 `_audit` 尾部收集未落盘条目，并保持一个追加式文件描述符，
   避免每次追加都扫描历史与重新打开文件。
4. 文件描述符用 `_Fd.__del__` 兜底关闭，而不是 `weakref.finalize`；后者会为每个 registry
   注册 finalizer，在快照发布等高频路径上制造可观测的 GC 停顿。

审计追加微基准（单 registry，50 条预热后 7 轮 × 3000 条）：

| 版本 | 每轮 records/s | 中位 |
| --- | --- | ---: |
| 本轮基线 `a5225ea` | 17335.7 / 9521.5 / 6595.9 / 5272.1 / 4184.5 / 3352.1 / 2972.5 | 5272.1 |
| 本分支 | 46341.6 / 45703.0 / 46057.8 / 46856.4 / 46733.7 / 46659.0 / 47106.3 | 46659.0 |

基线随审计历史增长从首轮约 17.3k 降到约 3.0k records/s；分支稳定在约 46–47k，中位提升约
8.9×。修复后的 e2e 中，`stage-submit-to-dispatch`（human→w1）中位 0.1389 → 0.0981ms
（-29.4%），p95 0.2747 → 0.1318ms（-52.0%），与 `task-direct` 的改善方向一致。

修复过程中还发现，持久化文件描述符若用 `weakref.finalize` 兜底，会让 `snapshot-publish`
在完整微基准进程中间隔出现约 60µs 的 GC 停顿，表中位从约 0.025ms 抬到约 0.055ms；改用
`_Fd.__del__` 后恢复到与基线相同的 0.025ms 量级。

## 4. 回归筛查

- **同进程顺序噪声**：`tools/bench.py --all` 在同一进程内依次跑启动、任务、CLI 与并发，
  初筛时 `task-direct` / `task-pm` 出现过表观回归。拆成独立进程、基线与分支交替执行后，
  两者分别改善 23.1% 与 14.0%，与审计路径修复的方向一致。
- **亚微秒场景**：`task-cancel`（0.0004 → 0.0005ms）与 `parse missing-field`
  （0.0009 → 0.0010ms）在 5 轮 repeat=300 下回到 0.0%；这些值已接近计时器分辨率，
  不作为回归依据。
- **微基准**：5 轮 repeat=50 的最大真实正差异为 `to-dict roles=8` 的 +7.3%，
  `snapshot-publish warm/1000` 为 +6.3%、`cold/1000` 为 +3.5%，均低于 10%。
- **workspace 尾部**：5 轮 repeat=50 曾出现 `launch-workspace roles=1` 的 p95 表观
  +11.6%，但中位仅 +2.0%；扩到 9 轮 repeat=100 后中位为 -14.6%、p95all 为 -47.7%。
  代码未修改 workspace 路径，判定为 worktree 创建与共享容器负载造成的尾部抖动。
- **launch 尾部**：9 轮 × 200 下 roles=1/3/8 的 p95all 分别为 +6.9% / -6.1% / +6.3%，
  均低于 10%；5 轮 × 50 时 roles=8 的 p95 表观 +12.4%，扩大样本后回落。

## 5. 验证证据

```text
$ .venv/bin/python -m pytest -q
542 passed, 4 skipped in 55.02s

$ .venv/bin/python -m ruff check .
All checks passed!

$ .venv/bin/python -m ruff format --check .
228 files already formatted

$ .venv/bin/python -m mypy
Success: no issues found in 43 source files

$ .venv/bin/python tools/check_trace.py
功能点 83 个，其中 MVP 49 个；已有测试覆盖的 MVP：49/49

$ .venv/bin/python tools/check_version.py
version: 1.1.0
sources: pyproject.toml, src/platoon/__init__.py, CHANGELOG.md

$ .venv/bin/python tools/check_docs.py --verify-count
文档一致性通过：14 个子命令，测试计数 542 passed / 4 skipped

$ .venv/bin/python -m build
Successfully built platoon-1.1.0.tar.gz and platoon-1.1.0-py3-none-any.whl
```

新增回归：

- `tests/unit/test_membership.py::test_unchanged_audit_sidecar_is_not_reread`：验证 sidecar
  指纹未变化时不会再读取审计文件。
- 既有 `test_audit_sidecar_is_visible_across_registries`、并发追加 seq 唯一性与成员/邀请
  持久化用例继续通过，覆盖跨 registry 可见性与并发写入。

## 6. 兼容性

- 对外 API、CLI 子命令、JSON 字段与错误码不变；审计仍追加到
  `<record-dir>/members.audit.jsonl`。
- 写入路径仍使用跨进程文件锁与原子替换；只有高频只读路径不再获取文件锁。
- `audit_log()` 仍会在查询前刷新审计 sidecar，保持跨进程可见性。
- 文档同步：新增 `docs/benchmarks.md` 第 8 节、本验收记录与 CHANGELOG「改进」条目；
  README、USER-GUIDE、ROADMAP 的任务计数更新为 `542 passed, 4 skipped`。
- 只推送 `p54-bench-refresh`，不修改也不推送 `main`。
