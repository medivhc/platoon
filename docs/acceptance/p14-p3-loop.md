# P14 验收清单：P3 阶段二产品闭环与错误恢复补强

本清单验收 issue #39（P3 阶段二：完成产品闭环）在 P14 派工下的复验与补强。

- 分支：`p14-p3-loop`
- 基线：`main@330e812`
- 验收日期：2026-12-12
- 环境：Linux x86_64、Python 3.13.7、20 核；`pyyaml 6.x`
- 结论：阶段二的 CLI 回放、录制回放端到端与文档收口已在 `main` 落地；本分支补齐
  录制读取的错误恢复边界（版本、必需列表、元素字段）和“损坏 → 修复 → 重新回放”的恢复路径。

## 1. 审计结论

issue #39 的四个工作包在基线 `main` 上已有实现和测试：

| 工作包 | 基线状态 | 本分支动作 |
| --- | --- | --- |
| P3-A CLI 回放闭环 | `platoon replay <recording> [--json] [--task]` 已可用 | 复验 run → export → replay |
| P3-B 回放保真与一致性 | `after_seq` 注入、任务事件与人类操作比对、取消/接管/发布/停止回放已覆盖 | 复验既有用例 |
| P3-C 运行期错误恢复 | 模型故障、启动前参数校验、`Ctrl-C` 导出已覆盖 | 补强录制读取错误恢复与修复后重放 |
| P3-D 文档与验收收口 | `FEATURES.md`、场景、用户指南、阶段二验收已同步 | 补充 P14 错误矩阵并同步文档 |

P8 代码审查留下的录制读取风险项中，P8-06（缺少 `version` 被静默接受）和 P8-07
（`messages` 元素、`model_calls.observation/turn` 类型未校验）在本分支修复；P8-05
（文件不存在）保持既有 `cli_error` 语义并在文档中写明。

## 2. 本次变更

| 文件 | 变更 |
| --- | --- |
| `src/platoon/recorder.py` | `version` 缺失即拒绝；`messages` / `task_events` / `model_calls` 为必需列表；校验消息字段、模型调用字段类型、人类操作 `after_seq` 非递减；`human_actions` 缺失视为空 |
| `tests/e2e/test_rec.py` | 新增损坏 JSON、版本缺失/不支持、必需列表缺失、元素字段损坏、缺失 `human_actions`、修复后重放用例 |
| `tests/cli/test_cli.py` | 新增 CLI 版本不支持、必需列表缺失、损坏后修复重放用例 |
| `FEATURES.md` | 补充录制结构与错误恢复的外部行为 |
| `docs/DESIGN.md` | 补充录制读取的完整校验规则 |
| `docs/USER-GUIDE.md` | 补充 API/CLI 的录制校验与错误码说明 |
| `docs/QUICKSTART.md` | 补充版本/缺字段错误路径与修复后重放 |
| `docs/specs/stage2-scenarios.md` | 新增 F-REC-002-m ～ q 场景 |
| `docs/tutorial/FAQ.md` | 更新 `invalid_recording` 的适用范围 |
| `CHANGELOG.md` | 增加 Unreleased 修复与文档条目 |
| `docs/retro/p8-org-recorder-replay-review.md` | 记录 P8-05/06/07 的后续处理 |

## 3. 质量门槛

| 门槛 | 命令 | 结果 |
| --- | --- | --- |
| 全量测试 | `PLATOON_PENDING=xfail pytest tests/ -q` | `178 passed, 1 skipped` |
| P3 相关测试 | `pytest tests/e2e/test_rec.py tests/cli/test_cli.py tests/acceptance/test_user_journey.py -q` | `58 passed` |
| Lint | `ruff check .` | `All checks passed!` |
| 格式 | `ruff format --check .` | `135 files already formatted` |
| 类型 | `mypy` | `Success: no issues found in 35 source files` |
| 可追溯性 | `python tools/check_trace.py` | `MVP 35/35` |
| 版本一致 | `python tools/check_version.py` | `version: 1.0.0` |
| 构建 | `python -m build` | sdist + wheel 成功 |
| 安装后 smoke（源码模式） | `python scripts/smoke_e2e.py --source --json` | `ok: true`，`init → turn → task → replay` 4/4 |
| Shell 语法 | `bash -n install.sh scripts/*.sh` | 通过 |

## 4. CLI 端到端闭环

```bash
OUT=${TMPDIR:-/tmp}/platoon-p14-acceptance
mkdir -p "$OUT"

platoon run examples/demo/org.yaml --script examples/demo/turns.yaml \
  --record-dir "$OUT" \
  --submit "交付登录功能" --acceptance "可以登录" --to pm \
  --wait 10 --wait-state succeeded \
  --export "$OUT/run.json" --json
# 退出码 0；t1 succeeded，children = ["t2", "t3"]，result = {"artifact": "release-1"}

platoon replay "$OUT/run.json" --json
# 退出码 0；org = demo；verified = true；model_calls = 10；t1/t2/t3 均为 succeeded
```

回放输出摘要：

```json
{
  "org": "demo",
  "verified": true,
  "model_calls": 10,
  "tasks": {
    "t1": {"state": "succeeded", "result": {"artifact": "release-1"}, "children": ["t2", "t3"]},
    "t2": {"state": "succeeded", "result": {"artifact": "login.py"}},
    "t3": {"state": "succeeded", "result": {"artifact": "report.html"}}
  }
}
```

## 5. 错误注入与恢复矩阵

以下命令均基于同一份 `run.json`。损坏文件通过复制后修改字段生成，原录制不被修改。

| # | 注入 | 命令 | 期望 | 实际 |
| --- | --- | --- | --- | --- |
| 1 | 版本不支持（`version=999`） | `platoon replay bad-version.json` | 退出码 2，`invalid_recording`，指出版本 | `invalid_recording: 录制文件非法：不支持的录制版本：999（期望 1）` |
| 2 | 缺少必需列表（删除 `task_events`） | `platoon replay missing-list.json` | 退出码 2，`invalid_recording`，指出列表 | `invalid_recording: 录制文件非法：缺少必需列表 task_events` |
| 3 | 损坏 JSON | `platoon replay corrupt.json` | 退出码 2，`invalid_recording`，无 traceback | `invalid_recording: 录制文件非法：不是合法 JSON：...` |
| 4 | 修复同一文件后重放 | 恢复原始内容后 `platoon replay original.json --json` | 退出码 0，`verified: true` | 通过，任务状态与原始运行一致 |

e2e/CLI 自动化覆盖：

- `tests/e2e/test_rec.py::test_F_REC_002_m_replay_rejects_a_corrupt_json_file`
- `tests/e2e/test_rec.py::test_F_REC_002_n_replay_rejects_an_unsupported_recording_version`
- `tests/e2e/test_rec.py::test_F_REC_002_o_replay_rejects_a_recording_without_required_lists`
- `tests/e2e/test_rec.py::test_F_REC_002_p_replay_rejects_malformed_recording_elements`
- `tests/e2e/test_rec.py::test_F_REC_002_q_replay_recovers_after_a_corrupt_recording_is_repaired`
- `tests/e2e/test_rec.py::test_F_REC_002_r_replay_allows_a_recording_without_human_actions`
- `tests/cli/test_cli.py::test_replay_command_reports_an_unsupported_version`
- `tests/cli/test_cli.py::test_replay_command_reports_a_missing_required_list`
- `tests/cli/test_cli.py::test_replay_command_recovers_after_the_recording_is_repaired`

## 6. 错误码与降级约定

| 情况 | 错误码 / 退出码 | 行为 |
| --- | --- | --- |
| 文件不存在 / 不可读 | `cli_error` / `1` | 本地 IO 错误，提示路径；不启动回放 |
| 不是合法 JSON | `invalid_recording` / `2` | 指出 JSON 解析位置；不输出 traceback |
| `version` 缺失、类型错误、未来版本 | `invalid_recording` / `2` | 不把缺失版本静默当作当前版本 |
| 缺少 `messages` / `task_events` / `model_calls` | `invalid_recording` / `2` | 指出缺少的列表 |
| 消息或模型调用元素字段类型错误 | `invalid_recording` / `2` | 指出列表与元素下标，避免降级成 `replay_diverged` |
| `human_actions` 缺失 | 正常回放 | 视为没有人类操作 |
| 人类操作字段/动作非法 | `invalid_recording` / `2` | 指出第几项、哪个字段 |
| `after_seq` 越过录制终点 | `replay_diverged` / `2` | 立即报告，不等待超时 |
| 修复损坏文件后重放 | `0` | 同一进程外重新执行即可，不需要清理状态 |

## 7. 文档收口检查

- [x] `FEATURES.md` 的 `F-REC-002` 描述版本、必需列表、元素字段与错误码
- [x] `docs/DESIGN.md` 第 15.1 节列出完整录制校验规则
- [x] `docs/USER-GUIDE.md` 的 API、CLI 与错误码表同步
- [x] `docs/QUICKSTART.md` 的错误路径说明同步
- [x] `docs/specs/stage2-scenarios.md` 增加 F-REC-002-m ～ q
- [x] `docs/tutorial/FAQ.md` 更新 `invalid_recording` 范围
- [x] `CHANGELOG.md` 增加 Unreleased 条目
- [x] P8 审查记录标记 P8-06/P8-07 已处理、P8-05 语义保持

## 8. 结论

P3 阶段二的用户闭环在 `main` 上可复现；P14 补强后，损坏录制、缺字段、版本不匹配都能在回放前
以稳定错误码拒绝并指出位置，修复同一文件后可直接重新回放。全量测试、构建、lint、类型检查、
可追溯性、版本一致性与安装后 smoke 全部通过。
