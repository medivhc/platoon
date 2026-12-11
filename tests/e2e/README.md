# e2e 测试约定

## 边界

- 测试只通过 `harness.OrgHarness` 驱动系统，**不 import `platoon` 的内部模块**。
- 被测系统对外暴露的接口写在 `harness/harness.py` 的 `PlatoonAPI` / `OrgHandle` 里，这是测试与实现之间唯一的契约。
- 真实 LLM 一律用 `ScriptedModel` 代替：每个角色按顺序消费预先写好的回合，行为完全确定。
- 中间件、进程拓扑等实现细节不在测试里出现。系统内部可以起真实的通信层，测试不关心。

## 目录

```
tests/
  e2e/
    harness/            测试基础设施（组织声明构建器、脚本化模型、等待工具）
    fixtures/orgs/      示例组织声明
    conftest.py         夹具：spec / model / launch / record_dir
    test_<模块>.py      每个 FEATURES.md 模块一个文件（第 4 步写）
  harness_selftest/     基础设施自身的测试
tools/check_trace.py    检查每个 [MVP] 功能点都有测试引用
```

## 写用例的规则

1. 文件按模块命名：`test_org.py`、`test_task.py`、`test_sup.py` ……
2. 每个用例标注功能点：`@pytest.mark.feature("F-TASK-005")`，并标 `@pytest.mark.mvp` 或 `@pytest.mark.later`。
3. 用例名写行为，不写实现：`test_rejected_result_is_redone_with_reason`。
4. 时间相关阈值通过 `spec.with_supervision(...)` 压短，不在用例里 `sleep` 固定时长，统一用 `wait_*` 轮询。
5. 回放类用例通过 `api.replay()` 返回的 `OrgHandle` 查询结果，再用 `export_recording()` +
   `api.load_recording()` 校验人类操作位置；不要直接读实现内部状态。

## 运行

```bash
pip install -e ".[dev]"
pytest                          # 全部
pytest -m mvp                   # 只跑 MVP
pytest tests/harness_selftest   # 只验证基础设施
python tools/check_trace.py     # 可追溯性检查
```
