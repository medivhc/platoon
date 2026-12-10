
# Platoon

把 L4 智驾中间件的工程方法引入多 agent 协作，让一群 agent 像一家靠谱的公司一样工作：分工明确、协作灵活、越做越好，出了问题有人兜底。

> 状态：设计定稿（docs/DESIGN.md），骨架实现中（W-02）。仓库按 spec-driven TDD 推进，63 个 MVP 用例已有 xfail 骨架。

## 文档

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

## 技术选型（首版）

- 语言：Python
- 通信层：Zenoh
