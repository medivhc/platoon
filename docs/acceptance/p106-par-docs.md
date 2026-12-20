# P106-par · CLI 参考与验收矩阵刷新（`p101-par-docs`）

- 分支：`p101-par-docs`（基于 `origin/main@b911059` 新建，rebase 到最新 `origin/main`，独立 worktree，不直接修改 `main`）
- 日期：2026-12-20
- 类型：CLI/UX 文档刷新、自动生成参考文档、验收矩阵与文档一致性测试
- 相关工具：`tools/cli_reference.py`、`tools/acceptance_matrix.py`、`tools/check_docs.py`
- 相关测试：`tests/tools/test_cli_reference.py`、`tests/tools/test_acceptance_matrix.py`

## 1. 问题

文档线累计到 P98 之后暴露出两类结构性漂移，靠人工逐篇核对无法长期守住：

1. **CLI 选项没有单一事实来源**。README 的命令表只列子命令与少量关键参数，用户指南
   按场景散落着选项说明，`--help` 又是第三份。三者都靠手写，新增或改名一个选项时
   没有检查能发现漏改，只能等用户踩到「参数不存在」。
2. **验收记录只增不减且没有入口**。`docs/acceptance/` 已有 137 篇记录（本轮新增本篇后为 141 篇，含 main 新增的 p105-par-soak 记录），其中 61 篇
   没有被 README 链接、44 篇在 README 与 ROADMAP 里都找不到；新记录写完后是否登记
   全凭记性，验收矩阵实际上不存在。

本轮不新增产品行为，只把这两类文档变成「可从代码/记录生成 + 可校验」的产物。

## 2. 变更

### 2.1 `tools/cli_reference.py` + `docs/CLI-REFERENCE.md`

- 从 `platoon.cli._build_parser()` 读取全部子命令、位置参数、选项、可选值、默认值与
  帮助文本，从 `platoon.errors.ERROR_CATALOG` 读取退出码分布，渲染成
  `docs/CLI-REFERENCE.md`；当前为 **17 个子命令、76 个子命令级选项**。
- `--write` 重新生成，`--check` 逐行比对并在漂移时报出**首个不一致行号**，提示重新生成。
- 表格单元格统一压成单行并转义 `|`，避免帮助文本里的管道符破坏 Markdown 表格。
- 退出码表列出 `0 / 1 / 2 / 3 / 130` 及各自登记的错误码数量，数字直接来自错误码目录，
  新增错误码后表会自动变。

### 2.2 `tools/acceptance_matrix.py` + `docs/acceptance/INDEX.md`

- 扫描 `docs/acceptance/*.md`（跳过 `INDEX.md` 自身），从每篇头部元信息块解析标题、
  分支、基线 commit、日期、类型，生成按文件名排序的验收矩阵。
- 字段解析限制在文件前 24 行的头部块内，避免命中正文里同名的表格行；分支与日期在
  一行里混排多个字段时只取分支名/ISO 日期本身。
- 历史记录缺日期或分支是既成事实，矩阵显示 `—` 而不报错；只对「缺一级标题」
  「矩阵与记录不一致」「矩阵缺失」判失败。
- 当前覆盖 **141 篇记录**（含本篇），其中 **116 篇**带日期字段。

### 2.3 接入检查

- `scripts/check.sh`、`scripts/check.ps1` 与 `.github/workflows/ci.yml` 增加
  `python tools/cli_reference.py --check` 与 `python tools/acceptance_matrix.py --check`，
  与既有 `check_docs.py --verify-count`、`check_cli_examples.py` 并列。

## 3. 测试

新增两个测试模块，共 20 条用例，全部真实执行工具函数，不写死期望输出：

| 模块 | 用例数 | 覆盖 |
| --- | ---: | --- |
| `tests/tools/test_cli_reference.py` | 9 | 仓库文档与解析器一致、每个子命令与选项都在文档中出现、可选值/默认值渲染、退出码来自错误码目录、漂移报行号、缺失文件、`--write` 往返、`--check` 失败路径、单元格转义 |
| `tests/tools/test_acceptance_matrix.py` | 11 | 头部字段解析、正文同名表格不干扰、排序、跳过 `INDEX.md`、矩阵缺失/过期、`--write` 往返、`--check` 失败路径、空目录、真实仓库矩阵一致且覆盖全部记录 |

## 4. 验证

```bash
PYTHONPATH=src python -m pytest tests/tools -q          # 35 passed
PYTHONPATH=src python tools/cli_reference.py --check    # CLI 参考校验通过：17 个子命令
PYTHONPATH=src python tools/acceptance_matrix.py --check  # 验收矩阵校验通过：141 篇记录
ruff check . && ruff format --check . && mypy            # 全绿
```

全量 pytest 结果见第 5 节（本文件在分支上生成，计数以实际运行为准）。

## 5. 全量回归

在 `p101-par-docs` 分支上独占运行全量 `pytest -q`（`PYTHONPATH=src`）：

```text
897 passed, 6 skipped in 142.49s (0:02:22)   # rebase 到 origin/main@df10d65 后复跑，EXIT=0
```

收集数 903（`--collect-only`），相对 main 基线 883 增加 20 条，正好是两个新测试模块的用例数；
跳过项与基线一致（Windows 专用脚本、无 pwsh 的语法解析、tracekit 未启用的观测点、
`platoon.api` 已存在的自检）。

文档中的当前基线计数（README、CHANGELOG、USER-GUIDE、ROADMAP、PLATFORMS）已同步为
`897 passed, 6 skipped`，`python tools/check_docs.py --verify-count` 通过。

### 5.1 观察到的既有不稳定用例（本轮未改）

全量运行在本机高负载窗口（`/proc/loadavg` 长时间 40+，同机另有并行构建）中出现过 3 次
`tests/bench/test_bench_thresholds.py::test_hot_path_median_stays_within_budget
[pipeline-recorder-export[messages=200]]` 失败：该场景中位从空闲时的 4.4–4.5ms 涨到
119–907ms，超过 25ms 阈值。单独重跑同一用例在同一窗口内也会间歇失败，负载回落后
4/4 次稳定在 4.4–4.5ms 并通过。

这是既有性能阈值用例对宿主负载敏感，与本次文档改动无关；本轮不调整阈值、不改基准
代码（放宽阈值等于弱化断言），只在验收记录里留证，供后续性能线决定是否给该场景加
重试或提高采样数。

## 6. 非目标

- 不改变任何 CLI 行为、参数名、默认值、错误码、退出码或 HTTP 语义。
- 不改写既有验收记录的编号与内容，只新增矩阵与本文。
- 不把历史记录缺失的日期/分支补写成推测值。
