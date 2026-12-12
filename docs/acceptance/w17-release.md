# W17 v1.0.0 发布验收

> 验收日期：2026-12-12
> 发布分支：`w17-release`（基于 `origin/main@35e8beb`，不修改 `main`）
> 发布标签：`v1.0.0`
> 发布说明：[`docs/release-notes/v1.0.0.md`](../release-notes/v1.0.0.md)
> 结论：**通过**。源码包、wheel、一键安装、安装后 smoke 与端到端验收均在本分支真实执行。

## 1. 发布物

| 项目 | 结果 |
| --- | --- |
| 版本 | `1.0.0`，`pyproject.toml` / `platoon.__version__` / `CHANGELOG.md` 三处一致 |
| 分支 | `w17-release` |
| 标签 | annotated tag `v1.0.0` |
| 变更日志 | [`CHANGELOG.md`](../../CHANGELOG.md)，精炼并链接 release notes |
| 发布说明 | [`docs/release-notes/v1.0.0.md`](../release-notes/v1.0.0.md) |
| 一键安装 | [`install.sh`](../../install.sh) |
| 安装后 smoke | [`scripts/smoke_e2e.py`](../../scripts/smoke_e2e.py) |
| sdist | `dist/platoon-1.0.0.tar.gz`（约 496 KB） |
| wheel | `dist/platoon-1.0.0-py3-none-any.whl`（约 70 KB） |

## 2. 质量门槛

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 2.1 | 全量测试（3.11） | `uv run --extra dev -p 3.11 pytest tests/ -q` | `155 passed, 1 skipped` | 通过 |
| 2.2 | 全量测试（3.12） | `uv run --extra dev -p 3.12 pytest tests/ -q` | `155 passed, 1 skipped` | 通过 |
| 2.3 | 全量测试（3.13） | `uv run --extra dev -p 3.13 pytest tests/ -q` | `155 passed, 1 skipped` | 通过 |
| 2.4 | Lint | `ruff check .` | `All checks passed!` | 通过 |
| 2.5 | 格式 | `ruff format --check .` | `133 files already formatted` | 通过 |
| 2.6 | 类型检查 | `mypy` | `Success: no issues found in 35 source files` | 通过 |
| 2.7 | 可追溯性 | `python tools/check_trace.py` | `MVP 35/35`（67 个功能点） | 通过 |
| 2.8 | 版本一致性 | `python tools/check_version.py` | `version: 1.0.0` | 通过 |

唯一跳过项是 `tests/harness_selftest` 中“`platoon.api` 尚不存在”的自检，属于预期跳过，不是失败。

## 3. 构建与干净安装

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 3.1 | 构建 sdist / wheel | `python -m build` | `platoon-1.0.0.tar.gz`、`platoon-1.0.0-py3-none-any.whl` | 通过 |
| 3.2 | wheel 在全新 venv 安装 | `python scripts/verify_release.py` | 5/5 检查通过 | 通过 |
| 3.3 | 控制台入口 | `platoon --version` | `platoon 1.0.0` | 通过 |
| 3.4 | 模块入口 | `python -m platoon --version` | `platoon 1.0.0` | 通过 |
| 3.5 | 安装后示例闭环 | `verify_release.py` 内 `run → export → replay` | `t1=succeeded`，回放 `verified=true` | 通过 |
| 3.6 | wheel 一键安装 + smoke | `./install.sh --wheel dist/platoon-1.0.0-py3-none-any.whl` | 入口 2/2、smoke 4/4 通过 | 通过 |

## 4. 一键安装与安装后 smoke

在全新 venv 中执行：

```bash
./install.sh \
  --venv /tmp/opencode/platoon-w17-venv-final \
  --report docs/acceptance/w17-install-smoke.md \
  --json
```

结果：`4/4` 通过。

| 阶段 | 验证内容 | 结果 |
| --- | --- | --- |
| `init` | 组织声明可校验；`platoon` 与 `python -m platoon` 入口可用 | 通过 |
| `turn` | pm / dev / qa 的 10 个 scripted 回合执行，导出录制 | 通过 |
| `task` | 根任务 `t1` 成功，`children=[t2, t3]`，`result={"artifact": "release-1"}` | 通过 |
| `replay` | `verified=true`，单任务过滤只输出 `t1` | 通过 |

完整报告见 [`w17-install-smoke.md`](w17-install-smoke.md)。

## 5. 端到端发布验收

```bash
python scripts/e2e_release.py --report /tmp/opencode/w17-e2e.md --json
```

结果：`{"ok": true, "total": 10, "passed": 10, "failed": 0}`。

覆盖示例组织校验、运行与导出、确定性回放、单任务过滤、随包录制回放、同配置对比、缺失声明 /
损坏录制 / 分叉录制的稳定错误码，以及运行期模型故障恢复。历史 P11 报告仍保留在
[`p11-release-e2e.md`](p11-release-e2e.md)。

## 6. 发布动作

- [x] 从 `origin/main` 创建 `w17-release`
- [x] 统一版本 `1.0.0` 并精炼 `CHANGELOG.md`
- [x] 新增 `docs/release-notes/v1.0.0.md`
- [x] 新增一键安装脚本 `install.sh`
- [x] 新增安装后 smoke `scripts/smoke_e2e.py`（`init → turn → task → replay`）
- [x] 构建 sdist / wheel 并在干净 venv 验证
- [x] 3.11 / 3.12 / 3.13 全量测试通过
- [x] lint / 格式 / 类型 / 可追溯性 / 版本一致性通过
- [x] 端到端发布验收 10/10
- [x] 创建 annotated tag `v1.0.0`
- [x] 推送 `w17-release` 与 tag

由协调者执行：

- [ ] 在 `main` 合入 `w17-release` 并确认 CI 绿
- [ ] 上传 PyPI
- [ ] 创建 GitHub Release 页面并附本文件、release notes 与安装 smoke 报告

## 7. 已知边界

- 仓库内置 scripted 模型；真实云模型适配器需要按 `LLMProvider` 接口自行实现并管理密钥。
- 通信层仍是进程内实现，Zenoh 替换不在 1.0 范围。
- 滚动升级脚本管理文件系统部署目录；Kubernetes 等平台应使用平台自身的滚动发布能力。
- 回放承诺纯组织行为；工作区/工具外部副作用的回放仍待设计。
