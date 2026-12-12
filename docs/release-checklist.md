# Platoon v1.0 GA 发布检查清单

> 验收日期：2026-12-12
> 验收分支：`p12-ga-hardening`（基于 `p11-release-e2e`，不修改 `main`）
> 验收环境：Linux 5.15，Python 3.12.11（另测 3.11.13 / 3.13.5），`pip install -e ".[dev]"`
> 结论：**通过**。本清单中的命令均在本分支真实执行，结果如下。
>
> 后续 W17 发布分支在本清单基础上补充了一键安装、安装后 `init → turn → task → replay` smoke 与
> `v1.0.0` tag，最新证据见 [`docs/acceptance/w17-release.md`](acceptance/w17-release.md)；本清单
> 保留 p12 GA 时点的测试数量。
>
> W18 后重建：`p12-ga-hardening` 已从包含 p12 合入的 `main@b70c64f` 重建；F-SUP-006（限流）、
> F-SUP-007（崩溃恢复）、F-REL-001（滚动升级/回滚）均已随 `35e8beb` 落地。重建只修复发布守护测试
> 对开发机残留旧 `platoon` 的依赖；`PLATOON_PENDING=xfail pytest tests/` 结果为
> `155 passed, 1 skipped`。安装后 smoke 仍不传 `--source`，仓库测试使用 `--source`。

## 1. 质量门槛

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 1.1 | 全量测试（3.12） | `pytest` | `148 passed, 1 skipped` | 通过 |
| 1.2 | 全量测试（3.11） | `uv run -p 3.11 pytest` 等价环境 | `148 passed, 1 skipped` | 通过 |
| 1.3 | 全量测试（3.13） | `uv run -p 3.13 pytest` 等价环境 | `148 passed, 1 skipped` | 通过 |
| 1.4 | Lint | `ruff check src tests scripts tools` | `All checks passed!` | 通过 |
| 1.5 | 格式 | `ruff format --check src tests scripts tools` | `73 files already formatted` | 通过 |
| 1.6 | 类型检查 | `mypy` | `Success: no issues found in 34 source files` | 通过 |
| 1.7 | 可追溯性 | `python tools/check_trace.py` | `MVP 35/35`（67 个功能点） | 通过 |
| 1.8 | 版本一致性 | `python tools/check_version.py` | `version: 1.0.0`，三处来源一致 | 通过 |

唯一跳过项是 `tests/harness_selftest` 中“`platoon.api` 尚不存在”的自检，属于预期跳过，不是失败。

## 2. 构建与干净安装

| # | 检查项 | 命令 | 实际结果 | 结论 |
| --- | --- | --- | --- | --- |
| 2.1 | 构建 sdist 与 wheel | `python -m build` | `platoon-1.0.0.tar.gz`、`platoon-1.0.0-py3-none-any.whl` | 通过 |
| 2.2 | wheel 在全新 venv 安装 | `python scripts/verify_release.py` | 5/5 检查通过 | 通过 |
| 2.3 | 控制台入口 | `platoon --version` | `platoon 1.0.0` | 通过 |
| 2.4 | 模块入口 | `python -m platoon --version` | `platoon 1.0.0` | 通过 |
| 2.5 | 安装后跑通示例闭环 | `verify_release.py` 内 `run → export → replay` | `t1=succeeded`，回放 `verified=true` | 通过 |

产物摘要：

```text
dist/platoon-1.0.0-py3-none-any.whl   58,332 bytes
dist/platoon-1.0.0.tar.gz            475,442 bytes
```

## 3. GA 加固验收

### 3.1 请求限流（F-SUP-006）

| 检查项 | 结果 |
| --- | --- |
| 窗口内允许的请求正常创建任务 | 通过 |
| 超过阈值的请求返回 `rate_limited` | 通过 |
| 被限流请求不创建任务、不影响已有任务 | 通过 |
| `rate_limit.max_requests` 非法时启动报 `invalid_org_spec` | 通过 |
| 回放不受限流影响（回放器不创建限流器） | 通过 |

命令：

```bash
pytest tests/e2e/test_ga.py -q -k F_SUP_006
```

### 3.2 崩溃自动恢复（F-SUP-007）

| 检查项 | 结果 |
| --- | --- |
| agent 单轮未处理异常被捕获 | 通过 |
| 当前任务以 `agent_crashed` 失败 | 通过 |
| 重启钩子把 agent 拉回待命 | 通过 |
| 监督者记录 `agent_crashed` 与 `agent_restarted` 事件 | 通过 |
| 崩溃后继续提交任务可正常完成 | 通过 |
| 调度线程对未预期异常做兜底捕获并记录 `scheduler_panic` | 通过 |

命令：

```bash
pytest tests/e2e/test_ga.py -q -k F_SUP_007
```

### 3.3 滚动升级与回滚（F-REL-001）

| 检查项 | 结果 |
| --- | --- |
| 多节点逐个升级并保留 `previous` | 通过 |
| 新版本健康检查失败时不切换该节点 | 通过 |
| 后续节点失败时自动回滚已经切换的节点 | 通过 |
| 手动回滚交换 `current` / `previous` | 通过 |
| 回滚后执行健康检查 | 通过 |

命令：

```bash
pytest tests/release/test_rolling_upgrade.py -q
python scripts/rolling_upgrade.py status --root <部署目录> --json
```

GA 加固相关用例合计：`5 passed`。

## 4. 端到端发布验收

```bash
python scripts/e2e_release.py --report /tmp/opencode/p12-e2e.md --json
```

结果：`{"ok": true, "total": 10, "passed": 10, "failed": 0}`。

覆盖：示例组织校验、运行与导出、确定性回放、单任务过滤、随包录制回放、同配置对比、
缺失声明/损坏录制/分叉录制的稳定错误码、运行期模型故障恢复。

## 5. 文档与发布物

| # | 检查项 | 位置 | 结论 |
| --- | --- | --- | --- |
| 5.1 | 版本与变更记录一致 | `pyproject.toml`、`src/platoon/__init__.py`、`CHANGELOG.md` | 通过 |
| 5.2 | 发布工程说明 | [`docs/RELEASE.md`](RELEASE.md) | 已更新 |
| 5.3 | 滚动升级说明 | [`docs/ROLLING-UPGRADE.md`](ROLLING-UPGRADE.md) | 已新增 |
| 5.4 | 用户指南与 README 的测试数、功能点数 | `README.md`、[`docs/USER-GUIDE.md`](USER-GUIDE.md) | 已同步 |
| 5.5 | 功能文档新增 GA 功能点 | [`FEATURES.md`](../FEATURES.md) F-SUP-006/007、F-REL-001 | 已更新 |
| 5.6 | sdist 包含脚本、文档、测试 | `MANIFEST.in` + `python -m build` 产物 | 通过 |

## 6. 发布签核

本分支内可完成项：

- [x] 3.11 / 3.12 / 3.13 全量测试通过
- [x] lint、格式、类型检查通过
- [x] `check_trace.py` 覆盖 `35/35`
- [x] `check_version.py` 三处版本一致
- [x] sdist / wheel 构建成功
- [x] 全新 venv 安装 wheel 并跑通 `run → replay`
- [x] 一键发布验收 10/10
- [x] 限流、崩溃恢复、滚动升级与回滚用例通过
- [x] README、用户指南、变更日志、发布工程与功能文档同步

由协调者/负责人执行的外部发布动作：

- [ ] 在 `main` 合入本分支并确认 CI 绿
- [ ] 打 `v1.0.0` tag
- [ ] 上传 PyPI
- [ ] 创建 GitHub Release 并附本清单与验收报告

## 7. 已知边界（不阻塞 GA）

- 仓库内置 scripted 模型；真实云模型适配器由使用者按 `LLMProvider` 接口实现并管理密钥。
- 通信层仍是进程内实现，Zenoh 替换不在本版本范围。
- 滚动升级脚本管理文件系统部署目录；容器编排平台（Kubernetes 等）应使用平台自身的滚动
  发布能力，本脚本可作为健康检查与回滚验证的参考实现。
- 回放承诺纯组织行为；工作区/工具副作用的回放仍待设计。
