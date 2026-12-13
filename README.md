
# Platoon

把 L4 智驾中间件的工程方法引入多 agent 协作，让一群 agent 像一家靠谱的公司一样工作：分工明确、协作灵活、越做越好，出了问题有人兜底。

> 状态：**1.0.0 已发布**。当前分支 MVP 49 个功能点全部实现；CLI 提供校验、运行、录制、确定性回放与回放对比；
> 发布包包含一键安装、安装后 smoke、单命令脚本、示例回放、版本一致性检查与干净环境安装验证，
> 以及请求限流、崩溃自动恢复、滚动升级与回滚工具；多成员组织提供 owner/admin/member 权限矩阵、
> token 邀请、成员移除/角色变更与可查询审计日志。

> 仓库按 spec-driven TDD 推进，当前 `410 passed, 4 skipped`，MVP 功能点覆盖 `49/49`。

## 5 分钟快速上手

需要 Python 3.11+。先确认 `python3 --version`；如果系统自带的 `python3` 更旧，`install.sh`
会自动尝试 `python3.13` / `python3.12` / `python3.11`，也可以用 `--python` 或
`PLATOON_PYTHON` 显式指定。在仓库根目录执行：

```bash
./install.sh          # 创建 .venv、安装包、验证入口并跑 init → turn → task → replay smoke
# ./install.sh --reuse  # 复用已安装的 .venv，跳过 pip；离线或重复运行更快
# 默认 python3 低于 3.11 且版本化命令不在 PATH 时，改用：
# ./install.sh --python python3.12
# PLATOON_PYTHON=python3.12 ./install.sh
source .venv/bin/activate
./scripts/demo.sh
```

Windows 10/11 使用 PowerShell 等价入口：

```powershell
.\install.ps1
. .\.venv\Scripts\Activate.ps1
.\scripts\demo.ps1
```

Android/Termux（arm64）安装、路径差异与端口限制见 [跨平台支持](docs/PLATFORMS.md)。

`install.sh` 会在临时目录校验组织声明、scripted 回合、根任务交付和确定性回放；`demo.sh` 会用一个
PM + dev + qa 的示例组织跑完「人类下发目标 → 委派 → 交付 → 验收 → 交回人类」，导出录制后立即做
确定性回放。预期根任务 `t1` 为 `succeeded`，回放输出 `verified: true`。

只想手动安装时也可以执行 `python3 -m venv .venv`、`python -m pip install --upgrade pip`、
`python -m pip install -e ".[dev]"`。完整安装选项见 [发布工程](docs/RELEASE.md)。

其他单命令：

```bash
./scripts/launch.sh                         # 启动示例组织，进入交互式 shell
./scripts/launch.sh examples/demo/org.yaml --script examples/demo/turns.yaml
./scripts/clean.sh                          # 清理录制、构建产物与缓存，保留 .venv
```

完整步骤、取消任务、错误路径与检查清单见 [5 分钟快速上手](docs/QUICKSTART.md)。

## HTTP / webhook 与用量明细

除了交互式 CLI，W18 提供进程内 HTTP 渠道，外部系统可以直接触发任务：

```bash
# 默认只监听 127.0.0.1；--port 0 由系统分配端口
PLATOON_API_TOKEN=secret platoon serve examples/demo/org.yaml \
  --script examples/demo/turns.yaml --port 8080 --json

# 终端 2：除 /health 外，所有请求都带同一个令牌
curl -s localhost:8080/health
curl -s -X POST localhost:8080/tasks \
  -H "Authorization: Bearer secret" \
  -H 'Content-Type: application/json' \
  -d '{"goal":"交付登录功能","acceptance":"可以登录","to":"pm"}'
curl -s -H "Authorization: Bearer secret" localhost:8080/tasks/t1
curl -s -H "Authorization: Bearer secret" localhost:8080/usage
```

- `POST /tasks` 与 `POST /webhook` 等价：提交 `goal`、`acceptance`、`to`，返回 `202` 与任务快照。
- `GET /tasks/<id>` 查询任务；`GET /usage[?agent=pm]` 返回预算与用量明细；`GET /health` 无需鉴权。
- 设置 `--token` 或 `PLATOON_API_TOKEN` 后，除 `/health` 外的接口要求
  `Authorization: Bearer <token>` 或 `X-Platoon-Token`。两者都不设置时本地不鉴权；
  不要写成 `--token "$PLATOON_API_TOKEN"` 而变量为空，那会启用空令牌鉴权并让请求返回 `401`。
- 非法请求、未知角色、未知任务与限流分别返回稳定错误码
  `invalid_request`、`unknown_agent`、`unknown_task`、`rate_limited`。
- `org.usage()` 与 CLI `usage [agent]` 增加 `remaining`、`model_calls`、`model_cost`、`spend`、
  `utilization`；原有 `org.budget()` / CLI `budget` 的 `{used, limit}` 形状保持兼容。

## 1.0 发布与验收

下面的构建与端到端验收命令需要开发依赖（`build`、`pytest` 等）。先执行
`./install.sh --dev`，或在已激活的 venv 里补装：

```bash
./install.sh --dev                # 可编辑安装 + pytest / ruff / mypy / build
# 或：python -m pip install -e ".[dev]"
```

```bash
python tools/check_version.py     # 版本一致性：pyproject / __version__ / CHANGELOG
scripts/release-drill.sh --quick                  # Shell 入口：vet → test → 发布检查单
scripts/release-drill.sh --report /tmp/opencode/p31-release-drill.md
                                                    # 完整演练：再加构建/打包、安装与端到端验收
                                                    # 检查单附产物 SHA-256 与外部发布动作
python scripts/rehearse_release.py --profile quick  # Python 入口：版本、追溯、lint、类型、测试
python scripts/rehearse_release.py --report /tmp/opencode/w80-release-drill.md
python -m build                   # 生成 sdist 与 wheel
python scripts/verify_release.py  # 全新 venv 安装 wheel 并跑通 run → replay
python scripts/e2e_release.py     # 一键验收并更新 docs/acceptance/p11-release-e2e.md
python scripts/rolling_upgrade.py status --root /srv/platoon --json  # 升级/回滚状态
```

发布流程、版本升级步骤与检查清单见 [发布工程](docs/RELEASE.md) 与
[v1.0 GA 发布检查清单](docs/release-checklist.md)；对外发布说明见
[v1.0.0 release notes](docs/release-notes/v1.0.0.md)；滚动升级用法见
[滚动升级与回滚](docs/ROLLING-UPGRADE.md)。

## 文档

- [跨平台支持](docs/PLATFORMS.md)：Windows/PowerShell、Android/Termux、路径/shell/信号差异与 CI 矩阵
- [跨平台冒烟（2026-12）](docs/cross-platform.md)：Linux / Termux arm64 实测，Windows/macOS 覆盖边界与复现命令
- [新手教程](docs/tutorial/README.md)：安装 → 首个任务 → 验收闭环三篇，附 [FAQ](docs/tutorial/FAQ.md)
- [5 分钟快速上手](docs/QUICKSTART.md)：安装、单命令 demo、回放、取消与清理
- [tracekit 接入与埋点](docs/TRACING.md)：开启 NDJSON 事件、pipeline/派工/收工/验收事件与查询命令
- [变更日志](CHANGELOG.md)：1.0.0 的对外变更、发布与已知边界
- [v1.0.0 发布说明](docs/release-notes/v1.0.0.md)：亮点、一键安装、smoke、升级与已知边界
- [W17 v1.0.0 发布验收](docs/acceptance/w17-release.md)：tag、构建、安装、smoke 与质量门槛证据
- [W18 真实干净环境安装](docs/acceptance/w18-install-real.md)：全新 venv、安装 smoke、HTTP 渠道与用量明细
- [W53 CLI 功能点契约](docs/acceptance/w53-cli.md)：校验、运行、查询、人工操作、录制回放与退出码证据
- [P15 发布检查单复验](docs/acceptance/p15-release-audit.md)：三 Python 版本、构建、干净安装与安装后 smoke 证据
- [P18 发布审计](docs/acceptance/p18-release-audit.md)：新基线安装 → CLI → 回放链路、README 可执行性与遗留 TODO 清点
- [P25 发布候选审计](docs/release-audit.md)：版本/入口、构建安装、发布清单与文档计数复验
- [P27 用户旅程 e2e](docs/acceptance/p27-user-journey.md)：安装 → 创建组织 → 下发 → 审批/返工 → 回放
- [P29 基准与文档一致性](docs/acceptance/p29-bench-docs.md)：分层基准复跑、测试计数对齐与组织角色 CLI 用户旅程
- [P30 文档站迭代](docs/acceptance/p30-docsite.md)：用户指南「组织角色与权限」章节、CLI 旅程同步与计数对齐
- [性能基准](docs/benchmarks.md)：启动/任务延迟、spec / 决策 / pipeline 分层基准与回归观察
- [发布工程](docs/RELEASE.md)：版本校验、构建、一键安装、安装后 smoke 与一键验收
- [P14 P3 阶段二错误恢复补强](docs/acceptance/p14-p3-loop.md)：录制版本/必需字段校验、错误注入与修复后回放证据
- [P11 发布端到端验收](docs/acceptance/p11-release-e2e.md)：录制 → 回放 → 错误恢复的当前证据
- [P11 多 Python 矩阵](docs/acceptance/p11-python-matrix.md)：3.11 / 3.12 / 3.13 测试结果
- [P9 发布启动包验收](docs/acceptance/p9-launch-pack.md)：单命令脚本、示例回放与用户路径验收结果
- [产品愿景](docs/VISION.md)：问题、核心洞察、目标用户、路线图、已定决策
- [开源协议对比](docs/license-comparison.md)：Apache-2.0 / MIT / BSD-3 / MPL-2.0 / GPL-3.0 的适用性、双许可与附加条款评估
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

命令行最快闭环（使用仓库自带的 tutorial 示例）：

```bash
platoon run examples/tutorial/hello-org.yaml --script examples/tutorial/hello-turns.yaml \
  --submit "写一份 hello.txt" --acceptance "文件内容为 hello" --to dev \
  --wait 5 --export run.json
platoon replay run.json       # 不调用模型，确定性回放并校验结果
platoon compare run.json --org examples/tutorial/hello-org.yaml   # 显式指定 org 重跑同一录制，输出差异
```

## 技术选型（首版）

- 语言：Python
- 通信层：Zenoh

## 协议

Platoon 采用 [Apache-2.0](LICENSE)。你可以闭源修改、再分发和商业使用；分发时请保留
`LICENSE`（以及仓库提供的 `NOTICE`），并标注修改过的文件。协议选择理由、双许可与
附加条款评估见 [开源协议对比](docs/license-comparison.md)。
