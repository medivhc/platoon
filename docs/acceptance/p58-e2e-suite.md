# Platoon 统一 e2e 验收套件报告

- 时间：2026-12-13T23:04:38+00:00 → 2026-12-13T23:04:55+00:00
- 配置：`--profile full`
- 分支：`p-next-accept` @ `c551559`
- 工作树：干净
- 环境：Python 3.13.5；Linux-5.15.0-139-generic-x86_64-with-glibc2.31；20 逻辑核
- 结论：**通过**（4 通过 / 0 失败 / 0 超时 / 0 错误 / 0 跳过 / 0 计划）

## 套件结果

| # | 套件 | 状态 | 耗时 s | 退出码 | 覆盖 |
| --- | --- | --- | ---: | ---: | --- |
| 1 | journey · 完整用户旅程 | 通过 | 11.7 | 0 | 阶段 5/5；t1=succeeded；result={"artifact": "hello-v2"}；replay verified=true |
| 2 | smoke · 源码 smoke | 通过 | 0.3 | 0 | 阶段 4/4；t1=succeeded；result={"artifact": "release-1"}；replay verified=true |
| 3 | members · 成员流验收 | 通过 | 2.9 | 0 | 阶段 8/8 |
| 4 | release · 发布端到端验收 | 通过 | 1.4 | 0 | 检查 15/15 |

## 明细

### journey · 完整用户旅程

- 说明：安装 → 创建组织 → 下发 → 审批/返工 → 回放
- 状态：通过
- 覆盖：阶段 5/5；t1=succeeded；result={"artifact": "hello-v2"}；replay verified=true
- 子报告：`journey.md`（临时目录，运行后清理）
- 命令：`/home/appen/repos/platoon/.venv/bin/python /home/appen/cl-lab/cl-w07/work/platoon-p-next-accept/scripts/journey_e2e.py --python /home/appen/repos/platoon/.venv/bin/python --report /tmp/platoon-e2e-suite-kd0v4vz2/journey.md --json`

### smoke · 源码 smoke

- 说明：init → turn → task → replay
- 状态：通过
- 覆盖：阶段 4/4；t1=succeeded；result={"artifact": "release-1"}；replay verified=true
- 子报告：`smoke.md`（临时目录，运行后清理）
- 命令：`/home/appen/repos/platoon/.venv/bin/python /home/appen/cl-lab/cl-w07/work/platoon-p-next-accept/scripts/smoke_e2e.py --source --report /tmp/platoon-e2e-suite-kd0v4vz2/smoke.md --json`

### members · 成员流验收

- 说明：邀请 → 接受页 → 角色/审计 → 分页筛选 → 过期/撤销
- 状态：通过
- 覆盖：阶段 8/8
- 子报告：`members.md`（临时目录，运行后清理）
- 命令：`/home/appen/repos/platoon/.venv/bin/python /home/appen/cl-lab/cl-w07/work/platoon-p-next-accept/scripts/members_e2e.py --source --report /tmp/platoon-e2e-suite-kd0v4vz2/members.md --json`

### release · 发布端到端验收

- 说明：录制 → 回放 → 错误路径 → 运行期故障恢复
- 状态：通过
- 覆盖：检查 15/15
- 子报告：`release.md`（临时目录，运行后清理）
- 命令：`/home/appen/repos/platoon/.venv/bin/python /home/appen/cl-lab/cl-w07/work/platoon-p-next-accept/scripts/e2e_release.py --report /tmp/platoon-e2e-suite-kd0v4vz2/release.md --json`

## 复现

```bash
make e2e                 # 完整套件（journey + smoke + members + release）
make e2e-quick           # 快速套件（smoke + members）
python scripts/e2e_suite.py --profile full --json
python scripts/e2e_suite.py --only smoke,members --report /tmp/e2e.md
```
