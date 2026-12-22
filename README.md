# Platoon

把 L4 智驾中间件的工程方法引入多 agent 协作，让一群 agent 像一家靠谱的公司一样工作：分工明确、协作灵活、越做越好，出了问题有人兜底。

> 状态：**1.2.1 正式发布**。当前分支 MVP 51 个功能点全部实现；CLI 提供校验、运行、录制、确定性回放、回放对比与远程审批；
> 发布包包含一键安装、安装后 smoke、单命令脚本、示例回放、版本一致性检查与干净环境安装验证，
> 以及请求限流、崩溃自动恢复、滚动升级与回滚工具；多成员组织提供 owner/admin/member 权限矩阵、
> token 邀请与浏览器接受页、成员分页筛选、移除/角色变更与可查询审计日志；
> HTTP 渠道提供 `/metrics`（JSON/Prometheus）与 `/dashboard` 发布后监控视图。

> 仓库按 spec-driven TDD 推进，当前 `984 passed, 6 skipped`，MVP 功能点覆盖 `51/51`。
> 仓库按 spec-driven TDD 推进，当前 `984 passed, 6 skipped`，MVP 功能点覆盖 `51/51`。
> 仓库按 spec-driven TDD 推进，当前 `984 passed, 6 skipped`，MVP 功能点覆盖 `51/51`。

**第一次使用按这个顺序走：**

1. [安装](#1-安装)：一条命令装好，确认 `platoon --version`。
2. [首次运行](#2-首次运行)：跑 demo，看到任务完成与确定性回放。
3. [核心场景](#3-核心场景)：校验组织、下发任务、回放/对比、交互接管、HTTP 渠道、成员与审计。
4. [故障排查](#4-故障排查)：按错误码和退出码定位问题。
5. [CLI 命令速查](#cli-命令速查)：每个子命令都有一行可复制示例。

---

## 1. 安装

需要 Python 3.11+。先确认 `python3 --version`；如果系统自带的 `python3` 更旧，`install.sh`
会自动尝试 `python3.13` / `python3.12` / `python3.11`，也可以用 `--python` 或
`PLATOON_PYTHON` 显式指定。若这三个版本化命令都不在 `PATH`，`install.sh` 会直接退出并提示，
此时请用 `--python` 传解释器绝对路径（见下方示例）。在仓库根目录执行：

```bash
./install.sh          # 创建 .venv、安装包、验证入口并跑 init → turn → task → replay smoke
source .venv/bin/activate
platoon --version
```

`install.sh` 会在临时目录校验组织声明、scripted 回合、根任务交付和确定性回放；装完即可进入首次运行。

常用安装变体：

```bash
./install.sh --reuse              # 复用已安装的 .venv，跳过 pip；离线或重复运行更快
./install.sh --dev                # 可编辑安装 + pytest / ruff / mypy / build
./install.sh --python python3.12  # 显式指定解释器
PLATOON_PYTHON=python3.12 ./install.sh
```

如果 `python3.12` 等版本化命令不在 `PATH`（例如解释器由 uv 管理），可以直接传绝对路径：

```bash
./install.sh --python /path/to/python3.12
```

`install.sh` 创建 venv 时跳过 `ensurepip`，优先用 `uv pip`、回退 `get-pip.py` 引导 pip；全新安装
需要网络或 uv 缓存，完全离线时用 `--reuse` 复用已安装环境。

Debian/Ubuntu 的最小系统常把 venv 拆成独立包。`install.sh` 会在创建目录前探测 `venv` /
`ensurepip`；缺少时立即中止并给出当前发行版可执行的安装命令，而不是让用户误以为网络故障：

```bash
sudo apt update && sudo apt install python3.12-venv   # 或 python3-venv
```

修复后重新执行 `./install.sh` 即可；系统上已有完整 `.venv` 时也可以用 `--reuse` 跳过创建。

Windows 10/11 使用 PowerShell 等价入口：

```powershell
.\install.ps1
. .\.venv\Scripts\Activate.ps1
platoon --version
```

Android/Termux（arm64）安装、路径差异与端口限制见 [跨平台支持](docs/PLATFORMS.md)。

只想手动安装时也可以执行：

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

完整安装选项见 [发布工程](docs/RELEASE.md)。

---

## 2. 首次运行

装好后先跑仓库自带 demo：

```bash
./scripts/demo.sh
# Windows PowerShell: .\scripts\demo.ps1
```

demo 会用一个 PM + dev + qa 的示例组织跑完「人类下发目标 → 委派 → 交付 → 验收 → 交回人类」，
导出录制后立即做确定性回放。预期根任务 `t1` 为 `succeeded`，回放输出 `verified: true`。
Windows 与 Termux 的等价命令、临时目录和端口差异见[跨平台支持](docs/PLATFORMS.md)。

想直接看最小闭环，可以手动执行：

```bash
platoon run examples/tutorial/hello-org.yaml \
  --script examples/tutorial/hello-turns.yaml \
  --submit "写一份 hello.txt" --acceptance "文件内容为 hello" --to dev \
  --wait 5 --export run.json --json

platoon replay run.json --json
```

`run` 负责启动组织、下发任务并等待；`replay` 不调用模型，按录制重放并校验结果一致。
想自己敲命令、看状态，进入交互式 shell：

```bash
./scripts/launch.sh examples/demo/org.yaml --script examples/demo/turns.yaml
# 或：platoon run examples/demo/org.yaml --script examples/demo/turns.yaml
```

> 不带 `--script` 时角色只保持 `wait`；`submit` 的任务会停在运行中。要跟着下面的示例
> 看到交付完成，请像上面这样加载 `examples/demo/turns.yaml`。

进入 shell 后可以试：

```text
agents                 # 查看 agent
submit --to pm 交付登录功能
tasks                  # 查看任务 ID 与状态
task t1                # 查看任务详情
export run.json        # 导出录制
stop                   # 停止组织
```

`platoon --help` 查看命令分组，`platoon <命令> --help` 查看该命令的参数与示例。

其他单命令：

```bash
./scripts/launch.sh                         # 启动示例组织，进入交互式 shell（不加载回合）
./scripts/launch.sh examples/demo/org.yaml --script examples/demo/turns.yaml
./scripts/clean.sh                          # 清理录制、构建产物与缓存，保留 .venv
```

完整步骤、取消任务、错误路径与检查清单见 [5 分钟快速上手](docs/QUICKSTART.md)。

---

## 3. 核心场景

### 3.1 定义并校验组织

组织声明是 YAML，至少包含 `org` 和 `roles`；`roles` 里用 `reports_to` 描述汇报关系。先校验再运行：

```bash
platoon validate examples/demo/org.yaml
platoon validate examples/demo/org.yaml --json
```

校验失败会输出稳定错误码与 `提示：...`，例如缺字段、角色引用不存在或 YAML 格式错误。
字段说明与错误码见 [用户指南 5. 定义组织](docs/USER-GUIDE.md#5-定义组织组织声明yaml)。

### 3.2 下发任务并等待

一条命令完成「下发 → 等待 → 导出」：

```bash
platoon run examples/demo/org.yaml \
  --script examples/demo/turns.yaml \
  --record-dir recordings \
  --submit "交付登录功能" --acceptance "可以登录" --to pm \
  --wait 10 --export run.json --json
```

- `--to` 是任务接收角色，使用 `--submit` 时必填。
- `--priority` 是可选整数优先级，默认 `0`，数值越大越先执行；`--deadline` 是可选
  ISO 8601 截止时间，同优先级时更早截止优先，无截止时间排最后，仍相同按创建顺序 FIFO。
- `--wait` 是有限非负秒数；超时返回退出码 `3`，但已请求的录制仍会导出。
- `--wait-state` 可以等待更早的状态，例如 `--wait-state delivered`，可重复传入。
- `--as <member>` 以指定人类成员身份提交任务。

### 3.3 录制、确定性回放与对比

`run --export` 导出的录制可以在不调用模型的情况下重放：

```bash
# 回放并校验任务状态、消息、人类操作位置与录制一致
platoon replay run.json --json

# 只看某个任务
platoon replay run.json --task t1

# 用同一份录制、原配置重跑，确认无差异
platoon compare run.json --json

# 换一份组织声明，观察配置变更的影响
platoon compare run.json --org candidate.yaml --json

# 换一份回合脚本，模拟“换模型后再跑一次”
platoon compare run.json --script candidate-turns.yaml
```

`compare` 的退出码 `0` 表示「对比完成」，不表示「没有差异」；是否有差异看输出里的 `changed`。
录制非法是 `invalid_recording`，回放分叉是 `replay_diverged`，都会带修复建议。
分步图文说明与可复现的候选脚本见
[回放与对比教程](docs/tutorial/05-replay-and-compare.md)。

### 3.4 交互式 shell 与人工接管

不带 `--submit` 启动 `run` 会进入 shell；shell 支持任务查询、人工操作、审批与导出：

```text
agents / tree / tasks / task <id>
submit [--priority N] [--deadline ISO_TIME] / cancel / takeover / publish
approvals / supervisor / violations
received / kb / budget / usage
export / recording / stop / help
```

当任务进入 `awaiting_human`，用 `approvals` 找到任务，再接管：

```text
approvals
takeover t2 continue
# 或：takeover t2 deliver '{"artifact":"hotfix.py"}'
export run.json
stop
```

如果组织由 `platoon serve` 托管，也可以不开 shell，直接在另一个终端用顶层
`platoon approvals` / `platoon takeover` 完成同样的操作，见 3.5。

成员身份可以用 `run --as alice` 指定，进入 shell 后也可以用 `whoami` / `su <member>` 切换。
打回超限、`approvals` 的 `actions` 与三种 `takeover` 决策见
[成员、邀请与人工审批教程](docs/tutorial/04-members-and-approval.md)。

### 3.5 HTTP / webhook 与用量明细

除了交互式 CLI，还可以启动进程内 HTTP 渠道，让外部系统直接触发任务：

```bash
# 默认只监听 127.0.0.1；--port 0 由系统分配端口
PLATOON_API_TOKEN=secret platoon serve examples/demo/org.yaml \
  --script examples/demo/turns.yaml --port 8080 --json

# 终端 2：除 /health 外，所有请求都带同一个令牌
curl -s localhost:8080/health
curl -s -X POST localhost:8080/tasks \
  -H "Authorization: Bearer secret" \
  -H 'Content-Type: application/json' \
  -d '{"goal":"交付登录功能","acceptance":"可以登录","to":"pm"}'
curl -s -H "Authorization: Bearer secret" localhost:8080/tasks/t1
curl -s -H "Authorization: Bearer secret" localhost:8080/usage
curl -s -H "Authorization: Bearer secret" localhost:8080/metrics
curl -s -H "Authorization: Bearer secret" "localhost:8080/metrics?format=prometheus"
```

浏览器打开 `http://127.0.0.1:8080/dashboard` 可以看到任务状态、待审批、预算与角色概览
（同样需要令牌；本地未设置令牌时直接可访问）。

- `POST /tasks` 与 `POST /webhook` 等价：提交 `goal`、`acceptance`、`to`，可选 `priority`（整数，默认 `0`）
  与 `deadline`（ISO 8601 字符串或 `null`，默认 `null`），返回 `202` 与任务快照；非法调度字段返回
  `400 invalid_request`。
- `POST /api/redispatch` 供驾驶舱与巡检器重派：提交 `work_package`（可选 `reason`、`service`、
  `detail` 与承接角色 `to`），生成组织任务并返回 `202` 与任务快照；非法请求返回
  `400 invalid_request`，未知角色返回 `400 unknown_agent`。
- `GET /tasks/<id>` 查询任务；`GET /usage[?agent=pm]` 返回预算与用量明细；`GET /health`、`/healthz` 与 `/version` 无需鉴权。
- `GET /metrics` 返回版本、运行时长、任务状态计数、审批积压、角色状态、预算、监督状态与
  HTTP 请求观测（`requests_total`、`errors_total`、`latency_ms_p99`）；加 `?format=prometheus`
  直接输出 Prometheus 文本。`GET /dashboard` 是同一份数据的 HTML 视图。
- I2 标准接口：公开 `GET /healthz`（`{ok,status,uptime,version}`）与 `GET /version`；
  `GET /api/trace/tail` 提供 tracekit NDJSON 尾部；服务发现见
  [`docs/integration-registry.md`](docs/integration-registry.md)。
- 设置 `--token`、`PLTN_API_TOKEN` 或兼容的 `PLATOON_API_TOKEN` 后，除 `/health`、`/healthz` 与 `/version` 外的接口要求
  `Authorization: Bearer <token>` 或 `X-Platoon-Token`。两者都不设置时本地不鉴权；
  不要写成 `--token "$PLATOON_API_TOKEN"` 而变量为空，那会启用空令牌鉴权并让请求返回 `401`。
- 非法请求、未知角色、未知任务与限流分别返回稳定错误码
  `invalid_request`、`unknown_agent`、`unknown_task`、`rate_limited`。
- `org.usage()` 与 CLI `usage [agent]` 增加 `remaining`、`model_calls`、`model_cost`、`spend`、
  `utilization`；原有 `org.budget()` / CLI `budget` 的 `{used, limit}` 形状保持兼容。
- 不进入交互式 shell 也能处理审批：`platoon approvals --url http://127.0.0.1:8080 --token secret`
  查看等待人工接管的任务，再用同一命令的 `continue` / `deliver` / `cancel` 决策执行，例如
  `platoon takeover t2 continue "补上错误处理" --token secret` 或
  `platoon takeover t2 deliver '{"artifact": "human.py"}' --token secret`。`--url` / `--token` /
  `--timeout` 也可用 `PLATOON_API_URL` / `PLATOON_API_TOKEN` 提供；`--json` 输出与服务端响应一致。

### 3.6 多成员组织与审计

`roles` 是 agent 岗位，`members` 是人类成员。示例组织
[`examples/demo/team-org.yaml`](examples/demo/team-org.yaml) 里 alice 是 owner、bob 是 admin、
carol 是 member，可以直接跑下面的命令：

```bash
# 名册、筛选与权限矩阵
platoon members examples/demo/team-org.yaml --record-dir recordings --json
platoon members examples/demo/team-org.yaml --role admin --limit 20 --offset 0 \
  --record-dir recordings --json
platoon permissions examples/demo/team-org.yaml --json

# 邀请：记下输出里的 accept_path
platoon invite examples/demo/team-org.yaml dave --role member --as alice \
  --record-dir recordings --json
```

`serve` 是前台阻塞进程。另开一个终端保持服务运行：

```bash
platoon serve examples/demo/team-org.yaml --record-dir recordings --port 8080
# 浏览器打开 invite 返回的 accept_path：
# http://127.0.0.1:8080/invitations/inv_xxx
```

接受完成后回到原终端改角色并审计：

```bash
platoon role examples/demo/team-org.yaml dave admin --as alice \
  --record-dir recordings --json
platoon audit examples/demo/team-org.yaml --as alice --action member.role \
  --record-dir recordings --json
```

邀请 token 本身就是接受凭证；`--ttl` 控制有效期。成员状态保存在
`<record-dir>/members.json`，权限矩阵、接受页、分页筛选与审计查询见
[用户指南 6.4 组织角色与权限](docs/USER-GUIDE.md#64-组织角色与权限成员--邀请--审计)。
分步图文说明（含邀请状态图与人工审批时序）见
[成员、邀请与人工审批教程](docs/tutorial/04-members-and-approval.md)。
任何操作都不能移除或降级最后一个 owner。完整邀请/成员流可用
`python scripts/members_e2e.py --source` 重复验收，最近一次报告见
[`docs/acceptance/p46-members-e2e.md`](docs/acceptance/p46-members-e2e.md)。

---

## CLI 命令速查

每个子命令都支持 `platoon <命令> --help`，帮助末尾有可直接运行的示例。下面是覆盖全部子命令的最小用法：

```bash
# 组织与任务
platoon template --list
platoon template software-team --output org.yaml
platoon validate examples/demo/org.yaml --json
platoon run examples/demo/org.yaml --script examples/demo/turns.yaml \
  --submit "交付登录功能" --acceptance "可以登录" --to pm --wait 10 --export run.json

# 录制与回放
platoon replay run.json --task t1 --json
platoon compare run.json --org examples/demo/org.yaml --json

# 渠道
platoon serve examples/demo/org.yaml --script examples/demo/turns.yaml --port 8080

# 远程审批（对运行中的 serve）
platoon approvals --url http://127.0.0.1:8080 --token "$PLATOON_API_TOKEN"
platoon takeover t2 continue "补上错误处理" --url http://127.0.0.1:8080 --token "$PLATOON_API_TOKEN"

# 成员、邀请与审计
platoon members examples/demo/team-org.yaml --record-dir recordings --json
platoon invitations examples/demo/team-org.yaml --status pending --record-dir recordings
platoon invite examples/demo/team-org.yaml dave --role member --as alice --record-dir recordings
platoon accept examples/demo/team-org.yaml inv_xxx --record-dir recordings
platoon revoke examples/demo/team-org.yaml inv_xxx --as alice --record-dir recordings
platoon remove examples/demo/team-org.yaml dave --as alice --record-dir recordings
platoon role examples/demo/team-org.yaml dave admin --as alice --record-dir recordings
platoon audit examples/demo/team-org.yaml --as alice --action member.invite --outcome denied --record-dir recordings
platoon permissions examples/demo/team-org.yaml --json

# 契约
platoon errors --category member
```

| 子命令 | 用途 | 关键参数 |
| --- | --- | --- |
| `validate` | 校验组织声明 | `SPEC`、`--json` |
| `template` | 列出内置模板或生成组织声明 | `NAME`、`--list`、`--output`、`--force`、`--json` |
| `run` | 启动组织、可选下发任务并等待 | `--script`、`--submit`、`--to`、`--priority`、`--deadline`、`--wait`、`--export`、`--as` |
| `replay` | 确定性回放录制 | `RECORDING`、`--task`、`--json` |
| `compare` | 对比配置变更对同一录制的影响 | `--org`、`--script`、`--json` |
| `serve` | 启动 HTTP / webhook 渠道 | `--host`、`--port`、`--token`、`--export` |
| `approvals` | 查看运行中服务的待审批任务 | `--url`、`--token`、`--timeout`、`--json` |
| `takeover` | 对运行中服务执行人工接管 | `TASK_ID`、`DECISION`、`PAYLOAD`、`--url`、`--token`、`--json` |
| `members` | 列出组织成员（支持筛选与分页） | `--role`、`--query`、`--limit`、`--offset`、`--as` |
| `invitations` | 列出邀请 | `--status pending\|accepted\|revoked\|expired` |
| `invite` | 邀请成员 | `NAME`、`--role`、`--ttl`、`--as` |
| `accept` | 接受邀请 | `TOKEN`、`--record-dir` |
| `revoke` | 撤销邀请 | `TOKEN`、`--as` |
| `remove` | 移除成员 | `NAME`、`--as` |
| `role` | 修改成员角色 | `NAME`、`ROLE`、`--as` |
| `audit` | 查询审计日志 | `--action`、`--actor`、`--outcome`、`--limit` |
| `permissions` | 显示角色权限矩阵 | `--as`、`--json` |
| `errors` | 列出稳定错误码与退出码 | `--category`、`--json` |

常用全局参数：`--version` 查看版本，`--help` 查看分组帮助；每个子命令的 `--help` 都有独立示例。

需要完整选项表（位置参数、可选值、默认值、退出码）时看
[CLI 参考](docs/CLI-REFERENCE.md)：该文件由 `tools/cli_reference.py` 从解析器生成，
`--check` 会在 CI 中拦截文档与实现的漂移，因此不必在此处重复维护。

---

## 4. 故障排查

CLI 错误固定为两行：`<错误码>: <原因>` 和 `提示：<下一步动作>`。错误码稳定，提示文案可能随版本改进；
脚本应匹配错误码。`--json` 模式下 stdout 只输出成功结果，错误只写 stderr。

| 退出码 | 含义 |
| --- | --- |
| `0` | 成功 |
| `1` | 本地/IO 错误（文件不存在、脚本读取失败、网络/端口失败等） |
| `2` | 契约/参数错误（非法声明、模型不可用、录制非法、参数缺失等） |
| `3` | `--wait` 超时；仍会导出 `--export` 指定的录制 |
| `130` | 用户中断（`Ctrl-C`） |

常见问题：

| 现象 | 处理 |
| --- | --- |
| `platoon: command not found` | 先 `source .venv/bin/activate`，或确认 `install.sh` 已完成 |
| venv 创建失败（缺 `python3-venv`） | 按 `install.sh` 提示安装对应系统包（Ubuntu：`sudo apt install python3.12-venv`）后重试 |
| `invalid_org_spec` | 运行 `platoon validate <spec>`，检查路径、YAML 缩进与必填字段 |
| `model_unavailable` | 把角色 `model` 改为 `scripted`，或通过 Python API 提供模型 provider |
| `invalid_recording` / `replay_diverged` | 用导出时的同版本与配置回放；改过声明/脚本就重新 `--export` |
| `timeout` | 增大 `--wait`，或用 `--wait-state` 等待更早状态 |
| `permission_denied` / `last_owner` | 换 owner/admin 身份，或运行 `platoon permissions` 查看矩阵 |
| 不确定错误码的退出码或 HTTP 状态 | 运行 `platoon errors`（或 `--json`）查询稳定目录 |
| `serve` 端口占用 | 换 `--port`，或用 `--port 0` 让系统分配空闲端口 |
| `--script` YAML 解析失败 | 按提示检查行/列附近的缩进、冒号和括号 |
| 测试/追溯失败 | `pytest`、`python tools/check_trace.py`、`python tools/check_version.py` |

排查三步：

```bash
platoon validate org.yaml --json          # 1. 声明是否合法
platoon <命令> --help                     # 2. 参数与示例
platoon run org.yaml --json 2>error.log   # 3. 保留 stderr 的错误码与提示
```

完整错误码到提示的映射见 [用户指南 6.5 CLI 错误提示与排查](docs/USER-GUIDE.md#65-cli-错误提示与排查)，
错误码分类、退出码与 HTTP 状态码见
[用户指南 6.6 错误码目录](docs/USER-GUIDE.md#66-错误码目录)，以及
[5 分钟快速上手](docs/QUICKSTART.md) 的错误路径与检查清单。

---

## 5. 发布与验收（维护者）

下面的构建与端到端验收命令需要开发依赖（`build`、`pytest` 等）。先执行
`./install.sh --dev`，或在已激活的 venv 里补装：

```bash
./install.sh --dev                # 可编辑安装 + pytest / ruff / mypy / build
# 或：python -m pip install -e ".[dev]"
```

```bash
python tools/check_version.py     # 版本一致性：pyproject / __version__ / CHANGELOG
scripts/release-drill.sh --quick                  # Shell 入口：vet → test → 发布检查单
scripts/release-drill.sh --report /tmp/opencode/p31-release-drill.md
                                                    # 完整演练：再加构建/打包、安装与端到端验收
                                                    # 检查单附产物 SHA-256 与外部发布动作
python scripts/rehearse_release.py --profile quick  # Python 入口：版本、追溯、lint、类型、测试
python scripts/rehearse_release.py --report /tmp/opencode/w80-release-drill.md
python -m build                   # 生成 sdist 与 wheel
python scripts/verify_release.py  # 全新 venv 安装 wheel 并跑通 run → replay
python scripts/e2e_release.py     # 一键验收并更新 docs/acceptance/p11-release-e2e.md
python scripts/members_e2e.py --source  # 成员流验收并更新 docs/acceptance/p46-members-e2e.md
python scripts/gint_rehearsal.py --contract-doubles  # G-INT 故障注入闭环（合同替身，CI 可跑）
python scripts/gint_rehearsal.py --watchtower <bin> --nexus-ui <bin> --floweye <bin> --require-real
                                        # G-INT 闭环真实二进制取证，默认更新 docs/acceptance/p86-gint-rehearsal.md
make e2e                          # 统一套件：journey + smoke + members + release
make e2e-quick                    # 快速回归：smoke + members
python scripts/rolling_upgrade.py status --root /srv/platoon --json  # 升级/回滚状态
```

发布流程、版本升级步骤与检查清单见 [发布工程](docs/RELEASE.md) 与
[v1.2 GA 发布检查清单](docs/release-checklist.md)；对外发布说明见
[v1.2.1 release notes](docs/release-notes/v1.2.1.md)（历史版本：[v1.2.0](docs/release-notes/v1.2.0.md)、[v1.1.0](docs/release-notes/v1.1.0.md)、[v1.0.0](docs/release-notes/v1.0.0.md)）；滚动升级用法见
[滚动升级与回滚](docs/ROLLING-UPGRADE.md)。

---

## 文档

- [跨平台支持](docs/PLATFORMS.md)：Windows/PowerShell、Android/Termux、路径/shell/信号差异与 CI 矩阵
- [跨平台冒烟（2026-12）](docs/cross-platform.md)：Linux / Termux arm64 实测，Windows/macOS 覆盖边界与复现命令
- [W-40 跨平台矩阵补齐（P83）](docs/acceptance/p83-xplat-macos.md)：macOS CI 矩阵、跨平台 PowerShell 语法守护与回归证据
- [I3/I4 重派入口（P84）](docs/acceptance/p84-i3-redispatch.md)：`POST /api/redispatch` 鉴权、校验、任务转派与 nexus-ui / watchtower-go 对接证据
- [安装前置探测与 venv fail-fast（P85）](docs/acceptance/p85-install-venv-fail-fast.md)：缺 `python3-venv` 时立即中止、发行版安装提示与回归证据
- [G-INT 故障注入闭环排练（P86）](docs/acceptance/p86-gint.md)：探测发现 → trace 定位 → platoon 重派 → 修复 → nexus-ui 全程可见，附真实二进制证据报告与合同替身边界
- [I5 网络全家桶链路排练（P87）](docs/acceptance/p87-i5-netlink.md)：真实 platoon 重派 + 八跳合同替身，覆盖隧道、策略、整形、转发、证书、审计、分享与 tracekit 串联，附故障注入/修复重放报告与未宣称边界
- [I5 真实 tun-cake netlink 检查器接入（P88）](docs/acceptance/p88-i5-tun-cake-check.md)：合同替身 Prometheus 指标对齐、可选真实 `tun-cake netlink check` 校验注册表与共享 trace、`--require-real` 边界与真实检查器 9/9 证据报告
- [I5 真实服务边界探针：certwarden 与 cake-control（P89）](docs/acceptance/p89-i5-service-probes.md)：可选真实二进制以隔离临时配置校验 liveness/readyz/Bearer 认证/Prometheus 指标并记录 `/v1` 前缀、缺失版本/trace 接口与未激活 readyz 503 契约差异，附 11/11 证据与八跳合同替身边界
- [I5 真实 fwdstack 数据面边界探针（P90）](docs/acceptance/p90-i5-fwdstack-probe.md)：可选真实 fwdstack 二进制在隔离临时配置与无接口模式下校验版本、平台、配置校验/回显、有界生命周期与 tracekit NDJSON，并记录缺少 HTTP 标准接口的契约差异，附 12/12 证据与八跳合同替身边界
- [I5 真实 tun-cake / agent-runtime / agent-fleet 边界探针（P91）](docs/acceptance/p91-i5-boundary-probes.md)：可选真实二进制分别校验 tun-cake daemon 的 CLI/HTTP/指标/状态/tracekit、agent-runtime 的 I2 端点/Bearer 认证/tracekit 生命周期与 agent-fleet 的 `/v1` 健康/版本/节点/指标及鉴权契约差异，附 15/15 证据与八跳合同替身边界
- [I5 真实 tracekit CLI 闭环探针（P92）](docs/acceptance/p92-i5-tracekit-probe.md)：可选真实 tracekit 二进制对隔离聚合的 platoon/八跳合同替身 NDJSON 运行 `version`/`stats`/`query`/`tail`，校验修复重放八跳共享 trace id、故障注入与重派事件并分离修复重放 trace id，附 16/16 证据与八跳合同替身边界
- [I5 八跳故障注入矩阵（P93）](docs/acceptance/p93-i5-fault-matrix.md)：对八个 I5 链路跳逐一在独立临时环境注入 503 故障，校验故障前完成跳数、真实 platoon 重派、trace 定位、修复收口与修复重放 trace 分离，附真实探针 128/128 证据与八跳合同替身边界
- [I5 故障 trace 边界与三类 trace 隔离（P94）](docs/acceptance/p94-i5-trace-boundary.md)：逐跳核验主 trace 在故障前跳双份 start/end、故障跳唯一 503 `netlink.hop.failed` 与后续跳不执行，`audit.fault`/`netlink.redispatch` 归属主 trace、修复重放 trace 16 条 hop 事件且 0 failed、`platoon.redispatch` 归属第 3 个独立重派 trace，附真实探针 128/128 与 trace 边界 8/8 证据
- [新手教程](docs/tutorial/README.md)：安装 → 首个任务 → 验收闭环 → 成员与审批 → 回放与对比五篇，附 [FAQ](docs/tutorial/FAQ.md)
- [CLI 参考](docs/CLI-REFERENCE.md)：17 个子命令的位置参数、选项、可选值、默认值与退出码，由 `tools/cli_reference.py` 从解析器生成并校验
- [验收矩阵](docs/acceptance/INDEX.md)：全部验收记录的分支、基线、日期与摘要索引，由 `tools/acceptance_matrix.py` 从记录正文生成并校验
- [5 分钟快速上手](docs/QUICKSTART.md)：安装、单命令 demo、回放、取消与清理
- [用户指南](docs/USER-GUIDE.md)：组织声明、CLI、任务模型、频道/知识、错误码与排查
- [tracekit 接入与埋点](docs/TRACING.md)：开启 NDJSON 事件、pipeline/派工/收工/验收事件与查询命令
- [变更日志](CHANGELOG.md)：1.2.1 之后的迭代、对外变更、发布与已知边界
- [v1.2.1 发布说明](docs/release-notes/v1.2.1.md)：指标告警、成员身份接管、测试支撑修复与已知边界（历史版本：[v1.2.0](docs/release-notes/v1.2.0.md)、[v1.1.0](docs/release-notes/v1.1.0.md)、[v1.0.0](docs/release-notes/v1.0.0.md)）
- [W17 v1.0.0 发布验收](docs/acceptance/w17-release.md)：tag、构建、安装、smoke 与质量门槛证据
- [W18 真实干净环境安装](docs/acceptance/w18-install-real.md)：全新 venv、安装 smoke、HTTP 渠道与用量明细
- [W53 CLI 功能点契约](docs/acceptance/w53-cli.md)：校验、运行、查询、人工操作、录制回放与退出码证据
- [P15 发布检查单复验](docs/acceptance/p15-release-audit.md)：三 Python 版本、构建、干净安装与安装后 smoke 证据
- [P18 发布审计](docs/acceptance/p18-release-audit.md)：新基线安装 → CLI → 回放链路、README 可执行性与遗留 TODO 清点
- [P25 发布候选审计](docs/release-audit.md)：版本/入口、构建安装、发布清单与文档计数复验
- [P27 用户旅程 e2e](docs/acceptance/p27-user-journey.md)：安装 → 创建组织 → 下发 → 审批/返工 → 回放
- [P29 基准与文档一致性](docs/acceptance/p29-bench-docs.md)：分层基准复跑、测试计数对齐与组织角色 CLI 用户旅程
- [P30 文档站迭代](docs/acceptance/p30-docsite.md)：用户指南「组织角色与权限」章节、CLI 旅程同步与计数对齐
- [P50 新用户走查与 CLI 示例](docs/acceptance/p50-ux-docs.md)：安装 → 首跑 → 核心场景实测、文档输出偏差修正与 14 个子命令示例执行校验
- [P51 文档计数与发布记录同步](docs/acceptance/p51-docs-sync.md)：恢复被发布定稿合并覆盖的 P50 记录、同步当时的测试计数（530 通过 / 4 跳过）
- [P75 最大模块拆分与健康度检查](docs/acceptance/p75-refactor.md)：把 1285 行的 `membership.py` 拆成策略 / 模型 / 审计 / 快照四个私有模块，并新增 `tools/check_health.py`
- [P71 并发/异常注入边界与小规模压测](docs/acceptance/p71-load-iter.md)：9 条限流 / 原子写入 / 调度线程 / 邀请并发用例，以及单轮 `tools/bench.py` / API 套件观测
- [P76 GA 后运维深化](docs/acceptance/p76-ops-ux.md)：告警两级阈值落到 JSON / Prometheus / 面板、审批人类可读下一步，以及 v1.2.1 发布说明定稿
- [P54 最大模块拆分](docs/acceptance/p54-refactor-iter.md)：把 1277 行的 `cli.py` 拆成入口 + 参数解析 / 共享工具 / 子命令 / 交互 shell 四个职责模块
- [P55 性能基准 3×5 复跑](docs/acceptance/p55-bench-refresh.md)：P52 之后同机交替复跑启动、任务、吞吐与 CLI，未发现可复现回归
- [P56 发布运维补齐](docs/acceptance/p56-release-ops.md)：升级/回滚边界回归、sdist 完整性与版本一致性校验脚本、近三次迭代 CHANGELOG 核对
- [P57 审批 UX 与 API 错误语义](docs/acceptance/p57-approval-api-rc.md)：审批下一步动作、统一错误信封与 v1.2.0 发布候选回归
- [P58 统一 e2e 验收套件](docs/acceptance/p58-e2e-suite.md)：把用户旅程、源码 smoke、成员流与发布端到端验收编排为 `make e2e` 一键运行
- [P60 发布后审批闭环](docs/acceptance/p60-post-release.md)：v1.2.0 发布物与版本号复核、HTTP 审批查询/接管与超时提示补齐
- [P61 发布后验收与基准刷新](docs/acceptance/P61.md)：v1.2.0 后邀请 / 审批 / 回放三大用户流验收，以及 3×5 性能基准刷新
- [P62 新用户视角走查](docs/acceptance/p62-ux-walkthrough.md)：从空环境安装到首跑、验收、成员、审批、回放与 HTTP 的完整走查，按严重度记录 3 个 P2 / 3 个 P3
- [P63 审批 / 回放 HTTP API 契约审计](docs/acceptance/p63-contract-audit.md)：11 个端点的请求/响应 schema、闭合枚举与真实组织审批回放交叉校验
- [P63 发布加固与守卫整合](docs/acceptance/p63-release-hardening.md)：P61 基线与 P62 阈值整合、阈值边界守卫与安装/升级/回滚脚本一致性核验
- [P64 审批 HTTP 回归与发布后监控](docs/acceptance/p64-monitor-metrics.md)：审批接管错误语义回归、发布后监控指标文档与 3×5 基准刷新
- [P64-par-bench 并行基准复跑](docs/acceptance/p64-par-bench.md)：P65 / P66 合入后在 `46817c9` 上以 3×5 独立复跑，未发现可复现回归
- [P64-par-contract CLI/HTTP 边界契约](tests/contract/test_cli_http_boundary_contract.py)：错误码 / 退出码 / HTTP 状态 / `Allow` 方法表冻结为 golden 矩阵
- [P65 API 全流程产品验收](docs/acceptance/p65-acceptance.md)：Python/HTTP API 全旅程走查，修复录制污染、回放误报、成员任务终态与审批子任务唤醒
- [P66 CLI+API 全链路验收](docs/acceptance/p66-cli-api-acceptance.md)：成员邀请到审批、回放的 CLI/HTTP 走查，修复人工取消审批子任务后父任务死锁与 `--submit --wait` 误导提示
- [P67 顶层远程审批命令](docs/acceptance/p67-remote-approval-cli.md)：`platoon approvals` / `platoon takeover` 直连运行中的 serve，补齐纯 CLI 审批路径
- [P69 发布闭环后的 CLI 端到端回归](docs/acceptance/p69-mainline-iter.md)：安装后的待审批/取消审批回放与声明、启动、回放、远程审批错误路径，并收敛 P65-05 / P65-06
- [P64-par-docs 新用户上手与文档一致性](docs/acceptance/p64-par-docs.md)：按 README / QUICKSTART / 教程复走安装、首跑、审批、成员、回放与 HTTP，修正文档与帮助偏差
- [P65-par-ux 新用户图文教程与文档检查](docs/acceptance/p65-par-ux.md)：对照最新 main 复核顶层远程审批的可执行示例，修正帮助分组与教程漂移，并加强 `check_docs.py`
- [P69 API 套件性能基准复跑](docs/acceptance/p69-perf-bench.md)：3×5 关键 API 路径与同负载 A/B，相对第 12 节未发现可复现回归
- [P70 API 套件性能基准复跑](docs/acceptance/p70-perf.md)：P69 重构后的 3×5 复跑与双基线同负载 A/B，相对第 13 / 12 节均未超过 10% 回归线
- [P82 长稳回归与测试支撑修复](docs/acceptance/p82-par-stability.md)：恢复 P70 合并残留的测试支撑与 HTTP 测试导入，新增 20 轮连续任务闭环确定性回放长稳用例并同步文档计数
- [P84 长稳回归与测试支撑去重](docs/acceptance/p84-par-stability.md)：24 轮任务闭环叠加断线截断恢复回放，清理 `tests/support/cli.py` 重复定义与测试失效导入并同步文档计数
- [P85 长稳/回放扩展与基线耗时分布](docs/acceptance/p85-par-stability.md)：40 轮长稳闭环叠加断线恢复回放、`POST /api/redispatch` 24 轮长稳覆盖与全量 pytest 目录耗时分布
- [P86 长稳/回放扩展、P85 接口覆盖与基线耗时分布](docs/acceptance/p86-par-stability.md)：48 轮长稳闭环叠加断线恢复回放、重派入口 32 轮长稳、安装器 venv/ensurepip fail-fast 12 轮重复回归与全量 pytest 目录耗时分布
- [P87 长稳/回放扩展、G-INT 接口覆盖与基线耗时分布](docs/acceptance/p87-par-stability.md)：52 轮长稳闭环叠加断线恢复回放、重派入口 36 轮长稳叠加 trace 定位、G-INT 排练链路真实 HTTP 覆盖与全量 pytest 目录耗时分布
- [P87 第二轮全量耗时 Top-20 与长稳再扩一轮](docs/acceptance/p87-par-bench.md)：826 passed 基线 Top-20 用例与最慢模块归因、长稳回放 56 轮与重派/G-INT 40 轮及单用例时长/内存峰值
- [P88 第三轮长稳回归与全量基线核对](docs/acceptance/p88-par-soak.md)：828 passed 基线最慢 10 用例加速/拆分建议、长稳回放 64 轮与重派/G-INT 48 轮及单用例时长/内存峰值
- [P89 第四轮长稳回归与最慢用例持续加速](docs/acceptance/p89-par-soak.md)：831 passed 基线核对、长稳回放 72 轮与重派/G-INT 56 轮、过期邀请/审批/演练等待路径优化及内存峰值
- [P90 第五轮长稳回归与基线计数同步](docs/acceptance/p90-par-soak.md)：834 passed 基线核对、长稳回放 80 轮与重派/G-INT 64 轮、成员验收过期邀请等待优化及内存峰值
- [P91 第六轮长稳回归与慢用例持续优化](docs/acceptance/p91-par-soak.md)：836 passed 基线核对、长稳回放 88 轮与重派/G-INT 72 轮、排练健康轮询与 CLI 示例启动等待优化及内存峰值
- [P92 第七轮长稳回归与慢用例持续优化](docs/acceptance/p92-par-soak.md)：838 passed 基线核对、长稳回放 96 轮与重派/G-INT 80 轮、探针健康轮询与看板刷新等待优化及内存峰值
- [P93 第八轮长稳回归与慢用例持续优化](docs/acceptance/p93-par-soak.md)：840 passed 基线核对、长稳回放 104 轮与重派/G-INT 88 轮、审批/任务轮询等待优化及内存峰值
- [P94 第九轮长稳回归与慢用例持续优化](docs/acceptance/p94-par-soak.md)：843 passed 基线核对、长稳回放 112 轮与重派/G-INT 96 轮、八跳故障矩阵并行隔离排练优化及内存峰值
- [P95 第十轮长稳回归、并行负载加固与基线核对](docs/acceptance/p95-par-soak.md)：846 passed 基线核对、长稳回放 120 轮与重派/G-INT 104 轮、I5 并行矩阵端口抢占加固及内存峰值
- [P96 第十一轮长稳回归、全量基线核对与资源峰值记录](docs/acceptance/p96-par-soak.md)：846 passed 基线核对、长稳回放 128 轮与重派/G-INT 112 轮、最慢用例复核及内存峰值
- [P97 第十二轮长稳回归、全量基线核对与矩阵并发调优](docs/acceptance/p97-par-soak.md)：846 passed 基线核对、长稳回放 136 轮与重派/G-INT 120 轮、八跳矩阵子排练并发度调优及内存峰值
- [P98 第十三轮长稳回归、全量基线核对与资源峰值记录](docs/acceptance/p98-par-soak.md)：846 passed 基线核对、长稳回放 144 轮与重派/G-INT 128 轮、最慢用例复核及内存峰值
- [P103 第十四轮长稳回归、全量基线核对与资源峰值记录](docs/acceptance/p103-par-soak.md)：854 passed 基线核对、长稳回放 144 轮与重派/G-INT 128 轮、最慢用例复核及内存峰值
- [P104 任务优先级](docs/acceptance/p104-task-priority.md)：`priority` / `deadline` 贯穿 Python、委派、HTTP 与 CLI，同一 agent 排队任务按优先级、真实截止时间与 FIFO 调度，非法输入与旧录制保持兼容
- [P105 第十四轮长稳回归、全量基线核对与最慢用例优化](docs/acceptance/p105-par-soak.md)：877 passed 基线核对、长稳回放 152 轮与重派/G-INT 136 轮、安装最慢用例优化及内存峰值
- [P106 并行验收：CLI / HTTP / 协作请求与长稳外部走查](docs/acceptance/p106-par-acceptance.md)：116 项外部检查、远程审批与重派长稳、非 ASCII 令牌头与空目标/缺失选项值修复
- [P107 从模板生成组织声明](docs/acceptance/p107-org-template.md)：`platoon template` 列出内置“软件小队”模板或生成可直接校验/启动的组织声明，支持 stdout/文件输出、已有文件保护与 `--force`、稳定 JSON 摘要及参数/IO 错误契约
- [P108 按需激活与休眠](docs/acceptance/p108-agent-idle-sleep.md)：可选 `lifecycle.idle_timeout_s` 与单角色覆盖控制 agent 空闲后从 `active` 回到 `standby` 并记录 `agent_slept`，休眠期间不调用模型、不消耗预算，新任务可自动唤醒，旧录制按默认 0 兼容
- [P109 平级协作请求](docs/acceptance/p109-collab-request.md)：`collab_request` / `collab_respond` 不转移责任的协作、接受/拒绝/超时拒绝、任务 `collaborations` 追溯、`supervision.collab_timeout_s`、录制回放/对比与旧录制兼容
- [P110 经验沉淀](docs/acceptance/p110-experience-deposition.md)：任务成功、被打回或失败时向执行方经验库确定性追加带来源任务 ID 的条目；同类任务在非脚本模型决策上下文中引用最近三条匹配经验；`org.experiences()` 与 CLI `experiences <agent>` 可查询任一角色经验库；不新增模型调用、不改录制格式并支持回放/对比重建
- [P110 按能力找人](docs/acceptance/p110-capability-discovery.md)：角色可选 `capabilities` 标签，`collab_request {capability, ask}` 按空闲程度、历史表现与角色名确定性排序可用候选并只通知第一候选，无候选返回 `no_capable_agent`，录制回放/旧录制兼容
- [P110 全链路外部验收：CLI / HTTP / 生命周期 / 协作请求](docs/acceptance/p110-par-acceptance.md)：真实子进程与 HTTP 走查 110 项检查 0 失败，覆盖协作接受/拒绝/超时、旧录制兼容、空闲休眠、重做/取消、审批接管与 SIGTERM 导出，发现并修复 1 项 P3 非有限数值配置边界
- [P111 自我改进提案](docs/acceptance/p111-evolution-proposals.md)：`propose_evolution` 基于自己的经验提出带版本号的工作说明/工具习惯修改提案，只记录不生效；`org.evolutions()` 与 shell `evolutions <agent>` 可查询，非脚本模型在上下文中看到经验 ID；不新增模型调用、不改录制格式并支持回放/对比重建
- [发布后监控指标](docs/OPS.md)：健康、审批积压、预算、任务失败与性能基线的采集方式、告警线与排查入口
- [性能基准](docs/benchmarks.md)：启动/任务延迟、spec / 决策 / pipeline 分层基准与回归观察
- [发布工程](docs/RELEASE.md)：版本校验、构建、一键安装、安装后 smoke 与一键验收
- [P14 P3 阶段二错误恢复补强](docs/acceptance/p14-p3-loop.md)：录制版本/必需字段校验、错误注入与修复后回放证据
- [P11 发布端到端验收](docs/acceptance/p11-release-e2e.md)：录制 → 回放 → 错误恢复的当前证据
- [P11 多 Python 矩阵](docs/acceptance/p11-python-matrix.md)：3.11 / 3.12 / 3.13 测试结果
- [P9 发布启动包验收](docs/acceptance/p9-launch-pack.md)：单命令脚本、示例回放与用户路径验收结果
- [产品愿景](docs/VISION.md)：问题、核心洞察、目标用户、路线图、已定决策
- [开源协议对比](docs/license-comparison.md)：Apache-2.0 / MIT / BSD-3 / MPL-2.0 / GPL-3.0 的适用性、双许可与附加条款评估
- [功能文档](FEATURES.md)：按模块列出的全部功能点（只描述外部行为，不涉及实现），每个功能点有稳定 ID，并标注 MVP / V2 / 后续
- [内部设计](docs/DESIGN.md)：模块划分、调度、任务状态机、监督、录制回放、工作区与 agent 循环（W-01 定稿）
- [e2e 测试约定](tests/e2e/README.md)：测试边界、目录结构、写用例的规则
- [AGENTS.md](AGENTS.md)：开发方法论与协作约定（agent 和人都适用）
- [协调者手册](docs/coordinator/README.md)：多节点并行开发时的调度、协议与问题处理

---

## 开发方式

本项目按 spec-driven TDD 推进：功能文档 → 端到端测试框架 → 功能点拆分 → 自然语言用例 → 具体测试用例 → 严格 TDD 实现。

```bash
pip install -e ".[dev]"
pre-commit install
pytest                        # 跑全部测试
python tools/check_trace.py   # 检查每个 MVP 功能点是否已有测试覆盖
```

命令行最快闭环（使用仓库自带的 tutorial 示例）：

```bash
platoon run examples/tutorial/hello-org.yaml --script examples/tutorial/hello-turns.yaml \
  --submit "写一份 hello.txt" --acceptance "文件内容为 hello" --to dev \
  --wait 5 --export run.json
platoon replay run.json       # 不调用模型，确定性回放并校验结果
platoon compare run.json --org examples/tutorial/hello-org.yaml   # 显式指定 org 重跑同一录制，输出差异
```

## 技术选型（首版）

- 语言：Python
- 通信层：Zenoh

## 协议

Platoon 采用 [Apache-2.0](LICENSE)。你可以闭源修改、再分发和商业使用；分发时请保留
`LICENSE`（以及仓库提供的 `NOTICE`），并标注修改过的文件。协议选择理由、双许可与
附加条款评估见 [开源协议对比](docs/license-comparison.md)。

## P95 验收记录（2026-12-20）

- [I5 三 trace NDJSON 事件契约与逐跳序列校验](docs/acceptance/p95-i5-trace-contract.md)：
  核对主/修复/重派 trace 的 NDJSON 字段、逐跳序列与事件集合，八跳矩阵逐跳校验
  `trace_contract`（`8/8` 跳，真实探针组合 `128/128` 检查，八跳仍为 `contract_double`）

## P96 验收记录（2026-12-20）

- [I5 真实 tracekit CLI 逐跳闭环矩阵校验](docs/acceptance/p96-i5-tracekit-matrix.md)：
  把真实 `tracekit` CLI 的 `version` / `stats` / `query` / `tail` 探针结果结构化为
  `tracekit_evidence`，八跳矩阵逐跳核对 stats 9 段、修复 trace 17 条 / 8 跳、修复 query
  16 条 / 8 跳覆盖、主 query `17 + 2 * 故障跳索引`、故障/重派/platoon 查询各 1 条、
  三 trace 分离与 tail 3 条；真实探针组合 `8/8` 跳、`128/128` 检查、tracekit CLI 闭环
  `8/8` 通过，八跳仍为 `contract_double`。报告见
  [`docs/acceptance/p96-i5-tracekit-matrix-report.md`](docs/acceptance/p96-i5-tracekit-matrix-report.md)。

## P97 验收记录（2026-12-20）

- [P97 第十二轮长稳回归、全量基线核对与矩阵并发调优](docs/acceptance/p97-par-soak.md)：
  846 passed 基线核对、长稳回放 136 轮与重派/G-INT 120 轮、八跳矩阵子排练并发度调优及内存峰值

## P98 验收记录（2026-12-20）

- [P98 第十三轮长稳回归、全量基线核对与资源峰值记录](docs/acceptance/p98-par-soak.md)：
  846 passed 基线核对、长稳回放 144 轮与重派/G-INT 128 轮、最慢用例复核及内存峰值

## P97 多故障级联验收记录（2026-12-20）

- [I5 多故障级联注入排练](docs/acceptance/p97-i5-multifault-cascade.md)：
  在同一个真实 `python -m platoon serve` 子进程与同一组八个合同替身上同时注入多个 503
  故障，按八跳链路顺序逐跳定位、真实 `POST /api/redispatch` 重派、收口
  `i5-netlink-repair`、修复后推进到下一个故障跳，最后全链修复重放；脚本无预置结果，
  断言只来自子进程真实 HTTP 响应、trace 尾部与任务快照，八跳仍为 `contract_double`。
  报告见
  [`docs/acceptance/p97-i5-multifault-cascade-report.md`](docs/acceptance/p97-i5-multifault-cascade-report.md)。

## P101 验收记录（2026-12-20）

- [P101 共享知识并发写入冲突检测](docs/acceptance/p101-kb-version-conflict.md)：
  为 `write_kb` 增加可选 `base_version` 与 `kb_version_conflict`，冲突时返回当前版本、
  值与版本都不变；不声明基准版本保持旧覆盖语义，非正整数按 `invalid_request` 拒绝；
  5 条真实 e2e 用例 + 错误码目录 / 契约快照同步，`F-STATE-003` 不再缺测试。

## P102 验收记录（2026-12-20）

- [P102 具名模型档位](docs/acceptance/p102-model-tiers.md)：
  组织声明新增顶层 `models`（档位名 -> 模型名），角色 `model` 可写档位名，
  换档只改一行即可让所有引用该档位的角色一起换；`agents()` 与 `validate --json`
  报告生效模型，保留字 `scripted` 与空模型名按 `invalid_org_spec` 拒绝；
  8 条真实 e2e 用例 + 两轮反向自查，`F-AGENT-002` 不再缺测试。

## P103-par 验收记录（2026-12-20）

- [P103 第十四轮长稳回归、全量基线核对与资源峰值记录](docs/acceptance/p103-par-soak.md)：
  854 passed 基线核对、长稳回放 144 轮与重派/G-INT 128 轮、最慢用例复核及内存峰值

## P104 验收记录（2026-12-21）

- [P104 任务优先级](docs/acceptance/p104-task-priority.md)：
  `org.submit()`、`delegate`、HTTP `/tasks` / `/webhook`、CLI `run --submit` 与交互 shell
  `submit` 统一支持可选 `priority`（整数，默认 `0`，越大越先）与 `deadline`（ISO 8601，同优先级
  更早截止优先、无截止最后、仍相同 FIFO）；任务快照始终暴露两字段并保留原始 deadline 文本。
  非法值按 `invalid_request` 拒绝且不创建任务，旧录制缺少新字段时按默认值兼容回放与对比；
  新增 15 条调度器 / e2e / CLI / HTTP 用例 + 两轮反向自查，`F-BUDGET-003` 不再缺测试。

## P105 验收记录（2026-12-21）

- [P105 第十四轮长稳回归、全量基线核对与最慢用例优化](docs/acceptance/p105-par-soak.md)：
  877 passed 基线核对、长稳回放 152 轮与重派/G-INT 136 轮、安装最慢用例优化
  （pip 已较新时跳过冗余升级、`uv pip` 优先并保留 pip 回退）及单用例内存峰值。

## P106-par-acceptance 验收记录（2026-12-21）

- [P106 CLI / HTTP API / 协作请求路径与长稳外部验收](docs/acceptance/p106-par-acceptance.md)：
  真实子进程与 HTTP/原始 socket 走查 116 项检查 0 失败，覆盖 CLI 全子命令、HTTP 鉴权/任务/
  重派/审批/指标/成员与邀请页、多成员权限与审计、委派/返工/审批接管、频道/共享知识/预算、
  webhook 与回放对比；长稳实测 40 轮任务 + 10 轮重派、8 轮远程 CLI 审批、12 轮 CLI
  run/replay/compare 全部通过且内存平稳（服务 RSS 约 27.2–27.8 MiB）。修复非 ASCII 令牌头
  返回 500 与空目标/缺失选项值静默写入录制两项 P2（新增 4 条回归测试）；全量
  `984 passed, 6 skipped`（101.41s）。
  `984 passed, 6 skipped`（101.41s）。
  `984 passed, 6 skipped`（101.41s）。

## P107 验收记录（2026-12-21）

- [P107 从模板生成组织声明](docs/acceptance/p107-org-template.md)：
  新增 `platoon template` 子命令（F-ORG-005）：`--list` 列出内置模板（含“软件小队”
  `software-team`：`pm` / `dev` / `qa`）；`template software-team` 生成确定性、可通过
  `platoon validate` 并可直接 `platoon run` 的 YAML，支持 stdout 输出、`--output` 写文件、
  已有文件默认拒绝且需 `--force` 覆盖、`--json` 稳定摘要；非法模板名/混用参数按参数错误
  （退出码 2，指向 `platoon template --help`）拒绝，目录/已有文件/父目录缺失按 `cli_error`
  + `提示：`（退出码 1）报告且无副作用、无 traceback；新增 10 条 CLI 用例，全量
  `984 passed, 6 skipped`。
  `984 passed, 6 skipped`。
  `984 passed, 6 skipped`。

## P108 验收记录（2026-12-21）

- [P108 按需激活与休眠](docs/acceptance/p108-agent-idle-sleep.md)：
  组织声明新增可选顶层 `lifecycle.idle_timeout_s`（非负有限数，默认 `0` 保持任务结束立即
  回到待命）与单角色覆盖 `roles.<name>.idle_timeout_s`。正数时 agent 在完成最后一个任务后
  保持 `active` 至多该秒数，到期转入 `standby` 并在监督事件追加一条 `agent_slept`；
  待命/休眠期间不触发回合、不调用模型、不消耗预算，新任务到达会自动激活并正常执行；
  `suspended` / `exited` 不被空闲计时改写。`platoon validate --json` 报告全局与各角色生效
  阈值；非法配置按 `invalid_org_spec` 拒绝并指出字段位置。录制保留已配置的 `lifecycle`
  与角色覆盖字段，旧录制缺省按 `0` 兼容回放与对比；新增 18 条真实 e2e 用例，全量
  `984 passed, 6 skipped`。
  `984 passed, 6 skipped`。
  `984 passed, 6 skipped`。

## P109 验收记录（2026-12-21）

- [P109 平级协作请求](docs/acceptance/p109-collab-request.md)：
  `F-COLLAB-001` 从零补齐为可用的平级协作能力：`collab_request {to, ask}` 可向组织内任一
  其他 agent 发起不转移任务责任的请求，被请求方以 `collab_respond {decision, response?}` 接受
  或拒绝，超时未答复由 `supervision.collab_timeout_s` 自动转为 `rejected` / `reason="timeout"`；
  请求与最新结果出现在发起任务快照的 `collaborations` 追溯列表里。被拒绝的动作返回稳定错误
  且无副作用，回放按录制顺序确定性重放超时、不凭空超时，旧录制缺少新字段时按空列表归一化兼容。
  新增 13 条真实 e2e 用例 + 契约快照同步 + 两轮反向自查；全量 `984 passed, 6 skipped`（980 条收集）。
  新增 13 条真实 e2e 用例 + 契约快照同步 + 两轮反向自查；全量 `984 passed, 6 skipped`（959 条收集）。
  新增 13 条真实 e2e 用例 + 契约快照同步 + 两轮反向自查；全量 `984 passed, 6 skipped`（967 条收集）。

## P110 验收记录（2026-12-21）

- [P110 经验沉淀](docs/acceptance/p110-experience-deposition.md)：
  任务成功完成、交付被打回或失败时，任务状态机确定性地向执行方 agent 的经验库追加一条
  带来源任务 ID 的经验（`id` / `agent` / `task` / `kind` / `goal` / `acceptance` /
  `reason` / `summary`）；取消不沉淀。`org.experiences(agent)` 与交互式 shell
  `experiences <agent>` 可查询任一角色经验库，未知角色返回 `unknown_agent`。非脚本模型
  决策上下文按目标关键词匹配最近最多 3 条同类经验并以“历史经验：”段落注入，无匹配时
  不添加段落；经验沉淀不新增模型调用、不消耗预算，回放与对比从任务状态转换确定性重建
  同一份经验库且录制格式保持 `version=1`；新增 10 条 e2e/契约/CLI 用例，全量
  `984 passed, 6 skipped`。

## P110 验收记录（2026-12-21）

- [P110 按能力找人](docs/acceptance/p110-capability-discovery.md)：
  `F-COLLAB-002` 从零补齐：角色可在组织声明中声明可选 `capabilities` 标签（非列表、空字符串、
  非字符串或重复标签按 `invalid_org_spec` 拒绝并指出字段位置）；`collab_request {capability, ask}`
  无需指定对象，按空闲程度（接受中/执行中任务更少、数量相同时待命优先）、历史表现（成功多、
  打回少、失败少）与角色名升序确定性选出候选，只通知第一候选并返回 `capability` 与
  `candidates`；排除自己、`suspended`/`exited` 与失联 agent；`to` 与 `capability` 互斥，
  无候选返回新稳定错误码 `no_capable_agent`，非法参数与状态错误无副作用。录制保留
  `capabilities`，回放与对比确定性重放，旧录制按空能力兼容；新增 22 条 e2e 用例、错误码目录/
  提示/契约快照同步与两轮反向自查；全量 `984 passed, 6 skipped`（980 条收集）。
  `984 passed, 6 skipped`。

## P110-par-acceptance 验收记录（2026-12-21）

- [P110 全链路外部验收：CLI / HTTP / 生命周期 / 协作请求](docs/acceptance/p110-par-acceptance.md)：
  在 `origin/main@3370c8d` 上以真实子进程与 HTTP 走查 110 项检查 0 失败，覆盖组织校验与模板、
  协作请求接受/拒绝/超时与录制消息顺序、回放/对比与旧录制归一化、重做/取消/成员 CLI、
  HTTP 鉴权/任务/webhook/redispatch/指标与 Prometheus、空闲休眠 `agent_slept` 与零预算消耗、
  远程 CLI 审批继续/取消、SIGTERM 优雅退出与录制导出回放；走查发现的 P3
  `supervision.collab_timeout_s: .nan` 非有限数值边界已在同一分支修复并补 1 条 e2e 回归，
  全量 `984 passed, 6 skipped`。
  `984 passed, 6 skipped`。

## P111 验收记录（2026-12-21）

- [P111 自我改进提案](docs/acceptance/p111-evolution-proposals.md)：
  agent 在未结束的当前任务中执行 `propose_evolution {field, content, evidence, rationale?}`，
  基于自己经验库里的经验提出 `duty` / `habit` 修改提案；提案按全组织 `p1`、`p2`… 与按 agent
  独立的 `version=1`、`2`… 记录，状态固定为 `proposed`，只记录不生效且不改变角色职责、工具
  授权、汇报树或预算。`org.evolutions(agent)` 与交互式 shell `evolutions <agent>` 可查询任一
  角色提案，未知角色返回 `unknown_agent`；非法参数返回 `invalid_request`，没有未结束当前任务
  返回 `invalid_state`，被拒绝的动作无副作用。非脚本模型决策上下文的“历史经验：”段落标出经验
  ID 并可按统一协议输出 `propose_evolution`；回放与对比由动作确定性重建同一份提案库且录制格式
  保持 `version=1`；新增 9 条 e2e/契约/CLI 用例，全量 `984 passed, 6 skipped`。
