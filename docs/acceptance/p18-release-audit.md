# P18 发布审计（新基线）

- 分支：`p18-release-audit`（基线 `main@fff73af`，不修改 `main`）
- 日期：2026-12-12
- 环境：Linux 5.15 x86_64；uv 0.8.2；Python 3.12.11（安装 smoke）/ 3.12.16（测试与构建）
- 结论：**通过（轻验收）**。安装 → CLI → 回放全链路、README 快速上手、文档链接与遗留 TODO
  已复验；发现的问题已在本分支修复，未改动产品运行时行为。

## 1. 审计范围

1. **安装**：从仓库根目录执行 README 的 `./install.sh`，验证 venv、pip 安装、控制台/模块入口与
   安装后 `init → turn → task → replay` smoke。
2. **CLI → 回放**：`demo.sh`、随包录制回放、交互 shell 取消路径、HTTP 渠道与用量查询。
3. **文档一致性**：README / QUICKSTART / RELEASE / 教程中的命令、路径、依赖与当前行为；
   Markdown 本地链接；测试计数、功能点计数与版本号。
4. **遗留 TODO**：源码与文档中的 `TODO` / `FIXME` / `XXX` / `TBD` / 待办标记；产品能力边界。

## 2. 实际执行结果

| # | 检查 | 命令 | 结果 |
| --- | --- | --- | --- |
| 1 | 全量测试 | `uv run --extra dev -p 3.12 pytest tests/ -q` | `219 passed, 1 skipped` |
| 2 | 安装 + smoke | `PLATOON_PYTHON=python3.12 ./install.sh` | 4/4：init / turn / task / replay |
| 3 | README demo | `source .venv/bin/activate && ./scripts/demo.sh` | `t1=succeeded`，回放 `verified=true` |
| 4 | 随包录制回放 | `platoon replay examples/demo/run.json --task t1` | 退出码 0，`verified=true` |
| 5 | 取消 → 回放 | shell `submit` → `cancel t1` → `export` → `replay` | 任务 `cancelled`，`verified=true` |
| 6 | HTTP 渠道 | `platoon serve examples/demo/org.yaml ...` + curl | `/health`、`POST /tasks`、`GET /tasks/t1`、`GET /usage` 正常 |
| 7 | Lint / 格式 | `ruff check .` / `ruff format --check .` | 全绿 |
| 8 | 类型检查 | `mypy` | `Success: no issues found in 38 source files` |
| 9 | 可追溯性 | `python tools/check_trace.py` | 78 个功能点，MVP 44/44 |
| 10 | 版本一致性 | `python tools/check_version.py` | `version: 1.0.0`，三处来源一致 |
| 11 | 本地链接 | 扫描 README / docs 的 Markdown 文件链接 | 修复后 0 个失效文件链接 |
| 12 | 构建 | `python -m build` | sdist + wheel 成功 |
| 13 | 干净 venv 安装 | `python scripts/verify_release.py --json` | 5/5 检查通过 |
| 14 | 一键发布验收 | `python scripts/e2e_release.py --report /tmp/p18-e2e.md --json` | 10/10 通过 |

## 3. 发现与修复

| # | 问题 | 影响 | 修复 |
| --- | --- | --- | --- |
| 1 | `install.sh` 默认只用 `python3`；系统 `python3` 为 3.8 时，README 的 `./install.sh` 无法直接执行，且帮助未提示 `--python` / `PLATOON_PYTHON` | README 快速上手在新机器上不可复制 | 脚本在未显式指定解释器时自动尝试 `python3.13/3.12/3.11`；失败信息给出 `--python` / `PLATOON_PYTHON` 用法；README、QUICKSTART、教程与 RELEASE 同步 |
| 2 | QUICKSTART 声称 `scripts/` 会自动选择可用解释器，但 `_common.sh` 只尝试 `python3` 或 `.venv` | 文档与实际行为不一致 | `_common.sh` 增加版本化解释器探测，尊重显式 `PLATOON_PYTHON` |
| 3 | README HTTP 示例使用根目录不存在的 `org.yaml` / `turns.yaml`，且 token 在 `serve` 与 curl 中不一致 | 示例无法照抄 | 改用 `examples/demo/org.yaml`、`examples/demo/turns.yaml`，统一 `secret` token |
| 4 | README「1.0 发布与验收」直接列 `python -m build` / `scripts/e2e_release.py`，但默认 `./install.sh` 不装 `build` 与 `pytest` | 照抄会在构建或运行期验收阶段失败 | 明确先执行 `./install.sh --dev` 或补装 `.[dev]`；RELEASE 的构建节同样补充依赖说明 |
| 5 | `docs/release-checklist.md` 当前复验表仍停留在 P15 的 `207 passed` / 69 功能点 / MVP 35，低于 main 的 219 / 78 / 44 | 发布检查单与当前基线不一致 | 新增 P18 复验表并更新顶部时点；P15 / p12 表保留为历史记录 |
| 6 | `docs/acceptance/p11-python-matrix.md` 指向 `.github/workflows/ci.yml` 的相对路径少一层 | 链接 404 | 修正为 `../../.github/workflows/ci.yml` |

## 4. 遗留 TODO 清点

### 4.1 源码与文档标记

对 `src/`、`docs/`、`scripts/`、`tools/`、`tests/`、`examples/`、`README.md`、`FEATURES.md`
执行 `TODO|FIXME|XXX|TBD|待办|待补|未完成` 扫描：

- 没有遗留的可执行 `TODO` / `FIXME` 标记。
- 命中项均为占位符说明（如功能点 ID `F-XXX-000`）、`NotImplementedError` 的 CI 约定说明，
  或产品文案中的“待办”一词，不需要代码修复。

### 4.2 面向完整产品的后续工作（非本轮范围）

以下条目来自 `docs/USER-GUIDE.md` 第 10 节，属于已登记的产品边界，本轮不修改：

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 真实模型服务适配器（W-50） | 未实现 | `LLMProvider` 与决策循环已就绪，仓库不绑定云服务与密钥管理 |
| Zenoh 通信层（W-52） | 未实现 | 当前为进程内实现，替换前后 e2e 必须全绿 |
| CLI 模板生成、对话式建组织（W-53 后续） | 未实现 | 现有 CLI 行为已收口为 F-CLI-001 ～ F-CLI-009 |
| V2 / 后续功能点 | 未排期 | F-COMM-002/003、F-AGENT-002、组织进化、自动回归门禁与模型分配等 |
| 回放对比的工作区/工具副作用 | 已知边界 | 只比较纯组织行为，不重跑工作区与工具副作用 |

### 4.3 文档历史快照

`docs/release-checklist.md` 的 P12 / P15 表格、`docs/acceptance/p15-release-audit.md` 以及
`docs/acceptance/p11-*` 保留当时基线的数字，属于历史证据，不回写成当前值。

## 5. 兼容性说明

- 未修改 `src/`、`FEATURES.md` 的功能契约或任何产品运行时行为。
- `install.sh` 与 `scripts/_common.sh` 只在“未显式指定解释器且默认 `python3 < 3.11`”时新增自动
  探测；显式 `--python` / `PLATOON_PYTHON` 仍然优先。
- 输出、退出码、录制格式与 HTTP 路由未变。
- `main` 未被修改；所有改动只存在于 `p18-release-audit`。
