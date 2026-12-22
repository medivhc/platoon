# CLI 功能点场景（Given / When / Then）

> W-53 把 CLI 的对外行为补成 `FEATURES.md` 第 15 节的 F-CLI-001 ～ F-CLI-009。
> 本文给出对应场景；测试用例通过 `@pytest.mark.feature("F-CLI-00x")` 引用功能点，
> 实现只是 `platoon.api` 的薄封装。
>
> 所有命令都可以用 `platoon`（安装后）或 `python -m platoon`（源码树）执行。

## 公共背景

- 一份合法的组织声明：`org: cli-demo`，角色 `pm`（无上级）与 `dev`（上级 pm），
  两者都是 `scripted` 模型。
- 一份回合脚本：`pm` 委派给 `dev`，`dev` 交付，`pm` 验收并交付 `release-1`。
- 所有命令在临时目录执行，不依赖当前工作目录里的其他文件。

## F-CLI-001 校验组织声明

### F-CLI-001-a 合法声明

**Given** 一份合法的组织声明  
**When** 执行 `platoon validate org.yaml`  
**Then** 退出码为 `0`，输出组织名、角色、共享知识与工作区摘要，不启动组织。

### F-CLI-001-b 非法声明

**Given** 缺少必填字段的组织声明  
**When** 执行 `platoon validate bad.yaml`  
**Then** 退出码为 `2`，stderr 以 `invalid_org_spec` 开头并指出缺失字段，不启动组织。

### F-CLI-001-c 机器可读摘要

**Given** 一份合法的组织声明  
**When** 执行 `platoon validate org.yaml --json`  
**Then** stdout 是一份 JSON 对象，字段与人类可读摘要一致。

## F-CLI-002 启动组织与交互式 shell

### F-CLI-002-a 从标准输入执行命令

**Given** 一份合法声明和 `agents` / `tree` / `quit` 三行标准输入  
**When** 执行 `platoon run org.yaml --record-dir recordings`  
**Then** 退出码为 `0`，stdout 包含 `pm` 与 `dev`，进程退出后不留下调度线程。

### F-CLI-002-b 缺少真实模型

**Given** 角色声明了 `scripted` 之外的模型且没有提供 provider  
**When** 执行 `platoon run org.yaml`  
**Then** 退出码为 `2`，stderr 以 `model_unavailable` 开头并指出模型名。

## F-CLI-003 下发目标并等待结果

### F-CLI-003-a 一条命令完成下发与等待

**Given** 合法声明与回合脚本  
**When** 执行 `platoon run ... --submit ... --acceptance ... --to pm --wait 5 --json`  
**Then** 退出码为 `0`，stdout 是根任务快照，状态为 `succeeded`，带 `result` 与 `children`。

### F-CLI-003-b 启动前拒绝参数错误

**Given** 只提供 `--submit` 而没有 `--to`  
**When** 执行 `platoon run ...`  
**Then** 退出码为 `2`，stderr 指出缺少 `--to`，且不创建录制目录或工作副本。

### F-CLI-003-c 等待超时

**Given** 任务不会进入 `succeeded`  
**When** 执行 `platoon run ... --wait 0.05 --wait-state succeeded --export run.json`  
**Then** 退出码为 `3`，stderr 以 `timeout` 开头，仍导出 `run.json`。

## F-CLI-004 查询组织、任务与监督状态

### F-CLI-004-a 查询命令

**Given** 已启动的组织  
**When** 在 shell 中依次执行 `agents`、`tree`、`tasks`、`task <id>`、`budget`、`usage`、
`supervisor`、`violations <agent>`、`kb <key>`、`received <agent>`、`experiences <agent>`、`evolutions <agent>`  
**Then** 每条命令都有输出，且不改变组织状态；带 `--json` 时输出可被脚本解析。

## F-CLI-005 人工接管、取消与发布

### F-CLI-005-a 人工操作

**Given** 已启动的组织  
**When** 在 shell 中执行 `submit --to pm ...`、`cancel <id>`、`takeover <id> <decision>`、
`publish <channel> <payload>`  
**Then** 操作被转交给 `platoon.api`，成功时输出受影响的任务或操作确认。

### F-CLI-005-b 操作被拒绝

**Given** 已启动的组织  
**When** 执行缺少参数的 `cancel` 或对终态任务执行非法操作  
**Then** stderr 输出稳定错误码与原因，shell 不退出，后续命令仍可执行。

## F-CLI-006 导出与读取录制

### F-CLI-006-a 退出前导出

**Given** 一次运行  
**When** 执行 `platoon run ... --export run.json`  
**Then** 退出前写出录制，stderr 输出 `recording: <path>`。

### F-CLI-006-b shell 内导出与读取

**Given** 已启动的组织  
**When** 在 shell 中执行 `export run.json`，再执行 `recording run.json`  
**Then** 第一次写出录制，第二次输出录制摘要；两者都不改变组织状态。

### F-CLI-006-c 人工中断

**Given** 一次带 `--export` 的运行  
**When** 用户按下 `Ctrl-C`  
**Then** 先导出请求的录制，再优雅停止组织，退出码为 `130`。

## F-CLI-007 确定性回放

### F-CLI-007-a 回放成功

**Given** 一份由 `run --export` 生成的录制  
**When** 执行 `platoon replay run.json --json`  
**Then** 退出码为 `0`，输出 `verified: true`、`model_calls` 与任务快照；不调用模型。

### F-CLI-007-b 单任务过滤

**Given** 同一份录制  
**When** 执行 `platoon replay run.json --task t1 --json`  
**Then** 输出只包含 `t1`。

### F-CLI-007-c 录制损坏或回放分叉

**Given** 损坏的录制，或任务事件被篡改的录制  
**When** 执行 `platoon replay ...`  
**Then** 分别以 `invalid_recording` / `replay_diverged` 失败，退出码为 `2`，不打印 traceback。

## F-CLI-008 回放对比

### F-CLI-008-a 无差异

**Given** 一份录制  
**When** 执行 `platoon compare run.json --json`  
**Then** 退出码为 `0`，`changed` 为 `false`，`differences` 为空。

### F-CLI-008-b 有差异

**Given** 一份录制和一份修改了预算的候选声明  
**When** 执行 `platoon compare run.json --org candidate.yaml --json`  
**Then** 退出码为 `0`，`changed` 为 `true`，差异包含任务状态与预算字段，原录制不被修改。

## F-CLI-009 稳定输出与退出码

### F-CLI-009-a 退出码契约

**Given** 不同的成功/失败路径  
**When** 执行 CLI  
**Then** 退出码固定为：`0` 成功、`1` 本地/IO 错误、`2` 契约错误、`3` 等待超时、`130` 人工中断。

### F-CLI-009-b 错误输出

**Given** 文件不存在、脚本非法或录制非法  
**When** 执行对应命令  
**Then** stderr 只输出稳定错误码与原因，不输出 traceback；下一行给出可执行的修复建议（`提示：...`）。

### F-CLI-009-c 分组帮助与示例

**Given** 已安装或从源码运行的 CLI  
**When** 执行 `platoon --help`  
**Then** 命令按“组织与任务 / 录制与回放 / 渠道 / 远程审批”分组，并给出常用示例与退出码表；
每个子命令的 `--help` 末尾都有可直接运行的示例。

### F-CLI-009-d 参数错误指向帮助

**Given** 缺少必填参数（例如 `platoon run` 未提供 `spec`）  
**When** 执行命令  
**Then** 退出码为 `2`，stderr 说明参数错误，并提示运行对应子命令的 `--help`。

## F-CLI-010 错误码目录

### F-CLI-010-a 人类可读目录

**Given** 已安装或从源码运行的 CLI  
**When** 执行 `platoon errors`  
**Then** 退出码为 `0`，stdout 列出全部对外错误码及其分类、退出码、HTTP 状态码与一行说明，
stderr 为空。

### F-CLI-010-b 机器可读目录

**Given** 同一套错误码  
**When** 执行 `platoon errors --json`  
**Then** stdout 是 `{"version", "total", "errors"}`，`errors` 每项包含
`code` / `category` / `exit_code` / `http_status` / `scope` / `summary`，顺序与人类可读目录一致。

### F-CLI-010-c 按分类筛选

**Given** 错误码目录里包含成员类错误  
**When** 执行 `platoon errors --category member`  
**Then** 只输出 `category` 为 `member` 的错误码，且与 `--json` 过滤结果一致。

### F-CLI-010-d 未知分类

**Given** 一个不存在的分类  
**When** 执行 `platoon errors --category nope`  
**Then** 退出码为 `2`，stderr 说明参数错误并提示 `platoon errors --help`，不打印 traceback。

### F-CLI-010-e 目录、退出码与文档一致

**Given** 用户指南中的错误码目录表  
**When** 对照 `platoon errors --json`  
**Then** 两张表的错误码集合、分类、退出码与 HTTP 状态码完全一致；每个错误码都有修复提示。

## F-CLI-011 远程审批命令

### F-CLI-011-a 远程列出待审批任务

**Given** 一个运行中的 `platoon serve`，其中已有任务进入 `awaiting_human`  
**When** 执行 `platoon approvals --url <url> --token <token> --json`  
**Then** 退出码为 `0`，stdout 是与 `GET /approvals` 一致的 `{"org", "total", "approvals"}`；
人类可读输出列出任务 ID、审批原因与 `platoon takeover <id>` 提示。

### F-CLI-011-b 远程继续任务

**Given** 一个等待人工接管的子任务  
**When** 执行 `platoon takeover <id> continue <指示> --url <url> --token <token> --json`  
**Then** 退出码为 `0`，任务离开 `awaiting_human` 并按指示继续；组织随后可正常推进。

### F-CLI-011-c 远程人工交付与取消

**Given** 一个等待人工接管的子任务  
**When** 执行 `platoon takeover <id> deliver '{"artifact": "..."}'` 或
`platoon takeover <id> cancel`  
**Then** 交付时任务进入 `succeeded` 并把 payload 记录为结果，取消时任务进入 `cancelled`；
两种情况都会从 `GET /approvals` 中移除。

### F-CLI-011-d 缺少 payload

**Given** `continue` 或 `deliver` 决策  
**When** 执行 `platoon takeover <id> <decision>` 但没有 payload  
**Then** 命令在发起网络请求前以退出码 `2` 失败，stderr 说明需要 payload，不打印 traceback。

### F-CLI-011-e 服务端契约错误与连接失败

**Given** 未知任务、非待审批任务、错误令牌或无法连接的服务地址  
**When** 执行远程审批命令  
**Then** 服务端错误码（如 `unknown_task` / `invalid_state` / `unauthorized` /
`task_already_ended`）原样输出并带修复提示，退出码按错误码目录映射；连接失败输出
`cli_error` 与退出码 `1`，不打印 traceback。

### F-CLI-011-f 参数校验

**Given** 非 http(s) 的 `--url`、非正的 `--timeout` 或未知 `decision`  
**When** 执行远程审批命令  
**Then** 在 argparse 阶段以退出码 `2` 失败，提示指向对应子命令帮助，不发起网络请求。

### F-CLI-011-g 以指定成员身份接管

**Given** 一个包含多个成员、且有任务等待人工接管的运行中服务

**When** 执行 `platoon takeover <id> <decision> ... --as <member>`

**Then** 请求体携带 `actor`，服务端按该成员校验权限并写审计；未定义成员或越权成员返回稳定错误码，
退出码按错误码目录映射，CLI 不打印 traceback。

### F-CLI-011-h 人类可读的审批下一步

**Given** 运行中服务里有一个等待人工接管的任务

**When** 执行 `platoon approvals` 且不带 `--json`

**Then** 输出任务 ID、状态、打回次数、原因摘要与 `continue` / `deliver` / `cancel` 的可执行命令，
并提示可用 `--as <成员>` 归因到具体成员；`--json` 输出保持原始字段不变。
