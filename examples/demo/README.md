# Demo 组织

[`docs/QUICKSTART.md`](../../docs/QUICKSTART.md) 使用的 5 分钟示例，不需要真实模型或工作区。

- `org.yaml`：一个 PM 带开发（dev）与测试（qa）两条工作流。
- `turns.yaml`：scripted 模型的预排回合，PM 先委派、收到交付后验收、最后把结果交回人类。
- `run.json`：一次真实运行导出的录制，可直接用 `platoon replay` 回放，不需要先跑组织。
- `team-org.yaml`：带 owner / admin / member 人类成员的示例组织，用于 `members` / `invite` / `audit` 等命令。

从仓库根目录运行：

```bash
./scripts/demo.sh
# 等价于：
platoon run examples/demo/org.yaml \
  --script examples/demo/turns.yaml \
  --record-dir recordings/demo \
  --submit "交付登录功能" --acceptance "可以登录" --to pm \
  --wait 10 --wait-state succeeded --export recordings/demo/run.json --json
platoon replay recordings/demo/run.json --task t1
```

预期根任务 `t1` 为 `succeeded`，`children` 为 `["t2", "t3"]`，两个子任务分别交付
`login.py` 与 `report.html`。

也可以直接回放仓库里随发布包提供的录制：

```bash
platoon replay examples/demo/run.json --task t1
```
