# P47 产品上手路径验收（并行文档迭代）

- 分支：`p47-parallel-docs`
- 基线：`origin/main@497c289`（含 P45 成员管理完整闭环）
- 日期：2026-12-13
- 环境：Linux x86_64；安装验证使用 Python 3.12.16；系统默认 `python3` 为 3.8.10
- 结论：**通过**。按 README 的“安装 → 首次运行 → 核心场景 → 故障排查”路径实际走查，
  CLI、demo、tutorial、成员邀请接受页与错误提示均符合文档；修复 3 处会让新用户卡住的文档问题。
  全量测试 `520 passed, 4 skipped`。

## 1. 验收范围

本轮从普通用户视角走查，不以单元测试代替真实命令：

1. 在一台只有 Python 3.8 的环境里按 README 安装；
2. 第一次运行 demo 与 tutorial 最小闭环；
3. 核心场景：校验、运行、回放/对比、交互 shell、成员筛选、邀请接受页、角色审计；
4. 故障排查：缺参数、非法端口、非法等待时间、坏 YAML、缺失录制、目录冒充文件；
5. 记录“截图级”可见文本，区分产品行为与已知边界。

## 2. 安装路径

### 2.1 默认解释器过旧时的提示

```bash
$ python3 --version
Python 3.8.10

$ ./install.sh
错误：Platoon 需要 Python 3.11+，当前为 Python 3.8.10；
请用 --python python3.12 或 PLATOON_PYTHON=python3.12 指定解释器
```

结论：失败快速且可操作，没有进入 pip 安装后才报错。

### 2.2 指定 3.12 后一键安装

```bash
$ ./install.sh --venv /tmp/p47-install-venv \
    --python /home/appen/cl-lab/cl-w07/data/uv/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12 \
    --report /tmp/p47-journey/install-smoke.md
==> 创建 venv（Python 3.12.16）
==> 引导 pip（uv pip 优先，get-pip.py 回退）
==> 使用 get-pip.py 引导 pip
==> pip install .
==> 验证控制台入口与模块入口
    platoon 1.0.0
    platoon 1.0.0
==> 安装后 smoke：init → turn → task → replay
PASS init: version=1.0.0；org=demo；roles=pm/dev/qa
PASS turn: scripted 回合=10；roles=pm/dev/qa；录制=run.json
PASS task: t1=succeeded；children=['t2', 't3']；result={'artifact': 'release-1'}
PASS replay: verified=true；model_calls=10；tasks=[t1]
结果：4/4 通过
```

结论：安装、入口、组织声明、回合、任务交付与确定性回放全部通过。

## 3. 首次运行

### 3.1 demo：一条命令跑完并回放

```bash
$ PLATOON_DEMO_OUT=/tmp/p47-journey/demo \
  PLATOON_PYTHON=/tmp/p47-install-venv/bin/python \
  ./scripts/demo.sh
== 1/2 运行示例组织：人类 → PM → dev / qa ==
== 2/2 确定性回放同一份录制（不调用模型） ==
recording: /tmp/p47-journey/demo/run.json
org: demo
verified: true
model_calls: 10
...
t1:
  state: succeeded
  children:
  - t2
  - t3
```

用户能在同一屏看到“运行 → 导出 → 回放校验通过”。

### 3.2 tutorial：最小闭环

```bash
$ platoon run examples/tutorial/hello-org.yaml \
    --script examples/tutorial/hello-turns.yaml \
    --record-dir rec \
    --submit "写一份 hello.txt" --acceptance "文件内容为 hello" --to dev \
    --wait 5 --export run.json --json
$ platoon replay run.json --json
$ platoon compare run.json --org examples/tutorial/hello-org.yaml --json
```

关键可见结果：

| 步骤 | 结果 |
| --- | --- |
| `run` | `t1.state = succeeded`，`result.artifact = hello.txt` |
| `replay` | `verified: true`，`model_calls: 2` |
| `compare` | `changed: false`，`differences: []` |

### 3.3 交互 shell

```bash
$ printf 'agents\ntasks\nexport shell-run.json\nstop\n' | \
  platoon run examples/demo/org.yaml --script examples/demo/turns.yaml \
    --record-dir shell --as human
```

可见结果：`pm` / `dev` / `qa` 三个 agent 均为 `standby`；`tasks` 输出 `{}`（未提交任务）；
`export` 生成 `shell-run.json`；进程以退出码 `0` 结束。管道模式下不打印交互提示符，属于预期行为。

## 4. 核心场景

### 4.1 校验与成员名册

```bash
$ platoon validate examples/tutorial/hello-org.yaml --json
{"org": "hello", "roles": ["dev"], "members": [], "knowledge": [], "workspace": null}

$ platoon members examples/demo/team-org.yaml --record-dir recordings --json
{"alice": {"role": "owner", ...}, "bob": {"role": "admin", ...}, "carol": {"role": "member", ...}}

$ platoon members examples/demo/team-org.yaml --role admin --limit 1 --offset 0 --json
{"items": [{"name": "bob", "role": "admin", ...}], "total": 2,
 "limit": 1, "offset": 0, "next_offset": 1}
```

不带筛选/分页时保持成员映射；带筛选/分页时返回 `items` / `total` / `next_offset` 信封。

### 4.2 邀请 → 浏览器接受页

先创建邀请并记下 `accept_path`：

```bash
$ platoon invite examples/demo/team-org.yaml dave --role member --as alice \
    --record-dir recordings --json
{
  "token": "inv_TJkYvR41gzURPnzBod0IePhi",
  "name": "dave",
  "role": "member",
  "status": "pending",
  "accept_path": "/invitations/inv_TJkYvR41gzURPnzBod0IePhi"
}
```

另开一个终端启动服务（`serve` 是前台阻塞进程）：

```bash
$ platoon serve examples/demo/team-org.yaml --record-dir recordings --port 8080
listening on http://127.0.0.1:8080（组织：team-demo）
```

浏览器打开 `http://127.0.0.1:8080/invitations/inv_TJkYvR41gzURPnzBod0IePhi`，页面关键文本：

```text
邀请 · dave · Platoon
Platoon 组织邀请
dave
pending
组织        team-demo
成员        dave
角色        member
邀请人      alice
过期时间    永不过期
[接受邀请]
邀请有效；接受后即可加入组织。
```

点击“接受邀请”后，页面变为：

```text
邀请 · dave · Platoon
dave
已接受
...
接受时间    2026-12-13T04:05:13+00:00
该邀请已经使用；如果你已经是成员，可以直接使用组织。
```

同一 token 的 JSON 查询从 `"status": "pending"` 变为 `"status": "accepted"`；
`platoon members --query dave --json` 能查到 `joined_at` 与 `invited_by: alice`。

### 4.3 接受页的其他状态

| 状态 | 页面标题/关键文本 | JSON `status` | 说明 |
| --- | --- | --- | --- |
| `pending` | `邀请有效；接受后即可加入组织。` | `pending` | 显示“接受邀请”按钮 |
| `accepted` | `该邀请已经使用；如果你已经是成员，可以直接使用组织。` | `accepted` | 带 `accepted_at` |
| `revoked` | `邀请 · erin · Platoon` / `已撤销` | `revoked` | 带 `revoked_by` |
| `expired` | `邀请 · frank · Platoon` / `已过期` | `expired` | `expires_at` 早于当前时间 |

撤销和过期分别通过 `platoon revoke ... --as alice` 与 `platoon invite ... --ttl 1` 后等待 2 秒验证。

### 4.4 角色变更与审计

```bash
$ platoon role examples/demo/team-org.yaml dave admin --as alice --record-dir recordings --json
{"name": "dave", "role": "admin", ...}

$ platoon audit examples/demo/team-org.yaml --as alice \
    --action member.role --outcome ok --record-dir recordings --json
[{"action": "member.role", "actor": "alice", "target": "dave", "outcome": "ok",
  "detail": {"from": "member", "to": "admin"}, "seq": 4}]
```

“谁在什么时候把谁从什么角色改成什么角色”可以直接从审计条目读出。

### 4.5 HTTP 健康检查

```bash
$ curl -s http://127.0.0.1:8080/health
{"ok": true, "version": "1.0.0", "org": "team-demo", "roles": ["pm", "dev"]}
```

## 5. 故障排查路径

| 场景 | 命令 | 退出码 | 用户可见的第一行/提示 |
| --- | --- | --- | --- |
| 缺少位置参数 | `platoon validate` | `2` | `参数错误：the following arguments are required: spec` + `platoon validate --help` |
| 端口越界 | `platoon serve org.yaml --port 70000` | `2` | `端口必须在 0-65535 之间（0 表示自动分配）` |
| 非法等待时间 | `platoon run ... --wait inf` | `2` | `必须是有限数字，不能是 nan / inf` |
| 脚本 YAML 损坏 | `platoon run ... --script bad.yaml` | `1` | `脚本 YAML 解析失败（第 2 行第 1 列）：expected ',' or ']'...` |
| 录制不存在 | `platoon replay missing.json` | `1` | `[Errno 2] No such file or directory` + 回放路径建议 |
| 目录冒充录制 | `platoon replay .` | `1` | `[Errno 21] Is a directory` + 提供具体文件路径的建议 |
| TTL 非正数 | `platoon invite ... --ttl 0` | `2` | `必须是大于 0 的秒数，例如 3600` |

所有失败路径都没有 traceback；参数错误指向对应子命令帮助，本地 IO 错误返回 `1`。

## 6. 已知问题与边界

| # | 现象 | 影响 | 状态 |
| --- | --- | --- | --- |
| 1 | README 3.6 曾把 `serve` 与后续 `role`/`audit` 写成同一终端顺序执行 | `serve` 前台阻塞，新用户会以为命令卡死 | **本轮已修**：拆成“原终端邀请 → 另开终端 serve → 回原终端审计” |
| 2 | 用户指南“邀请接受页”未说明 `serve` 阻塞 | 用户可能在同一个终端等待浏览器步骤 | **本轮已修**：补充“另开终端或后台运行” |
| 3 | `install.sh` 只在 PATH 中查找 `python3.11/3.12/3.13` | uv 管理的解释器不在 PATH 时无法自动发现 | **本轮已补文档**：可直接传解释器绝对路径；自动发现仍保持现状 |
| 4 | `scripts/demo.sh` / `launch.sh` 默认使用仓库 `.venv` | 用 `install.sh --venv /opt/...` 安装后，脚本不会自动使用该 venv | 已知边界：设置 `PLATOON_PYTHON=/opt/.../bin/python` 可复用；后续可考虑支持 `PLATOON_VENV` |
| 5 | `serve` 只有前台模式，没有 daemon / `--once` | 接受页、HTTP 渠道需要用户自己保持进程或用 `&`/systemd | 产品边界，README 已按前台方式描述 |
| 6 | `members` 无筛选返回映射，有筛选返回分页信封 | 脚本需要判断两种形状 | P45 为兼容旧脚本刻意保留，用户指南已写明 |
| 7 | `platoon replay missing.json` 的提示把“目录”和“文件不可读”合并成一句 | 提示仍可用，但不如按 `Is a directory` 单独分支精确 | 轻微文案问题，不影响退出码与定位 |
| 8 | 邀请 token 同时出现在 CLI JSON 与浏览器 URL | token 即加入凭证，泄露即可被使用 | 用户指南已有“只通过可信渠道发送”的安全提示 |

## 7. 本轮文档改动

| 文件 | 改动 |
| --- | --- |
| `README.md` | 安装章节补充“版本化 Python 不在 PATH 时传绝对路径”；3.6 拆成两个终端步骤，明确 `serve` 阻塞 |
| `docs/USER-GUIDE.md` | 邀请接受页补充“另开终端或后台运行 serve” |
| `docs/acceptance/p47-parallel-docs.md` | 本验收记录 |

## 8. 验证

```bash
PLATOON_PENDING=xfail pytest tests/ -q
# 520 passed, 4 skipped

python tools/check_docs.py --verify-count
# 文档一致性通过：14 个子命令，测试计数 520 passed / 4 skipped

ruff check .
# All checks passed!

ruff format --check .
# 206 files already formatted

mypy
# Success: no issues found in 41 source files

python tools/check_trace.py
# 功能点 83 个，其中 MVP 49 个；已有测试覆盖的 MVP：49/49

python tools/check_version.py
# version: 1.0.0
```

安装与上手证据：`/tmp/p47-journey/install-smoke.md`（4/4 通过）、
`/tmp/p47-journey/demo/run.json`（`verified: true`）、
`/tmp/p47-journey/work/run.json`（tutorial 回放与对比无差异）。
