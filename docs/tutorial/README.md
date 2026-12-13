# Platoon 教程

面向第一次使用 Platoon 的用户，按「装好 → 跑通第一个任务 → 走完验收闭环 → 成员与审批 →
回放与对比」逐步推进。每篇都能单独执行，建议按顺序阅读。

1. [安装与自检](01-install.md)：准备 Python 3.11+、创建虚拟环境、可编辑安装、确认 CLI 可用。
2. [跑通第一个任务](02-first-task.md)：用一个最小组织下发目标，观察任务从接收到交付。
3. [走完验收闭环](03-acceptance-loop.md)：上级委派、下级交付、打回重做、验收通过、交回人类，并回放验证。
4. [成员、邀请与人工审批](04-members-and-approval.md)：邀请接受、改角色、查审计，以及打回超限后
   在交互式 shell 用 `approvals` / `takeover` 接管；组织由 `platoon serve` 托管时，改用顶层
   `platoon approvals` / `platoon takeover` 连接运行中的服务。
5. [回放与对比](05-replay-and-compare.md)：原样回放确认一致，再换脚本或组织声明观察差异。

遇到问题先看 [FAQ](FAQ.md)；需要完整字段与命令说明时，回到 [用户指南](../USER-GUIDE.md)。

## 约定

- 所有命令都在 **Platoon 仓库根目录** 执行。
- 教程不调用真实大模型，也不需要 API key；示例使用确定性的 `scripted` 模型。
- 教程生成的录制默认写到 `recordings/`，可用 `./scripts/clean.sh` 清理。
- 成员与审批命令要共用同一个 `--record-dir`，否则会看到不同的成员状态。
