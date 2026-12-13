# P46 成员管理端到端验收：邀请 → 接受页 → 角色/审计 → 分页筛选 → 过期/撤销

> 生成时间：2026-12-14 06:57:57 CST
> 分支 / 提交：`p-next-accept` / `0ad1bf8`
> 环境：Python 3.13.5，Linux 5.15.0-139-generic
> CLI：`install.sh` 安装（/tmp/platoon-p46-members-582fr83u/venv）
> 命令：`python scripts/members_e2e.py --install`
> 结论：**通过**（8/8）

## 验收阶段

| 阶段 | 用户操作 | 结果 | 证据 | 耗时 |
| --- | --- | --- | --- | --- |
| prepare | 写入组织声明并校验 | 通过 | org=ga-members；roles=pm；成员=5（owner/admin/member） | 0.05s |
| serve | 启动 HTTP 服务并通过 /health 探活 | 通过 | http://127.0.0.1:43571；/health 200；org=ga-members；roles=['pm'] | 0.06s |
| invite | 签发待接受邀请（普通/过期/待撤销） | 通过 | dave/grace/heidi 已签发；JSON 查询 dave 为 pending；重复邀请 member_exists、非法角色/ttl 均退出 2 | 0.33s |
| accept | 浏览器接受页：查看邀请并以表单接受 | 通过 | 接受页 200/HTML/no-store；表单接受 303 跳回页面；页面显示已接受；dave 入册 | 0.05s |
| role | 角色变更：成功/越权/最后 owner 保护写入审计 | 通过 | dave member→admin；bob 越权改 carol 被拒（denied）；alice 降级唯一 owner 被拒（rejected）；未知成员/非法角色值与审计过滤均符合契约 | 0.35s |
| paging | 成员列表：CLI 与 HTTP 分页筛选 | 通过 | CLI role=admin 2 人；limit/offset 第一页 next_offset=2、末页 null；显示名 zhang 命中 carol；越界 offset/无命中查询返回空页；HTTP 分页与 limit=0/-1 的 400 校验一致 | 0.35s |
| states | 邀请状态：已接受 409、过期 410、撤销 409、未知 404 | 通过 | accepted→409；expired→410 且页面显示已过期；revoked→409 且页面显示已撤销；unknown→404；重复撤销 not_pending、未知撤销 not_found 均退出 2 | 1.41s |
| stop | 停止服务并检查邀请 token 未进入日志 | 通过 | 退出码=0；捕获 stderr 16 行，其中邀请请求 10 行；token 未出现，路径已脱敏为 /invitations/<redacted> | 0.02s |

## 关键证据

| 检查项 | 实际结果 |
| --- | --- |
| 服务与探活 | `http://127.0.0.1:43571`，`/health` 返回 `ga-members` |
| 邀请 | dave/grace/heidi 均 `pending`；dave JSON 查询 `pending` |
| 邀请边界 | 重复邀请 `member_exists`；非法角色 `invalid choice`；非法 ttl `大于 0` |
| 接受页 | `200` `text/html`，`no-store` |
| 表单接受 | `303` 跳回 `/invitations/<token>` |
| 接受后成员 | `dave` / `member` / invited_by `bob` |
| 角色审计 ok | `dave`：`member → admin` |
| 角色审计 denied | `carol`；`requested_role=owner`；actor=`bob` |
| 角色审计 rejected | `alice`：`owner → member` |
| 角色边界 | 未知成员 `member_not_found`；非法角色 `invalid choice` |
| CLI 分页 | role=admin `2` 人；首页 `['alice', 'bob']`，next=`2`；末页 `['erin', 'frank']` |
| 显示名筛选 | CLI 命中 `1` 人；HTTP 命中 `1` 人 |
| HTTP 分页 | role=member `3` 人，next=`2`；非法 limit=`400` |
| 分页边界 | CLI 越界 offset 返回 `0` 条 / total=`6`；无命中 total=`0`；HTTP 越界 `0` 条；负数 limit=`400` |
| 邀请状态 | 已接受 `409`；过期 `410`；撤销 `409`；未知 `404` |
| 撤销边界 | 重复撤销 `invitation_not_pending`；未知撤销 `invitation_not_found` |
| 日志脱敏 | 邀请请求日志 `10` 行，已脱敏 `True`，token 泄露 `False` |

## 复现

```bash
python scripts/members_e2e.py --source     # 快速：源码树 CLI
python scripts/members_e2e.py --install    # 完整：临时 venv 执行 install.sh
python scripts/members_e2e.py --platoon .venv/bin/platoon
```

脚本在临时目录中创建 org.yaml、recordings 与服务进程，不会改写仓库里的示例或录制；
所有成员操作都通过真实 CLI 子进程完成，邀请页通过 HTTP 请求验证。

本次验收总耗时：6.2s。

## 结论

- 邀请接受页覆盖浏览器表单与 JSON 查询，接受后成员立即可查。
- 重复邀请、非法角色与非法 ttl 都返回稳定错误码，不产生 traceback。
- 角色变更的成功、越权与最后 owner 保护都能按 `member.role` 追溯。
- 成员列表在 CLI 与 HTTP 上使用同一份分页/筛选契约，越界 offset 返回空页但保留总数。
- 已接受、过期、已撤销与未知 token 的 HTTP 状态稳定，重复/未知撤销返回稳定错误码。
- 服务日志未出现邀请 token。
