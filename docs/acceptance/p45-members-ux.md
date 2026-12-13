# P45 成员管理完整闭环验收记录

- 分支：`p45-members-ux`
- 基线：`origin/main@64d16d5`（含 P44 邀请 TTL 查询与 P43 文档一致性）
- 对应功能点：`F-MEMBER-001` / `F-MEMBER-003` / `F-MEMBER-004` / `F-MEMBER-005`
- 日期：2026-12-13

## 1. 目标

把成员管理从“命令可用”推进到“完整产品闭环”：

1. 邀请接受页端到端流程：浏览器打开 token 链接、查看邀请、接受，并正确展示过期/已接受/已撤销；
2. 角色变更审计日志：成功、越权与最后 owner 保护都可按 `member.role` 查询；
3. 成员列表分页与筛选：CLI 与 HTTP 渠道共用 `items` / `total` / `next_offset` 契约；
4. 对应集成测试与用户文档。

本轮不改变既有权限矩阵、错误码或退出码；`members()` 无参数时仍返回原有成员映射，保持兼容。

## 2. 交付

### 2.1 邀请接受页（F-MEMBER-003）

| 路由 | 行为 |
| --- | --- |
| `GET /invitations/<token>` | 浏览器返回 HTML 接受页；`Accept: application/json` 或 `?format=json` 返回邀请 JSON |
| `POST /invitations/<token>/accept` | 表单提交成功 `303` 跳回接受页；JSON 客户端返回成员对象 |

- 页面展示组织、成员名、角色、邀请人、创建/过期时间，以及 `pending` / `accepted` / `expired` / `revoked`
  四种状态和下一步建议。
- 邀请 token 本身是凭证，接受页不需要 Bearer 令牌；`/members` 与任务接口仍按 `serve --token` 鉴权。
- 过期 POST 返回 `410 invitation_expired`；已接受/已撤销返回 `409 invitation_not_pending`；未知 token
  返回 `404 invitation_not_found`。
- 页面字段全部 HTML 转义；响应带 `Cache-Control: no-store`、`X-Content-Type-Options: nosniff` 与
  `Content-Security-Policy`；服务日志把 token 脱敏为 `/invitations/<redacted>`。
- `invite` / `invitations` 的返回增加 `accept_path`，可直接拼到服务地址。

### 2.2 角色变更审计（F-MEMBER-004）

- 成功：`action=member.role`、`outcome=ok`、`detail={from, to}`。
- 越权：`outcome=denied`，保留操作者角色并增加 `detail.requested_role`。
- 最后 owner 保护：`outcome=rejected`，`detail={from, to}`，状态不变。
- 非法角色：`invalid_role`，同时写 `outcome=rejected` 与 `requested_role` / `from`。
- CLI：`platoon audit org.yaml --as <owner> --action member.role --outcome ok|denied|rejected --json`。

### 2.3 成员列表分页与筛选（F-MEMBER-001）

- `MemberRegistry.members_page()` / `Org.members_page()`：
  - `role`：`owner` / `admin` / `member`；
  - `query`：不区分大小写匹配成员名或 `display_name`；
  - `limit` / `offset`：正整数与非负整数；
  - 返回 `items` / `total` / `limit` / `offset` / `next_offset`。
- CLI：
  ```bash
  platoon members org.yaml --role admin --limit 20 --offset 0 --json
  platoon members org.yaml --query ali --as alice --json
  ```
  不传筛选/分页参数时仍返回原有成员映射，兼容既有脚本。
- HTTP：`GET /members?role=&query=&limit=&offset=`；非法参数返回 `400 invalid_request`。

## 3. 回归测试

新增 `tests/cli/test_p45_members_ux.py`（15 条）：

- 接受页 HTML 详情、表单接受 `303`、接受后成员入册；
- JSON 客户端查询与接受；
- 过期 `410`、撤销 `409`、未知 token `404`；
- HTML 字段转义、token 日志脱敏、`accept_path` 输出；
- 角色变更成功 / 越权 / 最后 owner 保护的审计查询；
- 成员按角色、成员名/显示名筛选，`limit` / `offset` 分页，非法参数退出码 2；
- HTTP `/members` 分页筛选与非法参数。

`tests/unit/test_membership.py` 增加 3 条：`members_page` 筛选/分页/非法参数、邀请有效状态与
`accept_path`、非法角色审计。`tests/cli/test_http_api.py` 增加 1 条：`/members` 在配置令牌时
要求鉴权，并返回分页信封。

## 4. 验证

```bash
PLATOON_PENDING=xfail pytest tests -q
# 520 passed, 4 skipped

pytest tests -q
# 520 passed, 4 skipped

pytest tests/cli/test_p45_members_ux.py tests/unit/test_membership.py -q
# 42 passed

ruff check src tests
# All checks passed!

ruff format --check src tests
# 103 files already formatted

mypy
# Success: no issues found in 40 source files

python tools/check_trace.py
# 功能点 83 个，其中 MVP 49 个；已有测试覆盖的 MVP：49/49

python tools/check_version.py
# version: 1.0.0
```

跳过项仍为 3 条 Windows/PowerShell 专用用例与 1 条 `platoon.api` 自检。

## 5. 兼容性与边界

- 未传筛选/分页参数时 `members()` 与 `platoon members --json` 的既有输出不变。
- 邀请接受页只读取 URL 中的 token，不引入 cookie/session；token 仍是唯一凭证。
- 页面本身不暴露成员列表或审计内容；成员管理仍由 CLI/权限矩阵保护。
- HTTP 渠道仍以共享令牌标识调用方，成员列表分页使用默认 owner 视角；按成员身份的细粒度 HTTP
  鉴权不在本轮范围。
- `members.json` / `members.audit.jsonl` 格式未变；新增的 `accept_path` 只出现在对外返回，不落盘。
