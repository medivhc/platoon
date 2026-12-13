# P51 文档计数与发布记录同步

- 分支：`p51-docs-sync`
- 基线：`origin/main@dd07662`（含 P50 发布定稿与 P50 新用户走查）
- 日期：2026-12-13
- 环境：Linux x86_64 / Python 3.13.5
- 结论：**通过**。`origin/main` 的文档检查红测已修复，测试计数统一为
  `530 passed, 4 skipped`（实际收集 `534` 个用例）；P50 走查记录被发布定稿合并覆盖的
  部分已按原文恢复。

## 1. 巡检与 p49-ga-rc 变基

巡检提示 `p49-ga-rc` 落后 `origin/main` 超过 5 个提交。核对结果：

```text
p49-ga-rc: 6f12bfc（1 个独有提交）
origin/main: dd07662（领先 9 个提交）
```

该分支内容此前已通过发布协调合并进 `origin/main`，独有提交的补丁已全部落地。执行
`git rebase origin/main` 时 5 个文件冲突（CHANGELOG、README、ROADMAP、USER-GUIDE、
tests/acceptance/README），冲突的 “theirs”（旧分支侧）全部为空或旧计数；若按字面取
“theirs” 会删除 P50 发布定稿内容并回退计数，正是巡检要防的回滚。因此冲突统一保留
`origin/main` 侧，变基后旧提交成为空提交被丢弃：

```text
p49-ga-rc == origin/main == dd07662
git push --force-with-lease origin p49-ga-rc   # 6f12bfc...dd07662 (forced update)
```

结果是该分支不再落后、也无法把旧内容合回 `main`。

## 2. 发现的文档回滚

在 `--verify-count` 下复现 `origin/main` 红测：

```text
文档一致性检查失败：
  - 测试计数不一致：528 passed / 4 skipped（docs/USER-GUIDE.md）；
    529 passed / 4 skipped（README.md, docs/USER-GUIDE.md）
  - README 计数 529 passed, 4 skipped（合计 533）与实际收集的 534 个用例不一致
FAILED tests/tools/test_check_docs.py::test_repository_docs_pass_static_checks
```

根因是最后合入的 P50 发布定稿分支基于较旧 `main`，冲突处理覆盖了先合入的 P50 走查记录：

| 文件 | 被覆盖内容 |
| --- | --- |
| `CHANGELOG.md` | P50 新用户走查条目（`p50-ux-docs`） |
| `docs/ROADMAP.md` | P50 新用户走查章节（目标、清单、执行结果） |
| `docs/USER-GUIDE.md` | 第 939 行计数由 `529` 回退为 `528` |

代码与教程输出修正本身未被回退，只有发布记录与计数受影响。

## 3. 修复

- 按 `005c11e`（P50 走查合入点）原文恢复 CHANGELOG 条目与 ROADMAP 章节，保留两条 P50
  记录（先走查、后发布定稿）。
- README、用户指南的 3 处计数统一为 `530 passed, 4 skipped`；`530 + 4 = 534` 与实际收集数
  一致。
- 新增本验收记录，并在 README 验收索引与 ROADMAP 中登记 P51。

## 4. 验证

```bash
python tools/check_docs.py --verify-count
# 文档一致性通过：14 个子命令，测试计数 530 passed / 4 skipped

python -m pytest -q
# 530 passed, 4 skipped

ruff check . && ruff format --check . && mypy
# 全绿

python tools/check_trace.py
# 功能点 83 个，其中 MVP 49 个；已有测试覆盖的 MVP：49/49

python tools/check_version.py
# version: 1.1.0

python tools/check_cli_examples.py
# CLI 示例检查通过：14 个子命令，24 条子命令示例，5 条顶层示例

python -m build
# 产出 platoon-1.1.0.tar.gz 与 platoon-1.1.0-py3-none-any.whl
```
