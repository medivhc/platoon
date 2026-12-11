# W-73 测试基础设施加固报告

日期：2026-12-10　节点：N05

## 结论

- 全套用例连续运行 20 次后，发现 **1 个确定的夹具缺陷**，命中率 100%：
  `workspace` 夹具用 `git init -b main` 建仓，而当前环境 git 2.25.1 不支持 `-b`
  （git 2.28 才加入），导致 5 个 F-AGENT-004/005/006 用例在 setup 阶段报错。
- 这不是时序或非确定性实现导致的抖动，而是环境兼容性缺陷；同一环境 20/20 次复现。
- 已修复夹具，并按协调手册 P-04 把统一等待上限从 5 秒放宽到 10 秒；
  同时让等待工具容忍「资源尚未可见」的启动竞态。
- 修复后 20/20 次运行全部为 `14 passed, 63 xfailed, 0 error`，每个用例的结果 20/20 次一致。
- 未修改任何用例的预期或断言，未修改 `OrgHandle` / `PlatoonAPI` 契约。

## 环境与方法

- Python 3.13.7，pytest 9.2.0，git 2.25.1，Linux。
- 以 CI 的方式运行：`PLATOON_PENDING=xfail`，即 `platoon.api` 未实现导致的失败记为 xfail。
- 每次运行输出 JUnit XML，再按 `classname::name` 统计每个用例的 passed / xfailed / error / failed。
- 基线命令：

  ```bash
  for i in $(seq 1 20); do
    PLATOON_PENDING=xfail python -m pytest -q -p no:cacheprovider \
      --junitxml=/tmp/w73/run-$i.xml
  done
  ```

## 基线结果（修复前，20 次）

每次汇总一致：

```text
11 passed, 58 xfailed, 5 errors
```

| 用例 | 结果 | 频率 |
| --- | --- | --- |
| `test_F_AGENT_004_a_agent_reads_and_writes_inside_the_workspace` | error（setup） | 20/20 |
| `test_F_AGENT_004_b_escaping_the_workspace_is_blocked` | error（setup） | 20/20 |
| `test_F_AGENT_005_a_working_copies_do_not_overwrite_each_other` | error（setup） | 20/20 |
| `test_F_AGENT_005_b_delivered_change_merges_back_into_the_workspace` | error（setup） | 20/20 |
| `test_F_AGENT_006_a_running_tests_reports_the_outcome` | error（setup） | 20/20 |

根部错误：

```text
subprocess.CalledProcessError: Command '['git', 'init', '-q', '-b', 'main']'
returned non-zero exit status 129.
```

## 原因分析

### 已确认：夹具依赖过新的 git 参数

`tests/e2e/conftest.py` 的 `workspace` 夹具直接用 `git init -q -b main` 指定初始分支。
该参数在 git 2.28 才出现；环境中是 git 2.25.1，命令直接退出 129。
因为异常发生在 fixture setup，且不是 `platoon.api` 未实现，
`PLATOON_PENDING=xfail` 不会把它记为 xfail，于是表现为真实 error。

### 排除：等待超时与断言时序

- 58 个 e2e 用例在 `api` / `launch` 夹具阶段就因 `platoon.api` 不存在而 xfail，
  用例主体（等待、断言）尚未执行，因此当前仓库无法暴露功能层面的时序抖动。
- 测试代码中没有固定 `sleep`；时间相关等待统一走 `wait_until` / `stays`（`grep` 核查）。
- 另外 5 个 `workspace` 依赖用例在 setup 即失败，尚未进入等待逻辑。
- 目前没有证据表明测试基础设施自身存在时序抖动；修复后逐用例统计确认 20/20 稳定。

## 修复内容

1. **工作区夹具兼容旧 git**
   - 新增 `tests/e2e/harness/workspace.py`，集中建仓逻辑；
   - 改为 `git init -q` 后用 `git symbolic-ref HEAD refs/heads/main` 指定 `main`，
     不依赖 git 2.28+ 的 `-b`；
   - `conftest.py` 的 `workspace` 夹具调用该构建器，`WORKSPACE_TEST` 保持可由
     `tests.e2e.conftest` 导入。
2. **统一等待上限**
   - `wait_until` 与 `OrgHarness.wait_*` 的默认 `timeout` 从 5 秒改为 10 秒，
     显式传入的 `timeout` 仍然优先（协调手册 P-04）。
   - 超时信息增加轮询次数，并避免最后一次 sleep 越过 deadline。
3. **启动竞态容忍**
   - `wait_agent` 在 agent 尚未注册时继续等待，而不是立刻 `KeyError`；
   - `wait_task` / `child` 在任务暂时不可见时继续等待；
   - 真不存在时仍会在 10 秒后以清晰的超时信息失败，不会掩盖实现问题。
4. **基础设施自检**
   - 新增工作区夹具自检：确认仓库在当前 git 上创建成功、初始分支为 `main`；
   - 新增等待工具自检：agent / task 晚一步出现时仍能等到。

## 修复后结果（20 次）

每次汇总一致，退出码均为 0：

```text
14 passed, 63 xfailed in ~0.75s
```

逐用例统计：

```text
63 个用例：xfailed 20/20
14 个用例：passed 20/20
0 个 error / failed
```

## 证据命令

```bash
ruff check . && ruff format --check .      # 通过
mypy                                      # Success: no issues found
pytest tests/harness_selftest -q          # 14 passed
PLATOON_PENDING=xfail pytest -q           # 14 passed, 63 xfailed
python tools/check_trace.py               # MVP 32/32 有测试覆盖
```

20 次循环见上；每次 JUnit XML 的逐用例结果均为 20/20 一致。

## 遗留问题

- e2e 用例主体目前全部 pending。等 `platoon.api` 落地、用例真正执行后，
  需要重新跑一轮 20 次 soak，才能观察功能层面的时序稳定性；建议把这一步
  加入实现阶段的完成标准。
- `test_F_SUP_001_a_silent_assignee_is_declared_lost` 显式传了 `timeout=3.0`，
  当前约为心跳阈值 0.5 秒的 6 倍，暂未改动；若慢速 CI 上出现超时，
  属于用例显式参数，需要用例负责人评估，而不是改断言。
- 未新增可复用的 soak 脚本；本次使用 shell 循环 + JUnit XML 统计。
  若希望 CI 定期做稳定性检测，可另开工作项增加 `tools/soak.py`。
