# P43 文档一致性巡检验收

- 分支：`p43-docs-consistency`（基线 `origin/main@18872ee`，含 P38 文档迭代、P42 CLI 契约测试与 p43-p36 回归加固）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.12.16；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。修复合并后 README 的结构与计数漂移，新增可自动执行的文档一致性检查；
  全量 `496 passed, 4 skipped`。

## 1. 巡检发现

以 `origin/main@18872ee` 为基线，对照 README、用户指南与 CLI 实现，发现三类问题：

| 问题 | 证据 | 影响 |
| --- | --- | --- |
| README 丢失“2. 首次运行”章节 | 标题直接从 `## 1. 安装` 跳到 `## 3. 核心场景`，顶部导航的 `#2-首次运行` 成为死锚点 | 新用户按导航进入时没有安装后的第一步 |
| 手动安装引导重复 | “只想手动安装时也可以执行：”连续出现两次 | 文档质量与可读性下降 |
| 测试计数漂移 | README / 用户指南写 `435 passed, 4 skipped`，P42 合并后实际为 `475 passed, 4 skipped` | 验收数字不可信 |

根因是 P38 与 P37 对 README 的并行修改在合并时发生结构冲突：P38 新增的用户旅程章节
被 P37 的精简版本覆盖，随后 P42 又增加了 40 条用例但没有同步计数。P43 变基到
`18872ee` 后，当前基线为 `490 passed, 4 skipped`；本迭代新增 6 条文档检查用例，最终为 496。

## 2. 修复

| 文件 | 改动 |
| --- | --- |
| `README.md` | 恢复“2. 首次运行”（demo、最小闭环、交互式 shell、单命令），删除重复引导，计数同步为 496 |
| `docs/USER-GUIDE.md` | 测试计数同步为 496 |
| `tools/check_docs.py` | 新增文档一致性检查工具 |
| `tests/tools/test_check_docs.py` | 6 条用例覆盖章节缺失/乱序、命令表缺行、计数不一致、死链与仓库自检 |
| `scripts/check.sh` / `scripts/check.ps1` | 本地验收追加 `check_docs.py --verify-count` |
| `.github/workflows/ci.yml` | CI 测试任务追加“文档一致性检查”步骤 |
| `CHANGELOG.md` | 记录 P43 |

## 3. `tools/check_docs.py` 检查项

| 检查 | 规则 |
| --- | --- |
| 用户旅程 | README 必须依次包含 `## 1. 安装` / `## 2. 首次运行` / `## 3. 核心场景` / `## 4. 故障排查` / `## 5. 发布与验收（维护者）` |
| 子命令覆盖 | `## CLI 命令速查` 的表格必须包含 CLI 解析器里的全部 14 个子命令 |
| 测试计数 | README 与用户指南中的 `N passed, M skipped` 必须完全一致 |
| 相对链接 | README 与用户指南里的本地链接必须指向存在的文件（忽略 URL 与页内锚点） |
| 实际计数 | `--verify-count` 运行 `pytest --collect-only -q`，要求文档合计（passed + skipped）等于实际收集数 |

工具只依赖标准库与已安装的 `platoon` 包；退出码 `0` 表示通过，`1` 表示有具体问题并逐条打印。

## 4. 验证

```bash
PLATOON_PENDING=xfail pytest tests/ -q
# 496 passed, 4 skipped in 30.04s

pytest tests/tools/test_check_docs.py -q
# 6 passed

python tools/check_docs.py --verify-count
# 文档一致性通过：14 个子命令，测试计数 496 passed / 4 skipped

ruff check .                 # All checks passed!
ruff format --check .        # 已格式化
mypy                         # Success: no issues found
python tools/check_trace.py  # 83 个功能点，MVP 49/49
python tools/check_version.py  # version: 1.0.0
```

## 5. 边界

- 文档计数是“当前仓库全量用例数”，历史 `docs/acceptance/*` 与 `docs/release-checklist.md`
  中记录的旧数字保留为当时证据，不参与一致性检查。
- 链接检查只验证文件存在，不校验 Markdown 页内锚点的渲染结果；锚点由阅读与评审保证。
- `check_docs.py` 不修改文件，只报告问题；修复仍由提交者完成。
