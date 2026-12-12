# P31 Shell 一键发布演练验收

- 分支：`p31-release-drill`（基线 `origin/main@3bf1625`，含 P29 / W-80 续作 / P30 文档站）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.13.5；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。新增 `scripts/release-drill.sh`，一条命令完成 vet → test → build/打包 →
  安装/冒烟 → 发布检查单；完整演练 11/11 通过，全量测试 `327 passed, 4 skipped`。

## 1. 背景

Issue #47（W-80）已经把发布门槛收敛为 `scripts/rehearse_release.py`，但入口仍是 Python 命令，
发布检查单需要额外传 `--report`。P31 增加一个 POSIX shell 入口，让发布节点用一条命令完成
“vet + test + 构建/打包 + 输出检查单”，并在报告末尾追加产物哈希与仍需人工执行的外部动作。

实现刻意不复制发布步骤：`scripts/release-drill.sh` 只负责参数、解释器解析、调用
`rehearse_release.py` 和追加检查单，步骤顺序仍由 Python 编排器单点维护。

## 2. 新增文件

| 文件 | 作用 |
| --- | --- |
| `scripts/release-drill.sh` | 一键 shell 入口：profiles、筛选、解释器选择、Markdown 检查单与产物哈希 |
| `tests/release/test_release_drill_script.py` | 5 条守护：可执行/帮助、dry-run、检查单、JSON 输出、未知步骤 |
| `docs/acceptance/p31-release-drill.md` | 本验收记录 |

## 3. 命令与选项

```bash
# 完整演练（默认 full）：vet + test + build/打包 + wheel 安装 + smoke + e2e
scripts/release-drill.sh

# 快速门槛：版本、追溯、lint、格式、类型、全量测试
scripts/release-drill.sh --quick

# 只跑指定步骤，并写出检查单
scripts/release-drill.sh --only version,trace --report /tmp/opencode/drill.md

# 只看计划
scripts/release-drill.sh --dry-run
```

支持的选项：`--profile quick|standard|full`、`--quick` / `--standard` / `--full`、
`--only`、`--skip`、`--python`、`--report`、`--json`、`--dry-run` / `--list`、`--fail-fast`、
`--timeout`。默认检查单写入仓库根目录的 `release-drill.md`；脚本不会自动提交该文件。

检查单在 Python 报告后追加：

- 演练退出码与步骤表位置；
- 当前分支、提交、工作树是否干净、Python 版本；
- `dist/` 下 sdist / wheel 的数量与 SHA-256；
- 仍需人工执行的外部动作：合入 `main`、版本号 / release notes、tag、PyPI、GitHub Release、
  真实模型人见证。

## 4. 守护测试

```text
$ PLATOON_PENDING=xfail .venv/bin/python -m pytest -q tests/release/test_release_drill_script.py
5 passed in 0.97s
```

覆盖：

1. 脚本可执行、`bash -n` 通过、`--help` 列出 build / test / report / profile；
2. `--dry-run` 只打印计划，不生成默认检查单；
3. `--only version` 生成包含步骤表、检查单与外部动作的 Markdown；
4. `--json` 时 stdout 仍是可解析 JSON，进度与提示写 stderr；
5. 未知步骤返回 2，且不生成检查单。

## 5. 全量测试

```text
$ PLATOON_PENDING=xfail .venv/bin/python -m pytest -q
327 passed, 4 skipped in 38.32s
```

4 个跳过项仍为 3 条 Windows/PowerShell 专用用例和 1 条既有 harness 自检。新增 5 条
shell 入口守护已包含在总数中。

## 6. 完整发布演练

```text
$ scripts/release-drill.sh --profile full --report /tmp/opencode/p31-release-drill.md
```

结果：退出码 0，11/11 通过。

| # | 步骤 | 状态 | 耗时 s | 退出码 |
| --- | --- | --- | ---: | ---: |
| 1 | version · 版本一致性 | 通过 | 0.0 | 0 |
| 2 | trace · 可追溯性 | 通过 | 0.0 | 0 |
| 3 | lint · Lint | 通过 | 0.0 | 0 |
| 4 | format · 格式 | 通过 | 0.0 | 0 |
| 5 | types · 类型检查 | 通过 | 0.1 | 0 |
| 6 | tests · 全量测试 | 通过 | 34.8 | 0 |
| 7 | build · 构建产物 | 通过 | 3.0 | 0 |
| 8 | wheel · 干净 venv 安装 | 通过 | 7.8 | 0 |
| 9 | smoke · 源码 smoke | 通过 | 0.3 | 0 |
| 10 | install · 一键安装 smoke | 通过 | 4.4 | 0 |
| 11 | e2e · 端到端发布验收 | 通过 | 0.8 | 0 |

检查单中的产物：

```text
platoon-1.0.0-py3-none-any.whl
  sha256 97a33c43d59320c754654c8afa0cc3fa2d5ab2e8c6773752af820adcdd7782eb
platoon-1.0.0.tar.gz
  sha256 7f69c0dd96016098e04102cbbebb851914c5baf69d2fc3c92f541d13514fc0a6
```

## 7. 与 issue #47 的关系

- #47 的目标“把发布清单收敛成一条可重复、可存档的演练命令”已由 W-80 的
  `scripts/rehearse_release.py` 完成。
- P31 补的是同一能力的 shell 入口和检查单产物：发布节点不需要记住 Python 参数，也不需要手工
  拼接产物哈希与外部动作。
- 合并后建议在 #47 下记录本分支证据，并保留“Windows PowerShell 等价入口”和“真实外部发布
  动作”为剩余项。

## 8. 复现

```bash
# 守护测试
PLATOON_PENDING=xfail .venv/bin/python -m pytest -q tests/release/test_release_drill_script.py

# 全量测试
PLATOON_PENDING=xfail .venv/bin/python -m pytest -q

# 完整演练与检查单
scripts/release-drill.sh --profile full --report /tmp/opencode/p31-release-drill.md

# 只看计划
scripts/release-drill.sh --dry-run
```
