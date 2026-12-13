# P50 新用户走查与 CLI 示例可执行性（并行文档迭代）

- 分支：`p50-ux-docs`
- 基线：`origin/main@78077b4`（含 P49 GA 候选回归）
- 日期：2026-12-13
- 环境：Linux x86_64；系统 `python3` 为 3.8.10，安装使用 uv 管理的 Python 3.13.5
  绝对路径（与 README 的“版本化命令不在 `PATH` 时传绝对路径”一致）
- 结论：**通过**。按新用户路径实测安装 → 首跑 → 核心场景，修正 4 处文档输出偏差；
  14 个 CLI 子命令的示例现在都有真实子进程执行守护（新增 `serve` 与 `invitations`
  覆盖）。全量测试 `529 passed, 4 skipped`。

## 1. 走查范围与口径

本轮不以单元测试代替真实命令，所有结论来自安装后的 `platoon` 子进程或
`scripts/` 下的入口：

1. 从仓库根目录执行 `./install.sh`，确认 venv、入口与安装后 smoke；
2. 跑 demo、回放随包录制，再走 tutorial 的最小任务与返工验收；
3. 走核心场景：校验、下发/等待、回放/对比、交互 shell、HTTP 渠道、取消、
   成员邀请/接受/改角色/审计与错误路径；
4. 对照 README、QUICKSTART、tutorial 中的“期望输出”和实际输出，修正偏差；
5. 校验 14 个子命令的 `--help` 示例，能非阻塞执行的真实执行，前台阻塞的
   `serve` 用临时端口启动后探测 `/health` 再终止。

## 2. 安装与首跑

### 2.1 安装

```bash
$ ./install.sh --python /home/appen/.local/share/uv/python/cpython-3.13.5-linux-x86_64-gnu/bin/python3.13 --dev
==> 创建 venv（Python 3.13.5）
==> 引导 pip（uv pip 优先，get-pip.py 回退）
==> 使用 get-pip.py 引导 pip
==> pip install -e ".[dev]"
==> 验证控制台入口与模块入口
    platoon 1.0.0
    platoon 1.0.0
==> 安装后 smoke：init → turn → task → replay
PASS init / turn / task / replay
结果：4/4 通过
```

安装结束后激活 venv，`platoon --version` 输出 `platoon 1.0.0`。

### 2.2 demo 与随包录制

```bash
$ ./scripts/demo.sh
# 根任务 t1: succeeded，children: [t2, t3]，result.artifact = release-1
# 随后回放同一份录制：verified: true，model_calls: 10

$ platoon replay examples/demo/run.json --task t1
org: demo
verified: true
model_calls: 10
tasks:
  t1:
    state: succeeded
```

### 2.3 tutorial 最小闭环与返工

```bash
$ platoon run examples/tutorial/hello-org.yaml \
    --script examples/tutorial/hello-turns.yaml \
    --record-dir recordings/tutorial-hello \
    --submit "写一份 hello.txt" --acceptance "文件内容为 hello" --to dev \
    --wait 5 --export recordings/tutorial-hello/run.json --json
# t1.state = succeeded，progress = ["正在生成 hello.txt"]，result.artifact = hello.txt

$ platoon run examples/tutorial/rework-org.yaml \
    --script examples/tutorial/rework-turns.yaml \
    --record-dir recordings/tutorial-rework \
    --submit "交付登录功能" --acceptance "可以登录" --to pm \
    --wait 5 --wait-state succeeded \
    --export recordings/tutorial-rework/run.json --json
# t1.result.artifact = login_v2.py，children = [t2]

$ platoon replay recordings/tutorial-rework/run.json --task t2
# verified: true；t2.rejections = 1；progress 含“完成 80%”与“补上错误处理”
```

## 3. 核心场景

| 场景 | 实测命令 | 结果 |
| --- | --- | --- |
| 校验组织 | `platoon validate examples/demo/org.yaml --json` | 退出码 `0`，含 roles / members / knowledge |
| 交互 shell | `printf 'agents\ntree\ntasks\nbudget\nusage\nsupervisor\nhelp\nquit\n' \| ./scripts/launch.sh` | 全部命令有输出，退出码 `0` |
| 取消任务 | QUICKSTART §5 的 `submit → cancel → export → quit` 管道 | `t1` 为 `cancelled`，回放 `verified: true` |
| HTTP 渠道 | `serve --port 18080` + `/health`、`POST /tasks`、`GET /tasks/t1`、`GET /usage` | `200/202/200/200`；无令牌返回 `401` |
| 成员流 | `members → invite → invitations → accept → role → audit → permissions` | 邀请 token、接受、角色变更与审计条目均符合文档 |
| 错误路径 | 缺失声明、坏 JSON、缺失录制 | 稳定错误码与 `提示：...`，无 traceback；退出码 `2/2/1` |

成员链路重点输出：

```text
members: alice(owner) / bob(admin) / carol(member)
invite:  token=inv_...，accept_path=/invitations/inv_...
accept:  name: dave
role:    "role": "admin"
audit:   action=member.role，detail={"from":"member","to":"admin"}
```

## 4. 修正的文档偏差

| # | 文件 | 偏差 | 修正 |
| --- | --- | --- | --- |
| 1 | `docs/tutorial/01-install.md` | `platoon validate examples/demo/org.yaml` 的期望输出漏了 `members: []`，与当前 YAML 输出不一致 | 补上 `members: []`，并把说明改为“角色列表、成员、共享知识” |
| 2 | `docs/tutorial/02-first-task.md` | `hello-org.yaml` 的校验输出漏了 `members: []` | 补上 `members: []` |
| 3 | `docs/QUICKSTART.md` | demo 根任务快照漏了 `progress: []`，与实际 JSON 字段不一致 | 补上 `progress: []` |
| 4 | `docs/tutorial/03-acceptance-loop.md` | 回放期望输出只列了 `model_calls`，漏了 `message_count` / `task_event_count` / `human_action_count` | 按实际输出补齐三行计数 |

以上都是“照抄会以为输出不对”的可见偏差，不涉及产品行为或契约变更。

## 5. CLI 子命令示例可执行性

`python tools/check_cli_examples.py` 静态检查通过：

```text
CLI 示例检查通过：14 个子命令，24 条示例
```

本轮把“实际执行”覆盖补到全部子命令：

| 子命令 | 执行方式 | 关键断言 |
| --- | --- | --- |
| `validate` | 直接运行 tutorial 示例 | `"org": "hello"` |
| `run` | 示例 + 临时 `--record-dir/--export` | `state: succeeded`，随后可回放 |
| `replay` | 直接运行随包录制 | `"verified": true` |
| `compare` | 直接运行随包录制 | `"changed": false` |
| `serve` | 示例改为临时空闲端口，启动后探测 `/health`，再终止 | `ok: true`、`org: demo` |
| `members` | 示例 + 临时 `--record-dir` | 含 `alice` |
| `invitations` | 邀请后按示例查询 `--status pending` | 含 token 与 `dave` |
| `invite` | 示例 + 临时 `--record-dir` | 返回真实 token 与 `accept_path` |
| `accept` | 用上一步 token 替换 `inv_xxx` | `name: dave` |
| `revoke` | 第二个邀请 token 替换 `inv_xxx` | `"status": "revoked"` |
| `remove` | 示例 + 临时 `--record-dir` | `"name": "dave"` |
| `role` | 示例 + 临时 `--record-dir` | `"role": "admin"` |
| `audit` | 示例 + 临时 `--record-dir` | 含 `member.role` |
| `permissions` | 示例 + 临时 `--record-dir` | 含 `owner` |

`serve` 用例使用 `Popen` 启动真实子进程，轮询 `/health` 后 `terminate()`，在
Linux/Windows 上都不依赖 shell 信号；`invitations` 并入原有成员链路测试，
保持邀请 → 查询 → 接受 → 改角色 → 审计 → 撤销 → 移除的真实顺序。

占位值边界保持不变：`inv_xxx` 需要替换为 `invite` 返回的 token，`recordings`
需要替换为实际录制目录；`serve` 与 `run` 的完整交互仍由 HTTP / 用户旅程用例覆盖。

## 6. 验证

```bash
python -m pytest -q
# 529 passed, 4 skipped

python tools/check_cli_examples.py
# CLI 示例检查通过：14 个子命令，24 条示例

python tools/check_docs.py --verify-count
# 文档一致性通过：14 个子命令，测试计数 529 passed / 4 skipped

ruff check .
ruff format --check .
mypy
python tools/check_version.py
python tools/check_trace.py
```

## 7. 已知边界

- `serve` 示例本身是前台阻塞进程；执行用例用临时端口探测健康检查后主动终止，
  不承诺示例可以直接在 CI 里“自然退出”。
- `run` 的第二个示例不带 `--submit`，会进入交互 shell；执行覆盖使用第一个
  示例补 `--submit`，交互路径由 `launch.sh` 管道用例和用户旅程验收覆盖。
- 成员链路的 `inv_xxx` / `recordings` 仍是占位符，需要按文档顺序替换；这一点
  在 QUICKSTART 和用户指南中已说明。
