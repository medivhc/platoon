# P59 v1.2.0 正式发布定稿

- 分支：`p59-release-finalize`
- 基线：`origin/main@f188a7a`（P58 发布候选验收已合入）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.13.5；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。v1.2.0 从发布候选定稿为正式发布，版本、CHANGELOG、发布说明、
  发布检查清单与 README 安装指引一致；全量 `598 passed, 4 skipped`。

## 1. 定稿范围

1. 版本三处（`pyproject.toml`、`platoon.__version__`、CHANGELOG 最新标题）统一为 `1.2.0`。
2. CHANGELOG 将 `Unreleased` 中的 P58 候选修复归入 `[1.2.0]`，补发布说明链接与 P59 条目。
3. `docs/release-notes/v1.2.0.md` 从“发布候选（RC）”更新为“正式发布”，补 P58/P59 内容、
   最终测试计数与验收链接。
4. `docs/release-checklist.md` 刷新最近复验结论，新增 P59 第 0 节。
5. README 与用户指南状态改为“1.2.0 正式发布”，测试计数同步为 `598 passed, 4 skipped`。

## 2. 合入回归修复

定稿前全量 pytest 无法收集，定位到 `main` 上两个相互覆盖的合入结果：

| 问题 | 影响 | 修复 |
| --- | --- | --- |
| `src/platoon/httpapi.py` 使用 `ERROR_CATALOG` 生成状态映射，但 `from .errors import (...)` 丢失该符号 | 导入 `platoon.httpapi` 直接 `NameError`，`pytest` 在收集阶段中断 | 恢复 `ERROR_CATALOG` 导入，保持 P33“错误码目录是唯一来源”的契约 |
| CHANGELOG `[1.2.0]` 缺少 `release-notes/v1.2.0.md` 链接 | `tests/release/test_install_release.py` 文档一致性失败 | 在 `[1.2.0]` 标题下补“对外发布说明见 …” |

修复只恢复被合入覆盖的既有行为，不改动外部契约。

## 3. 版本与文档一致性

```text
$ PYTHONPATH=src .venv/bin/python tools/check_version.py
version: 1.2.0
sources: pyproject.toml, src/platoon/__init__.py, CHANGELOG.md

$ PYTHONPATH=src .venv/bin/python tools/check_trace.py
功能点 84 个，其中 MVP 50 个；已有测试覆盖的 MVP：50/50

$ PYTHONPATH=src .venv/bin/python tools/check_docs.py --verify-count
文档一致性通过：15 个子命令，测试计数 598 passed / 4 skipped
```

README 安装指引与 `install.sh`、`docs/RELEASE.md`、`docs/release-notes/v1.2.0.md` 对照一致：
`./install.sh` 一键创建 venv、验证 `platoon --version` 与模块入口、执行
`init → turn → task → replay` smoke；`--reuse` / `--dev` / `--venv` / `--wheel` /
`--python` / `--no-smoke` / `--report` / `--json` 选项均与发布说明一致。

## 4. 发布物

```text
$ .venv/bin/python -m build
Successfully built platoon-1.2.0.tar.gz and platoon-1.2.0-py3-none-any.whl

$ .venv/bin/python scripts/verify_artifact.py \
    --artifact dist/platoon-1.2.0.tar.gz \
    --sha256 11dcbfc937e1852b0341a5047e13a48da2477bfc543410c7afd4ce976707cbda --json
ok: true，8/8 检查通过（filename / integrity / layout / required / pkg-info /
pyproject / package / sha256），278 个文件可读

$ .venv/bin/python scripts/verify_release.py --json
ok: true，5/5 检查通过；console-entry 与 module-entry 均为 platoon 1.2.0，
安装后 run → replay 成功
```

## 5. 全量回归

```text
$ PYTHONPATH=src .venv/bin/python -m pytest tests -q
598 passed, 4 skipped in 58.99s
```

跳过项为 3 条 Windows/PowerShell 专用脚本用例与 1 条 `platoon.api` 已存在的自检，
与 v1.1.0 / v1.2.0 候选基线一致。

## 6. 外部发布动作

本分支不创建 tag、不推送 `main`、不上传 PyPI。建议协调者合入后按
[`docs/RELEASE.md`](../RELEASE.md) 创建 `v1.2.0` 标签并完成 GitHub Release。
