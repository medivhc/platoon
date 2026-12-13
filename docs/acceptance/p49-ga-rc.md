# P49 GA 候选回归：成员管理闭环 + README 安装路径

- 分支：`p49-ga-rc`
- 基线：`origin/main@65e82b8`（含 P45/P46/P48）
- 日期：2026-12-13
- 范围：已合入的成员管理闭环（P45/P46/P48）做发布前回归；核对 README
  “安装 → 首次运行”与实际行为；把 CHANGELOG 补齐到 P48。

## 1. 回归结果

| 项目 | 命令 | 结果 |
| --- | --- | --- |
| 全量测试（CI 同款） | `PLATOON_PENDING=xfail pytest tests -q` | `528 passed, 4 skipped` |
| 全量测试（默认） | `pytest tests -q` | `528 passed, 4 skipped` |
| 完整旅程 | `python scripts/journey_e2e.py --report /tmp/journey.md --json` | 5/5 阶段，`replay.verified=true` |
| 安装后 smoke | `python scripts/smoke_e2e.py --source --report /tmp/smoke.md --json` | 4/4 阶段 |
| 成员流验收 | `python scripts/members_e2e.py --source --report /tmp/members.md --json` | 8/8 阶段，日志已脱敏、无 token 泄露 |

成员流重点证据保持通过：接受页 `303`、`member.role` 审计 `from`/`to`、分页
`total`/`next_offset`、已接受 `409`、过期 `410`、撤销 `409`、未知 `404`。

## 2. README 安装 → 首次运行核对

按 README 的顺序逐条实测：

```bash
./install.sh --python /path/to/python3.13
source .venv/bin/activate
platoon --version          # platoon 1.0.0
./scripts/demo.sh          # t1=succeeded，verified: true
```

- `install.sh`：创建 `.venv`、引导 pip、安装包、验证控制台与模块入口，并跑
  `init → turn → task → replay` smoke，结果 4/4。安装结束时打印的 `source` 与
  `platoon --version` 命令与 README 一致。
- `./scripts/demo.sh`：根任务 `t1` 为 `succeeded`，随后对同一份录制执行回放，
  输出 `verified: true`，与 README 描述一致。
- README 中的最小闭环可直接复制执行：

  ```bash
  platoon run examples/tutorial/hello-org.yaml \
    --script examples/tutorial/hello-turns.yaml \
    --submit "写一份 hello.txt" --acceptance "文件内容为 hello" --to dev \
    --wait 5 --export run.json --json
  platoon replay run.json --json
  ```

  实测 `run` 与 `replay` 均返回 `0`，回放 `verified: true`。

### 修正：解释器选择说明

本机 `python3` 为 3.8，且 `python3.13` / `python3.12` / `python3.11` 都不在 `PATH`，
直接执行 `./install.sh` 会退出并提示需要 Python 3.11+，这是预期行为。README 原先已给出
绝对路径示例，但没有说明“版本化命令都不在 `PATH` 时会发生什么”。现在补充一句：

> 若这三个版本化命令都不在 `PATH`，`install.sh` 会直接退出并提示，此时请用 `--python`
> 传解释器绝对路径。

这样“自动尝试 → 仍找不到 → 显式指定绝对路径”的完整路径与脚本行为一致。

## 3. 发现的文档回归

`origin/main` 上 p46 分支被再次合并时，冲突解决覆盖了 P48 产品验收的记录：

- `docs/ROADMAP.md` 丢失 `P48 · 产品验收迭代` 小节；
- `CHANGELOG.md` 丢失 `产品验收迭代（P48）` 条目；
- `tests/acceptance/README.md` 丢失第 17 条“验收脚本边界”路径，计数退回十六条。

代码与测试本身仍在（`tests/acceptance/test_acceptance_script_edges.py` 与脚本的
`OSError` 处理都正常工作），丢失的是发布记录。本次已恢复上述三处，并新增 P49 回归记录。

## 4. 最终验证

```bash
PLATOON_PENDING=xfail pytest tests -q
# 528 passed, 4 skipped

pytest tests -q
# 528 passed, 4 skipped

ruff check src tests
# All checks passed!

ruff format --check src tests
# 全部已格式化

mypy
# Success: no issues found

python tools/check_trace.py
# MVP 49/49

python tools/check_version.py
# version: 1.0.0

python tools/check_docs.py --verify-count
# 测试计数 528 passed / 4 skipped
```

## 5. 边界与说明

- 只改文档与发布记录，不改变 CLI/API 契约与测试预期。
- 不修改 `main`；分支为 `p49-ga-rc`。
- 本机无法直接执行裸 `./install.sh`（系统 Python 3.8 且无版本化命令），因此安装验证使用
  `--python <abs python3.13>`；这与 README 的说明一致，也是本次补充文档的原因。
