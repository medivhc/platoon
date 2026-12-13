# P27 用户旅程 e2e：安装 → 创建组织 → 下发 → 审批 → 回放

> 生成时间：2026-12-13 19:10:42 CST
> 分支 / 提交：`p58-ga-acceptance` / `2793cf7`
> 环境：Python 3.12.11，Linux 5.15.0-139-generic
> 命令：`python scripts/journey_e2e.py`
> 结论：**通过**（5/5）

## 旅程阶段

| 阶段 | 用户操作 | 结果 | 证据 | 耗时 |
| --- | --- | --- | --- | --- |
| install | 安装到干净 venv 并跑安装后 smoke | 通过 | platoon=platoon；版本=1.1.0；安装后 smoke=通过 | 5.61s |
| org | 创建组织声明并校验 | 通过 | org=journey；roles=pm/dev；声明=org.yaml | 0.05s |
| submit | 下发任务并等待成功交付 | 通过 | t1=succeeded；children=['t2']；result={'artifact': 'hello-v2'} | 0.06s |
| approval | PM 审批：打回、返工并验收通过 | 通过 | t2 交付→打回→返工→验收；事件序列=['accepted', 'running', 'delivered', 'running', 'delivered', 'succeeded']；rejections=1；最终产物={'artifact': 'hello-v2'} | 0.00s |
| replay | 确定性回放并核对审批结果 | 通过 | verified=True；model_calls=9；messages=5/5；events=9/9；t1/t2 均为 succeeded；t2 子集回放 rejections=1；未知任务退出码=2 | 0.20s |

## 任务闭环

```text
human
  └─ t1 交付 hello 功能（pm）
       └─ t2 实现 hello 功能（dev）
            ├─ 第一次交付 hello-v1 → PM 打回
            └─ 第二次交付 hello-v2 → PM 验收通过
  → t1 成功交付 hello-v2
```

## 关键证据

| 检查项 | 实际结果 |
| --- | --- |
| 安装版本 | `1.1.0`，安装后 smoke `True` |
| 组织声明 | `org=journey`，roles=`['pm', 'dev']` |
| t1 根任务 | `state=succeeded`，result=`{'artifact': 'hello-v2'}`，children=`['t2']` |
| t2 审批 | `state=succeeded`，rejections=`1`，result=`{'artifact': 'hello-v2'}` |
| t2 状态事件 | `['accepted', 'running', 'delivered', 'running', 'delivered', 'succeeded']` |
| 录制 | `version=1`，tasks=`2`，model_calls=`9` |
| 人类操作 | `['submit']` |
| 回放 | `verified=True`，model_calls=`9`，messages=`5`，events=`9` |
| 回放任务 | `t1=succeeded`，t2=`succeeded`，t2.rejections=`1` |
| 审批子集回放 | `tasks=['t2']`，`verified=True`，`rejections=1` |
| 未知任务回放 | 退出码 `2`，`unknown_task`，traceback=`False` |

## 复现

```bash
python scripts/journey_e2e.py --report docs/acceptance/p27-user-journey.md
```

脚本在临时目录中创建 org.yaml / turns.yaml / recordings，不会改写仓库里的示例或录制；
所有操作都通过安装后的 `platoon` 子进程完成。

本次旅程总耗时：5.9s。
