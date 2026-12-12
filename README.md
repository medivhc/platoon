
# Platoon

把 L4 智驾中间件的工程方法引入多 agent 协作，让一群 agent 像一家靠谱的公司一样工作：分工明确、协作灵活、越做越好，出了问题有人兜底。

> 状态：MVP 已实现并通过全部验收用例；阶段二完成 CLI 回放、录制回放端到端校验与运行期错误恢复；
> 阶段三完成回放对比，可在不同配置/模型下重跑同一份录制并输出差异；阶段四补上发布脚本、
> 示例回放与用户视角验收。
> 仓库按 spec-driven TDD 推进，当前 `130 passed, 1 skipped`，MVP 功能点覆盖 `32/32`。

## 5 分钟快速上手

需要 Python 3.11+。在仓库根目录执行：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
./scripts/demo.sh
```

`demo.sh` 会用一个 PM + dev + qa 的示例组织跑完「人类下发目标 → 委派 → 交付 → 验收 → 交回
人类」，导出录制后立即做确定性回放。预期根任务 `t1` 为 `succeeded`，回放输出
`verified: true`。

其他单命令：

```bash
./scripts/launch.sh                         # 启动示例组织，进入交互式 shell
./scripts/launch.sh examples/demo/org.yaml --script examples/demo/turns.yaml
./scripts/clean.sh                          # 清理录制、构建产物与缓存，保留 .venv
```

完整步骤、取消任务、错误路径与检查清单见 [5 分钟快速上手](docs/QUICKSTART.md)。

## 文档

- [5 分钟快速上手](docs/QUICKSTART.md)：安装、单命令 demo、回放、取消与清理
- [tracekit 接入与埋点](docs/TRACING.md)：开启 NDJSON 事件、pipeline/派工/验收事件与查询命令
- [P9 发布启动包验收](docs/acceptance/p9-launch-pack.md)：单命令脚本、示例回放与用户路径验收结果
- [产品愿景](docs/VISION.md)：问题、核心洞察、目标用户、路线图、已定决策
- [功能文档](FEATURES.md)：按模块列出的全部功能点（只描述外部行为，不涉及实现），每个功能点有稳定 ID，并标注 MVP / V2 / 后续
- [内部设计](docs/DESIGN.md)：模块划分、调度、任务状态机、监督、录制回放、工作区与 agent 循环（W-01 定稿）
- [e2e 测试约定](tests/e2e/README.md)：测试边界、目录结构、写用例的规则
- [AGENTS.md](AGENTS.md)：开发方法论与协作约定（agent 和人都适用）
- [协调者手册](docs/coordinator/README.md)：多节点并行开发时的调度、协议与问题处理

## 开发方式

本项目按 spec-driven TDD 推进：功能文档 → 端到端测试框架 → 功能点拆分 → 自然语言用例 → 具体测试用例 → 严格 TDD 实现。

```bash
pip install -e ".[dev]"
pre-commit install
pytest                        # 跑全部测试
python tools/check_trace.py   # 检查每个 MVP 功能点是否已有测试覆盖
```

命令行最快闭环：

```bash
platoon run org.yaml --script demo-turns.yaml \
  --submit "交付登录功能" --acceptance "可以登录" --to pm \
  --wait 5 --export run.json
platoon replay run.json       # 不调用模型，确定性回放并校验结果
platoon compare run.json --org candidate.yaml   # 换配置重跑同一录制，输出差异
```

## 技术选型（首版）

- 语言：Python
- 通信层：Zenoh
