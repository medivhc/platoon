# P11 发布端到端验收报告

> 生成时间：2026-12-12 09:38:42 CST
> 分支 / 提交：`p11-release-e2e` / `4a96667`
> 环境：Python 3.13.5，Linux 5.15.0-139-generic
> 命令：`python scripts/e2e_release.py`
> 结论：**通过**（10/10）

## 检查明细

| # | 工作包 | 检查 | 期望 | 实际 | 结果 |
| --- | --- | --- | --- | --- | --- |
| 1 | 准备 | 示例组织声明可校验 | 退出码 0，输出 org: demo | org: demo；roles: pm/dev/qa | 通过 |
| 2 | 录制 | 运行示例组织并导出录制 | t1 succeeded，result.artifact=release-1，children=[t2, t3] | t1=succeeded；children=[t2, t3]；artifact=release-1 | 通过 |
| 3 | 回放 | 确定性回放并校验一致性 | verified=true，t1 succeeded | verified=true；model_calls=10；t1=succeeded | 通过 |
| 4 | 回放 | 单任务回放过滤 | 只输出 t1 | tasks=[t1] | 通过 |
| 5 | 回放 | 回放随包示例录制 | verified=true | verified=true；随包录制无需先运行组织 | 通过 |
| 6 | 回放 | 同配置回放对比无差异 | changed=false | changed=false | 通过 |
| 7 | 错误恢复 | 缺失组织声明返回稳定错误 | 退出码 2，invalid_org_spec，无 traceback | 退出码 2；invalid_org_spec；无 traceback | 通过 |
| 8 | 错误恢复 | 损坏录制返回稳定错误 | 退出码 2，invalid_recording，无 traceback | 退出码 2；invalid_recording；无 traceback | 通过 |
| 9 | 错误恢复 | 分叉录制定位到 task_events | 退出码 2，replay_diverged | 退出码 2；replay_diverged；task_events | 通过 |
| 10 | 运行期恢复 | 模型运行期故障不拖垮组织 | 目标用例通过 | 1 passed | 通过 |

## 汇总

- 检查项：10
- 通过：10
- 失败：0
- 耗时：0.6s

多 Python 版本证据见 [`p11-python-matrix.md`](p11-python-matrix.md)。
