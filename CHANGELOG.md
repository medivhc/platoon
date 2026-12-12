# 变更日志

本文件记录 Platoon 对外可见的变更。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.0] - 2026-12-12

首个稳定发布。`pip install platoon` 后提供 `platoon` 命令，支持 Python 3.11 / 3.12 / 3.13。
本版本覆盖 MVP 的全部 35 个功能点，并包含命令行、确定性回放、回放对比与发布验收工具链。

### 新增

- 组织声明加载与校验：汇报环、未定义角色、缺失字段、工具白名单、预算与工作区检查。
- 组织运行时：启动、查询 agent 与汇报树、幂等停止；确定性任务 ID。
- 任务状态机：下发、向直接下级委派、进度、交付、验收、打回、降级、人工接管与递归取消。
- 监督者：心跳失联、违规计数与暂停、打回超限、监督状态与事件。
- 共享知识与频道：单一写入者、版本号、`*` / `**` 订阅匹配。
- 预算：`spend` 与模型调用扣费，耗尽后失败任务并通知发起方。
- 工作区：每个 agent 独立 git worktree、路径越界拦截、读写文件、跑测试、交付 diff。
- 模型运行时：`LLMProvider` 接口、启动检查、JSON 决策、无效输出重试、运行期故障恢复。
- 录制：消息、任务事件、模型调用、人类操作位置；导出 JSON 并提供结构校验。
- 确定性回放：不调用模型，按录制回合与人类操作位置重建，并逐项校验一致性。
- 回放对比：同一份录制在候选组织声明或模型下重跑，输出任务、预算与调用次数差异。
- CLI：`platoon validate` / `run` / `replay` / `compare`、交互式 shell、`--submit` / `--wait` /
  `--export` / `--json`、稳定退出码与 `Ctrl-C` 收尾。
- 快速上手：`docs/QUICKSTART.md` 与 `examples/demo/`，不需要真实模型即可跑通完整闭环。
- 单命令发布脚本：`scripts/launch.sh`、`scripts/demo.sh`、`scripts/clean.sh`。
- 性能基准：`tools/bench.py` 与 `tests/bench/` 记录 spec / 决策 / pipeline 分层基线。

### GA 加固

- 外部请求限流（F-SUP-006）：组织声明可配置时间窗口内的最大变更请求数；超限请求返回
  `rate_limited`，不创建任务或调度事件，查询与回放不受影响。
- 崩溃自动恢复（F-SUP-007）：agent 单轮未处理异常被捕获，当前任务以 `agent_crashed` 失败并通知
  发起方，随后通过重启钩子恢复该 agent；调度线程继续运行，监督者记录崩溃/重启事件。
- 滚动升级与回滚（F-REL-001）：新增 `scripts/rolling_upgrade.py`，支持逐节点安装、健康检查、
  原子切换、失败自动回滚、手动回滚与状态查询。
- 新增 `docs/release-checklist.md`，记录 v1.0 GA 的构建、测试、安装、升级与回滚验收结果。

### 发布与打包

- `pyproject.toml` 统一为 `1.0.0`，补齐 README、Apache-2.0 许可证、项目链接与 Python 版本分类。
- 新增本变更日志、`MANIFEST.in` 与 `docs/RELEASE.md`；sdist 包含文档、示例、脚本、测试与发布工具。
- 新增 `tools/check_version.py`，校验 `pyproject.toml`、`platoon.__version__` 与 CHANGELOG 版本一致。
- 支持 `python -m build` 构建 sdist / wheel；`scripts/verify_release.py` 在全新 venv 安装 wheel 并跑通
  运行 → 导出 → 回放。
- 新增 `scripts/e2e_release.py` 一键验收：录制 → 回放 → 取消/错误路径 → 运行期故障恢复，并生成
  `docs/acceptance/p11-release-e2e.md`。
- 多 Python 证据：CI 矩阵与本地 3.11 / 3.12 / 3.13 全量测试结果记录在
  `docs/acceptance/p11-python-matrix.md`。

### 已知边界

- 仓库内置 scripted 模型；真实云模型适配器需要按 `LLMProvider` 接口自行实现并提供密钥管理。
- 通信层仍是进程内实现，Zenoh 替换尚未合入。
- V2 / 后续功能点（部门广播、摘要汇总、开放任务、组织进化等）不在 1.0 范围。
- 回放承诺纯组织行为；工作区/工具外部副作用的回放仍待设计。
- 1.0 只保证源码包与 wheel 可构建、可安装、可验收；PyPI 发布由协调者执行。

[1.0.0]: https://github.com/medivhc/platoon/releases/tag/v1.0.0
