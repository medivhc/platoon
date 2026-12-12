# W17 安装后 smoke e2e

> 生成时间：2026-12-12 12:21:38 CST
> 命令：`/tmp/opencode/platoon-w17-venv-final/bin/platoon`
> 环境：Python 3.13.7，Linux 5.15.0-139-generic
> 结论：**通过**（4/4）

## 四阶段

| 阶段 | 检查 | 结果 | 详情 | 耗时 |
| --- | --- | --- | --- | --- |
| init | 组织声明、控制台入口与模块入口可用 | 通过 | version=1.0.0；org=demo；roles=pm/dev/qa | 0.11s |
| turn | 运行组织并执行 pm / dev / qa 的 scripted 回合 | 通过 | scripted 回合=10；roles=pm/dev/qa；录制=run.json | 0.07s |
| task | 根任务 t1 成功交付 release-1 | 通过 | t1=succeeded；children=['t2', 't3']；result={'artifact': 'release-1'} | 0.00s |
| replay | 确定性回放并校验单任务过滤 | 通过 | verified=true；model_calls=10；tasks=[t1] | 0.07s |

## 安装后闭环

```text
init  → 组织声明可校验，platoon / python -m platoon 入口可用
turn  → scripted 模型完成 pm / dev / qa 回合并导出录制
task  → 根任务 t1 成功，children=[t2, t3]，result={artifact: release-1}
replay→ 确定性回放 verified=true，单任务过滤只输出 t1
```

## 结果摘要

- 根任务：`{"id": "t1", "state": "succeeded", "result": {"artifact": "release-1"}, "children": ["t2", "t3"]}`
- 回放：`{"verified": true, "model_calls": 10, "tasks": ["t1"]}`

该报告由 `scripts/smoke_e2e.py` 在安装后的虚拟环境中生成，可直接作为一次安装验收证据。
