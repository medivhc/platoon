# P84 · I3/I4 重派入口验收记录（`p84-i3-redispatch`）

- 分支：`p84-i3-redispatch`（基于 `origin/main@b8d38b6`，独立 worktree）
- 日期：2026-12-19
- 对应 epic：`docs/INTEGRATION.md` 的 I3（nexus-ui 驾驶舱）/ I4（watchtower-go 巡检）
- 相关：`docs/integration-registry.md`

## 交付内容

- 新增 `POST /api/redispatch`（实现在 `src/platoon/httpapi.py` 与
  `src/platoon/redispatch.py`）：请求体 JSON 对象中 `work_package` 必须是非空字符串，
  可选 `reason`、`service`、`detail` 为非空/字符串字段，可选 `to` 指定承接角色；省略
  `to` 时交给组织声明中的根角色。
- 合法请求生成一条正常组织任务：目标保留工作包与故障上下文（原因 / 服务 / 详情），
  任务可经 `GET /tasks/<id>` 查询并参与录制回放；返回 `202` JSON，包含 `ok: true`、
  `redispatched: true`、规范化后的 `work_package` / `reason` / `service` / `detail` /
  `to`、`task` 与完整任务快照。
- 鉴权与错误语义沿用 HTTP 渠道：配置共享令牌后需 `Authorization: Bearer <token>` 或
  `X-Platoon-Token`；缺失/错误令牌返回 `401 unauthorized`（附 `WWW-Authenticate: Bearer`）。
  缺失/空白 `work_package`、非法 JSON、非对象请求体、字段类型错误返回
  `400 invalid_request`；未知 `to` 由组织校验返回 `400 unknown_agent`；`GET` / `PUT` 等
  非 POST 方法返回 `405 method_not_allowed` 与 `Allow: POST`；请求体超过 1 MiB 沿用
  `413 invalid_request`；限流等其它组织错误照常映射。
- 成功重派记录 `platoon.redispatch` tracekit 事件（`work_package`、`reason`、`service`、
  `detail`、`task`、`result=queued`），供 I2 trace 尾部 / I3 看板查询；HTTP 指标照常统计
  该请求。
- 与调用方约定对齐：
  - nexus-ui（I3）向 `PLATOON_REDISPATCH_URL` 转发 `{"work_package","reason"}`，附带
    `Bearer` 令牌（若配置），原样返回上游状态码与响应体；platoon 返回的 `202` 与 JSON
    可直接透传。
  - watchtower-go（I4）发送 `{"work_package","reason","service","detail"}`，附带
    `Bearer` 令牌；任何 2xx 视为成功，网络错误 / 429 / 5xx 按客户端策略重试。
- 附带修复：P83 合并遗留的 `tests/support/cli.py` 重复定义（`process_env` / `cli_env` /
  `free_port`）与 `project_version(root)` 默认参数缺失导致测试夹具递归/版本读取失败；
  恢复单一定义与 `root` 默认参数，测试断言语义不变。

## 验收用例

| 场景 | 用例 |
| --- | --- |
| 鉴权、GET 405、nexus-ui / watchtower 请求形状、默认根角色与 `to` 重派、任务执行与查询 | `tests/cli/test_http_api.py::test_F_COMM_004_redispatch_accepts_peers_and_turns_them_into_tasks` |
| 12 类非法请求、未知角色、PUT 405、失败请求不创建任务 | `tests/cli/test_http_api.py::test_F_COMM_004_redispatch_rejects_malformed_requests_without_creating_tasks` |

## 回归结果

- `PYTHONPATH=src .venv/bin/python -m pytest -q`：`818 passed, 5 skipped`（共 823 条收集）。
- `PYTHONPATH=src .venv/bin/python -m pytest tests/cli/test_http_api.py -q`：`29 passed`。
- `ruff check .`、`ruff format --check .`、`mypy`：通过。
- `tools/check_trace.py`：MVP 覆盖保持 `51/51`。
- `tools/check_docs.py --verify-count`、`tools/check_health.py`、
  `tools/check_cli_examples.py`：通过（`httpapi.py` 低于 1000 行健康上限）。

## 边界

- 工作包以组织任务形式落地，不引入新的持久化队列或外部中间件；重启恢复与普通任务一致，
  依赖现有 `record_dir` 机制。
- 本次只补齐 checkpoint I3/I4 调用的 platoon 上游端点；I5 的真实集群故障注入与全链路
  演示仍独立推进，不在本记录中声明 G-INT 全闭环通过。
- 不改变任务状态机、录制格式、错误码目录与版本号；不创建 tag、不直接修改或推送 `main`。
