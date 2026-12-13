# P-iter(B) 产品验收：干净安装 → 组织 → 邀请 → 首个任务闭环（`p-next-accept`）

- 分支：`p-next-accept`（基于 `origin/main@0ad1bf8`，独立 worktree）
- 日期：2026-12-14
- 环境：Linux 5.15 x86_64，12th Gen Intel i7-12700，20 逻辑核（共享容器）；
  Python 3.13.5（CPython，`/home/appen/repos/platoon/.venv`）；
  `install.sh` 安装到全新临时 venv，安装版本 `1.2.1`
- 复用的既有验收脚本：`scripts/journey_e2e.py`、`scripts/members_e2e.py --install`、
  `scripts/smoke_e2e.py`、`scripts/e2e_release.py`（由 `scripts/e2e_suite.py --profile full`
  统一编排）
- 结论：**用户路径全部通过，未发现功能性产品缺陷。** 四个用户路径都在干净 venv 或源码树上
  真实通过；验收过程中发现 3 处 `main` 的发布门禁/文档一致性问题（测试工具合并残留、
  CHANGELOG 计数与发布说明链接、`httpapi.py` 超出模块行数上限），已在本分支修复并复跑全绿。

## 1. 验收口径

按产品的第一条真实路径走一遍，每一步都由安装后的 `platoon` 子进程或真实 HTTP 请求完成，
脚本不 import `platoon` 内部模块：

| 步骤 | 用户动作 | 复用脚本 | 通过条件 |
| --- | --- | --- | --- |
| 1 | 在干净 venv 执行 `install.sh` | `journey_e2e.py`、`members_e2e.py --install` | 安装成功，`platoon --version` 为 `1.2.1`，安装后 smoke 通过 |
| 2 | 写组织声明并 `platoon validate` | `journey_e2e.py`、`members_e2e.py` | 声明通过校验，角色与成员符合预期 |
| 3 | 签发成员邀请并在接受页加入组织 | `members_e2e.py --install` | 邀请可查、接受页可用、角色审计与边界错误码符合契约 |
| 4 | 下发首个目标并等到达成验收 | `journey_e2e.py` | 根任务 `succeeded`，审批闭环（打回 → 返工 → 验收）完整 |
| 5 | 用同一份录制确定性回放 | `journey_e2e.py`、`smoke_e2e.py` | `verified=true`，任务集合与人工动作一致 |

“首个任务闭环”包含一次真实的审批往返：PM 委派给 dev，dev 交付后被 PM 打回，dev 返工后
验收通过，最终产物落在根任务上。回放同时验证单任务过滤与“未知任务返回稳定错误码 2、
不打印 traceback”。

## 2. 干净环境安装

两条脚本各自在全新的临时 venv 中执行 `install.sh`（不复用仓库 `.venv`）：

```bash
python scripts/journey_e2e.py --json
python scripts/members_e2e.py --install --json
```

| 检查项 | 结果 |
| --- | --- |
| 安装入口 | `install.sh` 创建 venv → pip 安装 → 验证入口 → 安装后 smoke |
| 版本 | `platoon 1.2.1` |
| 安装后 smoke | 通过（`init → turn → task → replay`） |
| 安装耗时 | 约 4s（`journey` 阶段 4.15s，含 smoke） |

## 3. 组织创建与首个任务闭环

`journey` 套件 5/5 阶段通过：

| 阶段 | 结果 | 证据 |
| --- | --- | --- |
| org | 通过 | `org=journey`，roles=`pm/dev`，`org.yaml` 校验通过 |
| submit | 通过 | `t1=succeeded`，children=`['t2']`，result=`{'artifact': 'hello-v2'}` |
| approval | 通过 | `t2` 事件序列 `accepted → running → delivered → running → delivered → succeeded`，rejections=1 |
| replay | 通过 | `verified=True`，model_calls=9，messages 5/5，events 9/9；`t1`/`t2` 均 `succeeded`；未知任务退出码 2 |

用户可见的闭环：人类下发“交付 hello 功能”→ PM 委派 → dev 首版被 PM 打回 → dev 返工 →
PM 验收 → 根任务成功；回放复用同一份录制，确认结果可复现。

`smoke`（源码树）同样 4/4 通过：`version=1.2.1`、10 个 scripted 回合、根任务
`t1=succeeded`（`release-1`，children=`t2`/`t3`）、`replay verified=true`。

## 4. 成员邀请

`members` 套件 8/8 阶段通过（`--install`，全新 venv）：

| 阶段 | 结果 | 证据 |
| --- | --- | --- |
| prepare | 通过 | `org=ga-members`，5 名成员（owner/admin/member） |
| serve | 通过 | `/health` 200，`version=1.2.1` |
| invite | 通过 | dave/grace/heidi 签发成功；dave `pending`；重复邀请 `member_exists`、非法角色/ttl 退出码 2 |
| accept | 通过 | 接受页 200 `text/html` + `no-store`；表单 303 跳回页面；dave 入册为 `member`，invited_by `bob` |
| role | 通过 | dave `member → admin`；bob 越权改 carol（`denied`）；降级唯一 owner（`rejected`）均落审计 |
| paging | 通过 | CLI/HTTP 分页、按角色/显示名筛选一致；越界 offset 返回空页；非法 `limit` 400 |
| states | 通过 | 已接受 409、过期 410、已撤销 409、未知 404；页面分别显示“已过期”“已撤销” |
| stop | 通过 | 退出码 0；邀请 token 未进入日志，路径脱敏为 `/invitations/<redacted>` |

## 5. 统一 e2e 套件

```bash
python scripts/e2e_suite.py --profile full --json
```

4/4 子套件通过，报告写入 [`p58-e2e-suite.md`](p58-e2e-suite.md)：

| # | 套件 | 状态 | 耗时 s | 覆盖 |
| --- | --- | --- | ---: | --- |
| 1 | journey · 完整用户旅程 | 通过 | 11.7 | 阶段 5/5；`t1=succeeded`；`replay verified=true` |
| 2 | smoke · 源码 smoke | 通过 | 0.3 | 阶段 4/4；`t1=succeeded`；`replay verified=true` |
| 3 | members · 成员流验收 | 通过 | 2.9 | 阶段 8/8 |
| 4 | release · 发布端到端验收 | 通过 | 1.4 | 检查 15/15 |

## 6. 产品视角观察

本轮没有发现需要开缺陷的用户可见 P1/P2 问题；发现的 3 个问题都在发布门禁与文档一致性
层面（见第 8 节），不影响用户路径。三条值得保留的产品事实：

- 干净 venv 安装后立刻有可用的 `platoon`，安装脚本会把下一步指引和版本号一起打印；
  安装到首跑不需要额外配置。
- 成员邀请的失败路径对用户是可理解的：重复邀请、非法角色、非法 ttl、未知 token、
  已接受/已过期/已撤销分别给出稳定错误码与提示，邀请 token 不出现在服务日志。
- 首个任务闭环与回放是同一条证据链：录制里的任务集合、人工动作和回放结果一致，
  审批打回次数也随录制保留。

## 7. 文档与看板更新

- 新增本报告，并加入 README 的验收索引。
- 脚本自动报告按本轮基线刷新：
  [`p27-user-journey.md`](p27-user-journey.md)（5/5）、
  [`p46-members-e2e.md`](p46-members-e2e.md)（8/8）、
  [`p58-e2e-suite.md`](p58-e2e-suite.md)（4/4）。
- 当前基线测试计数统一为 `761 passed, 4 skipped`（README / USER-GUIDE / ROADMAP / CHANGELOG）。
- 本轮不改错误码契约与测试断言语义。

## 8. 验收中发现并修复的 `main` 门禁问题

`origin/main@0ad1bf8` 的合并说明写着“749 passed, 4 skipped”，但该提交上实际：

1. **测试工具合并残留**：`tests/cli/test_cli_exit_contract.py`、`test_cli_members.py` 对
   `write_spec` / `assert_no_traceback` 重复导入（ruff `F811`）；
   `tests/cli/test_http_api.py` 的 `_serve` 引用了未定义的 `record_dir`（`F821`，运行时
   `NameError`），是上一轮 `tests/support` 冲突后的再次残留。已按调用点去重并补上
   `record_dir = tmp_path / "recordings"`。
2. **CHANGELOG 与当前基线不一致**：顶部计数仍是 `739 passed`，缺少
   `release-notes/v1.2.1.md` 链接，导致 `test_check_docs` 与
   `test_release_docs_link_the_one_command_install_and_notes` 失败。已同步为 `761 passed`
   并补上发布说明链接。
3. **模块健康度守卫失败**：`p75-refactor` 新引入的 `tools/check_health.py` 上限为 1000 行，
   而 `src/platoon/httpapi.py` 已有 1037 行。已把纯函数 `_metric_label`、
   `_render_prometheus`、`_render_dashboard_page` 抽到
   `src/platoon/_http_views.py`（246 行），`httpapi.py` 降到 789 行；行为不变，
   `/metrics` 与 `/dashboard` 的 30 条契约用例全部通过。

这三项都不是本轮产品路径引入的，但会让“全量测试全绿”的门禁失真；修复后全量恢复
`761 passed, 4 skipped`。

## 9. 质量门禁

- 全量测试：`761 passed, 4 skipped`（765 collected，按目录分块执行；与 README /
  USER-GUIDE / ROADMAP / CHANGELOG 当前基线一致）。
- `tests/tools` 15 passed（含 `check_health` 仓库守卫）、`tests/bench` 40 passed、
  `tests/acceptance` 39 passed / 3 skipped。
- `ruff check`、`ruff format --check`、`mypy`、`check_docs.py --verify-count`、
  `check_trace.py`、`check_version.py`、`check_cli_examples.py`：全部通过。
