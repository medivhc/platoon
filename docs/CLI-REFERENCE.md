# CLI 参考（自动生成）

本文件由 `python tools/cli_reference.py --write` 从 CLI 解析器生成，
`python tools/cli_reference.py --check` 在 CI 与 `scripts/check.sh` 中校验；
请勿手改，改动请落在 `src/platoon/cli_parser.py` 后重新生成。

当前共 **18** 个子命令、**80** 个子命令级选项。
每个子命令的 `--help` 输出与本页一致；错误码目录见 `platoon errors --json`。

## 全局选项

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--version` | — | — | 打印版本号并退出 |
| `-h`, `--help` | — | — | 打印帮助；`platoon <命令> --help` 打印子命令帮助 |

## 子命令总览

| 子命令 | 用途 |
| --- | --- |
| `accept` | 接受成员邀请 |
| `approvals` | 查看运行中服务的待审批任务 |
| `audit` | 查询审计日志（仅 owner/admin） |
| `compare` | 用同一份录制对比配置变更的影响 |
| `errors` | 列出稳定错误码与退出码 |
| `invitations` | 列出成员邀请 |
| `invite` | 邀请一名成员 |
| `members` | 列出组织成员（支持筛选与分页） |
| `permissions` | 显示角色权限矩阵 |
| `remove` | 移除成员 |
| `replay` | 确定性回放一份录制 |
| `revoke` | 撤销成员邀请 |
| `role` | 修改成员角色（仅 owner） |
| `run` | 启动一个组织 |
| `serve` | 启动 HTTP / webhook 渠道 |
| `takeover` | 对运行中的 HTTP 服务执行人工接管 |
| `template` | 从内置模板生成组织声明 |
| `validate` | 校验组织声明 |

## `accept`

- 用途：接受成员邀请

```text
platoon accept SPEC TOKEN [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `SPEC` | 必填；组织声明 |
| `TOKEN` | 必填；邀请 token |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--record-dir` | `RECORD_DIR` | `recordings` | — |
| `--as` | `MEMBER` | — | 以哪个成员身份执行 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |

## `approvals`

- 用途：查看运行中服务的待审批任务

```text
platoon approvals [选项]
```

无位置参数。

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--url` | `URL` | `http://127.0.0.1:8080` | 运行中 platoon serve 的地址；默认读取 PLATOON_API_URL 或 http://127.0.0.1:8080 |
| `--token` | `TOKEN` | — | 共享访问令牌；默认读取 PLATOON_API_TOKEN，未设置则不发送鉴权头 |
| `--timeout` | `SECONDS` | `10.0` | HTTP 请求超时秒数；默认 10 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |

## `audit`

- 用途：查询审计日志（仅 owner/admin）

```text
platoon audit SPEC [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `SPEC` | 必填；组织声明 |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--record-dir` | `RECORD_DIR` | `recordings` | — |
| `--as` | `MEMBER` | — | 以哪个成员身份执行 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |
| `--action` | `ACTION_FILTER` | — | 按动作过滤 |
| `--actor` | `ACTOR_FILTER` | — | 按操作成员过滤 |
| `--target` | `TARGET` | — | 按目标过滤 |
| `--outcome` | `ok` / `denied` / `rejected` | — | 按结果过滤 |
| `--since` | `SINCE` | — | 只显示该 ISO 8601 时间之后的条目 |
| `--limit` | `LIMIT` | — | 最多返回最近 N 条；必须是正整数 |

## `compare`

- 用途：用同一份录制对比配置变更的影响

```text
platoon compare RECORDING [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `RECORDING` | 必填；基线录制文件 |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--org` | `SPEC` | — | 候选组织声明；默认用录制中的声明 |
| `--script` | `SCRIPT` | — | 候选 scripted 回合脚本；默认沿用录制回合 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |

## `errors`

- 用途：列出稳定错误码与退出码

```text
platoon errors [选项]
```

无位置参数。

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--category` | `spec` / `model` / `task` / `knowledge` / `tool` / `recording` / `channel` / `member` / `cli` | — | 只看某个分类 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |

## `invitations`

- 用途：列出成员邀请

```text
platoon invitations SPEC [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `SPEC` | 必填；组织声明 |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--record-dir` | `RECORD_DIR` | `recordings` | — |
| `--as` | `MEMBER` | — | 以哪个成员身份执行 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |
| `--status` | `pending` / `accepted` / `revoked` / `expired` | — | — |

## `invite`

- 用途：邀请一名成员

```text
platoon invite SPEC NAME [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `SPEC` | 必填；组织声明 |
| `NAME` | 必填；被邀请成员名 |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--record-dir` | `RECORD_DIR` | `recordings` | — |
| `--as` | `MEMBER` | — | 以哪个成员身份执行 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |
| `--role` | `owner` / `admin` / `member` | `member` | — |
| `--ttl` | `SECONDS` | — | 邀请有效期秒数；必须是有限正数且不超过可表示范围 |

## `members`

- 用途：列出组织成员（支持筛选与分页）

```text
platoon members SPEC [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `SPEC` | 必填；组织声明 |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--record-dir` | `RECORD_DIR` | `recordings` | — |
| `--as` | `MEMBER` | — | 以哪个成员身份执行 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |
| `--role` | `owner` / `admin` / `member` | — | 只显示指定角色 |
| `--query` | `TEXT` | — | 按成员名或显示名模糊筛选 |
| `--limit` | `LIMIT` | — | 每页数量；必须是正整数 |
| `--offset` | `OFFSET` | — | 从第 N 个成员开始；必须是非负整数 |

## `permissions`

- 用途：显示角色权限矩阵

```text
platoon permissions SPEC [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `SPEC` | 必填；组织声明 |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--record-dir` | `RECORD_DIR` | `recordings` | — |
| `--as` | `MEMBER` | — | 以哪个成员身份执行 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |

## `remove`

- 用途：移除成员

```text
platoon remove SPEC NAME [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `SPEC` | 必填；组织声明 |
| `NAME` | 必填；成员名 |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--record-dir` | `RECORD_DIR` | `recordings` | — |
| `--as` | `MEMBER` | — | 以哪个成员身份执行 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |

## `replay`

- 用途：确定性回放一份录制

```text
platoon replay RECORDING [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `RECORDING` | 必填；要回放的录制文件 |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--task` | `ID` | — | 只输出指定任务，可重复 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |

## `revoke`

- 用途：撤销成员邀请

```text
platoon revoke SPEC TOKEN [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `SPEC` | 必填；组织声明 |
| `TOKEN` | 必填；邀请 token |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--record-dir` | `RECORD_DIR` | `recordings` | — |
| `--as` | `MEMBER` | — | 以哪个成员身份执行 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |

## `role`

- 用途：修改成员角色（仅 owner）

```text
platoon role SPEC NAME ROLE [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `SPEC` | 必填；组织声明 |
| `NAME` | 必填；成员名 |
| `ROLE` | 必填；— |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--record-dir` | `RECORD_DIR` | `recordings` | — |
| `--as` | `MEMBER` | — | 以哪个成员身份执行 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |

## `run`

- 用途：启动一个组织

```text
platoon run SPEC [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `SPEC` | 必填；组织声明 YAML 路径 |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--script` | `SCRIPT` | — | scripted 回合脚本（YAML/JSON） |
| `--record-dir` | `RECORD_DIR` | `recordings` | 录制输出目录，默认 recordings |
| `--submit` | `GOAL` | — | 启动后立即下发一个目标 |
| `--acceptance` | `ACCEPTANCE` | `` | 目标的验收标准 |
| `--to` | `ROLE` | — | 目标交给哪个角色；使用 --submit 时必填 |
| `--priority` | `INT` | `0` | 任务优先级，整数，数值越大越先执行；默认 0 |
| `--deadline` | `ISO_TIME` | — | 任务截止时间（ISO 8601，如 2026-12-22T08:00:00Z）；同级任务更早截止优先 |
| `--wait` | `SECONDS` | — | 等待任务的秒数；默认 5 秒，必须是有限非负数 |
| `--wait-state` | `accepted` / `awaiting_human` / `cancelled` / `degraded` / `delivered` / `failed` / `running` / `succeeded` | — | 等待任务进入的状态，可重复 |
| `--export` | `EXPORT` | — | 退出前导出录制 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |
| `--as` | `MEMBER` | — | 以哪个成员身份进入 shell |

## `serve`

- 用途：启动 HTTP / webhook 渠道

```text
platoon serve SPEC [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `SPEC` | 必填；组织声明 YAML 路径 |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--script` | `SCRIPT` | — | scripted 回合脚本（YAML/JSON） |
| `--record-dir` | `RECORD_DIR` | `recordings` | 录制输出目录，默认 recordings |
| `--host` | `HOST` | `127.0.0.1` | 监听地址，默认 127.0.0.1 |
| `--port` | `PORT` | `8080` | 监听端口（0-65535）；0 表示由系统分配 |
| `--token` | `TOKEN` | — | 共享访问令牌；默认读取 PLATOON_API_TOKEN，未设置则不鉴权 |
| `--export` | `EXPORT` | — | 退出前导出录制 |
| `--json` | — | 关闭 | 启动信息以 JSON 输出 |

## `takeover`

- 用途：对运行中的 HTTP 服务执行人工接管

```text
platoon takeover TASK_ID DECISION [PAYLOAD...] [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `TASK_ID` | 必填；任务 ID |
| `DECISION` | 必填；接管决策：继续、人工交付或取消 |
| `PAYLOAD...` | 可重复（0 个或多个）；continue 的指示文本，或 deliver 的 JSON；可写多个词 |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--as` | `MEMBER` | — | 以哪个组织成员身份接管；省略时由服务端使用默认 owner |
| `--url` | `URL` | `http://127.0.0.1:8080` | 运行中 platoon serve 的地址；默认读取 PLATOON_API_URL 或 http://127.0.0.1:8080 |
| `--token` | `TOKEN` | — | 共享访问令牌；默认读取 PLATOON_API_TOKEN，未设置则不发送鉴权头 |
| `--timeout` | `SECONDS` | `10.0` | HTTP 请求超时秒数；默认 10 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |

## `template`

- 用途：从内置模板生成组织声明

```text
platoon template [NAME] [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `[NAME]` | 可选；模板名；省略时必须使用 --list |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--list` | — | 关闭 | 列出内置模板 |
| `--output` | `PATH` | — | 写入文件路径；省略时把声明输出到标准输出（不自动创建父目录） |
| `--force` | — | 关闭 | 目标文件已存在时覆盖 |
| `--json` | — | 关闭 | 以 JSON 输出结果 |

## `validate`

- 用途：校验组织声明

```text
platoon validate SPEC [选项]
```

| 位置参数 | 说明 |
| --- | --- |
| `SPEC` | 必填；组织声明 YAML 路径 |

| 选项 | 取值 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--json` | — | 关闭 | 以 JSON 输出结果 |

## 退出码

| 退出码 | 含义 | 登记错误码数 |
| --- | --- | --- |
| `0` | 成功 | — |
| `1` | 本地 / IO 错误（`cli_error`、`file_not_found`） | 2 |
| `2` | 契约错误或参数错误（`invalid_*`、`permission_denied` 等） | 33 |
| `3` | `--wait` 等待超时（`timeout`） | 1 |
| `130` | 人工中断（`interrupted`） | 1 |

`platoon errors --json` 的每条记录都带 `code` / `category` / `exit_code` / `http_status` / `scope` / `summary`，脚本应按 `code` 而不是提示文案分支。

## 环境变量

| 变量 | 作用 |
| --- | --- |
| `PLATOON_API_URL` | `platoon approvals` / `platoon takeover` 的默认服务地址 |
| `PLATOON_API_TOKEN` | `serve` 与远程命令的共享访问令牌；未设置则不鉴权 |
| `PLATOON_PENDING` | 设为 `xfail` 时把未实现用例记为 xfail（CI 使用） |
