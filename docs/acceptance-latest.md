# 成员流端到端验收：邀请 → 接受 → 角色变更 → 分页筛选 → 审计查询

> 生成时间：2026-12-13 13:52:28 CST
> 分支 / 提交：`p49-parallel-e2e` / `65e82b8`
> 环境：Python 3.12.16，Linux 5.15.0-139-generic
> CLI：源码树 `python -m platoon`（PYTHONPATH=src）
> 命令：`python scripts/members_flow_e2e.py --source`
> 结论：**通过**（8/8）

## 验收阶段

| 阶段 | 用户操作 | 结果 | 证据 | 耗时 |
| --- | --- | --- | --- | --- |
| prepare | 写入组织声明并校验 owner/admin/member 名册 | 通过 | org=member-flow；roles=pm；成员=5（owner/admin/member） | 0.05s |
| serve | 启动 HTTP 服务并通过 /health 探活 | 通过 | http://127.0.0.1:35897；/health 200；org=member-flow；roles=['pm'] | 0.06s |
| invite | admin 签发邀请并检查 accept_path | 通过 | dave/grace 均 pending；JSON 查询 dave 为 pending，accept_path 可用 | 0.14s |
| accept | 浏览器打开接受页并以表单接受邀请 | 通过 | 接受页 200/HTML/no-store；表单接受 303 跳回页面；页面显示已接受；dave 入册 | 0.05s |
| role | owner 改角色、admin 越权被拒 | 通过 | dave member→admin；bob 以 admin 身份把 carol 改成 owner 被拒（permission_denied） | 0.14s |
| paging | 成员列表按角色/关键字筛选与分页 | 通过 | role=admin 2 人；limit/offset 首页 next=2、末页 null；显示名 zhang 命中 carol；HTTP 分页/筛选一致，非法 limit 返回 400 | 0.19s |
| audit | 查询 member.role 审计（成功/拒绝） | 通过 | dave member→admin（ok）；bob 越权改 carol（denied，requested_role=owner）；可按 outcome/target 过滤 | 0.09s |
| stop | 停止 HTTP 服务 | 通过 | 退出码=0；捕获 stderr 0 行 | 0.02s |

## 关键证据

| 检查项 | 实际结果 |
| --- | --- |
| 服务与探活 | `http://127.0.0.1:35897`，`/health` 返回 `member-flow` |
| 邀请 | dave/grace 均 `pending`，列表 `2` 条；dave token `inv_LBpF...` |
| 接受页 | `200` `text/html`，`no-store` |
| 表单接受 | `303` 跳回 `/invitations/<token>` |
| 接受后成员 | `dave` / `member` / invited_by `bob` |
| 角色变更 | `dave` → `admin`；名册同步 `admin` |
| 越权拒绝 | `carol` by `bob`：`permission_denied`，退出码 `2` |
| CLI 分页 | role=admin `2` 人；首页 `['alice', 'bob']`，next=`2`；末页 `['erin', 'frank']` |
| 筛选 | CLI `zhang` 命中 `1` 人；HTTP 命中 `1` 人 |
| HTTP 分页 | role=admin `2` 人，next=`1`；非法 limit=`400` |
| 角色审计 ok | `dave`：`member → admin` |
| 角色审计 denied | `carol`；`requested_role=owner`；actor=`bob` |
| 审计过滤 | outcome=ok + target=dave 命中 `1` 条 |
| 停止服务 | 退出码 `0`；stderr `0` 行 |

## 用户路径

以下是脚本实际执行的命令与服务地址（`<spec>` 为临时组织声明，`<record-dir>` 为临时录制目录，`<token>` 为邀请返回的 token）：

```bash
platoon validate <spec> --json
platoon serve <spec> --record-dir <record-dir> --port 0 --json
platoon invite <spec> dave --role member --as bob --record-dir <record-dir> --json
# 浏览器 GET http://127.0.0.1:<port>/invitations/<token>
# 浏览器 POST 表单 http://127.0.0.1:<port>/invitations/<token>/accept → 303
platoon members <spec> --query dave --record-dir <record-dir> --json
platoon role <spec> dave admin --as alice --record-dir <record-dir> --json
platoon role <spec> carol owner --as bob --record-dir <record-dir> --json  # 退出 2
platoon members <spec> --role admin --limit 2 --offset 0 --record-dir <record-dir> --json
platoon members <spec> --limit 2 --offset 4 --record-dir <record-dir> --json
platoon members <spec> --query zhang --record-dir <record-dir> --json
platoon audit <spec> --as alice --action member.role --json
platoon audit <spec> --as alice --action member.role --outcome ok --target dave --json
```

用户可见结果：接受页显示 `待接受`，表单接受后变为 `已接受`；dave 以 `member` 入册，改角色后名册变为 `admin`；admin 越权改 owner 返回 `permission_denied`；分页首页 `next_offset=2`、末页 `null`；审计能读出 `member → admin` 与拒绝原因。

## 复现

```bash
python scripts/members_flow_e2e.py --source     # 源码树 CLI
python scripts/members_flow_e2e.py --install    # 临时 venv 执行 install.sh
python scripts/members_flow_e2e.py --platoon .venv/bin/platoon
```

脚本在临时目录中创建 org.yaml、recordings 与服务进程，不会改写仓库里的示例或录制；
所有成员操作都通过真实 CLI 子进程完成，接受页通过 HTTP 请求验证。

本次验收总耗时：0.7s。

## 结论

- 邀请、浏览器接受与成员入册形成完整闭环，`invited_by` 能追溯到邀请人。
- 角色变更成功与越权拒绝都会写入 `member.role` 审计，可按 outcome/target 过滤。
- 成员列表在 CLI 与 HTTP 上使用同一份分页/筛选契约，非法 limit 返回 400。
- 报告生成在临时目录之外，不污染仓库示例；失败阶段也会保留在报告中。
