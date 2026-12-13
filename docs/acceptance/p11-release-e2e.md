# P11 发布端到端验收报告

> 生成时间：2026-12-13 19:10:32 CST
> 分支 / 提交：`p58-ga-acceptance` / `2793cf7`
> 环境：Python 3.12.11，Linux 5.15.0-139-generic
> 命令：`python scripts/e2e_release.py`
> 结论：**通过**（15/15）

## 检查明细

| # | 工作包 | 检查 | 期望 | 实际 | 结果 |
| --- | --- | --- | --- | --- | --- |
| 1 | 准备 | 示例组织声明可校验 | 退出码 0，输出 org: demo | org: demo；roles: pm/dev/qa | 通过 |
| 2 | 录制 | 运行示例组织并导出录制 | t1 succeeded，result.artifact=release-1，children=[t2, t3] | t1=succeeded；children=[t2, t3]；artifact=release-1 | 通过 |
| 3 | 回放 | 确定性回放并校验一致性 | verified=true，t1 succeeded | verified=true；model_calls=10；t1=succeeded | 通过 |
| 4 | 回放 | 单任务回放过滤 | 只输出 t1 | tasks=[t1] | 通过 |
| 5 | 回放 | 回放随包示例录制 | verified=true | verified=true；随包录制无需先运行组织 | 通过 |
| 6 | 回放 | 同配置回放对比无差异 | changed=false | changed=false | 通过 |
| 7 | 回放 | 重复回放结果稳定 | 两次回放的 tasks/消息/事件/人类操作完全一致 | 两次回放 tasks/messages/events/actions 一致 | 通过 |
| 8 | 错误恢复 | 缺失录制文件返回稳定错误 | 退出码 1，cli_error，无 traceback | 退出码 1；cli_error；无 traceback | 通过 |
| 9 | 错误恢复 | 结构缺失录制返回稳定错误 | 退出码 2，invalid_recording，指出缺少 messages | 退出码 2；invalid_recording；缺少 messages | 通过 |
| 10 | 错误恢复 | 空录制返回稳定错误 | 退出码 2，invalid_recording，无 traceback | 退出码 2；invalid_recording；不是合法 JSON | 通过 |
| 11 | 错误恢复 | 未知任务过滤返回稳定错误 | 退出码 2，unknown_task，无 traceback | 退出码 2；unknown_task；无 traceback | 通过 |
| 12 | 错误恢复 | 缺失组织声明返回稳定错误 | 退出码 2，invalid_org_spec，无 traceback | 退出码 2；invalid_org_spec；无 traceback | 通过 |
| 13 | 错误恢复 | 损坏录制返回稳定错误 | 退出码 2，invalid_recording，无 traceback | 退出码 2；invalid_recording；无 traceback | 通过 |
| 14 | 错误恢复 | 分叉录制定位到 task_events | 退出码 2，replay_diverged | 退出码 2；replay_diverged；task_events | 通过 |
| 15 | 运行期恢复 | 模型运行期故障不拖垮组织 | 目标用例通过 | 1 passed | 通过 |

## 汇总

- 检查项：15
- 通过：15
- 失败：0
- 耗时：1.7s

多 Python 版本证据见 [`p11-python-matrix.md`](p11-python-matrix.md)。
