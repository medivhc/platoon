# HTTP 审批接管成员身份场景（Given / When / Then）

> 本文件记录 F-COMM-004 中“以哪个组织成员身份接管”的外部行为。HTTP 接管默认使用
> 默认 owner，保持既有客户端兼容；需要审计到具体成员时显式声明 `actor`。

## 公共背景

组织由 `platoon serve` 托管，声明 `alice`（owner）、`bob`（admin）与 `carol`（member）。
所有请求带共享 Bearer 令牌；任务已进入 `awaiting_human`。

---

### F-COMM-004-f 显式成员身份接管并写入审计

**Given** 一个等待人工接管的子任务  
**When** 客户端在接管请求体中声明 `actor: "bob"` 并给出合法决策  
**Then** 接管成功，`bob` 的权限被检查，审计日志的 `task.takeover` 记录操作者为 `bob`。

### F-COMM-004-g 成员身份非法或越权

**Given** 同一个等待接管的子任务  
**When** `actor` 不是字符串  
**Then** 返回 `400 invalid_request`，任务状态不变。  
**When** `actor` 是未定义成员  
**Then** 返回 `404 member_not_found`，任务状态不变。  
**When** `actor` 是仅有 member 角色的成员  
**Then** 返回 `403 permission_denied`，任务状态不变且写入拒绝审计。  
**When** 省略 `actor`  
**Then** 按默认 owner 执行，既有客户端行为不变。
