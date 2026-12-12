# 教程示例

[`docs/tutorial/`](../../docs/tutorial/README.md) 使用的可直接运行示例。

- `hello-org.yaml` / `hello-turns.yaml`：只有一个 `dev` 角色的最小组织；人类直接下发，交付成功即结束。
- `rework-org.yaml` / `rework-turns.yaml`：PM 委派给 dev，dev 第一次交付被打回、重做后通过验收，
  PM 再把结果交回人类。

在仓库根目录运行：

```bash
# 第一个任务
platoon run examples/tutorial/hello-org.yaml \
  --script examples/tutorial/hello-turns.yaml \
  --record-dir recordings/tutorial-hello \
  --submit "写一份 hello.txt" --acceptance "文件内容为 hello" --to dev \
  --wait 5 --export recordings/tutorial-hello/run.json --json

# 验收闭环（含一次打回重做）
platoon run examples/tutorial/rework-org.yaml \
  --script examples/tutorial/rework-turns.yaml \
  --record-dir recordings/tutorial-rework \
  --submit "交付登录功能" --acceptance "可以登录" --to pm \
  --wait 5 --wait-state succeeded --export recordings/tutorial-rework/run.json --json
```
