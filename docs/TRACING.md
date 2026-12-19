# tracekit 接入与埋点

platoon 使用 tracekit 官方 Python embed SDK（`sdk/python/tracekit_embed`，v0.2）
输出与 Go tracer 相同的 NDJSON 事件，可直接用 `tracekit query/stats/tail` 查询。

## 开启

默认关闭：不创建文件、不启动后台线程。生产按 tracekit 的 project 目录约定，
把事件写到 `<trace-root>/platoon/`：

```bash
PLATOON_TRACE_DIR=/var/log/tracekit/platoon \
PLATOON_TRACE_LEVEL=info \
platoon run org.yaml --script turns.yaml --submit "交付登录功能" --to pm
```

只设置 `PLATOON_TRACE=on` 而不给目录时，`platoon run` / `api.launch` 会把 NDJSON
落到本次运行的录制目录下：`<record-dir>/trace/`。显式的 `PLATOON_TRACE_DIR` /
`PLATOON_TRACE_PATH` 优先。

环境变量（新前缀 `PLTN`，历史 `PLATOON` 保持兼容；同一变量两者同时存在时 `PLTN` 优先）：

| 变量 | 含义 |
| --- | --- |
| `PLATOON_TRACE=on` | 开启埋点；未显式给目录时写入 `<record-dir>/trace/` |
| `PLATOON_TRACE_DIR` | NDJSON 分段目录；优先级最高 |
| `PLATOON_TRACE_PATH` | NDJSON 文件路径（取父目录），与 `_DIR` 二选一 |
| `PLATOON_TRACE=off` | 显式关闭（`0/false/no/disabled` 同义） |
| `PLATOON_TRACE_LEVEL` | `trace/debug/info/warn/error/fatal` |
| `PLATOON_TRACE_CAPACITY` | ring 容量 |
| `PLATOON_TRACE_SEGMENT_BYTES` | 单段大小 |
| `PLATOON_TRACE_FLUSH` | 后台刷盘间隔，如 `100ms` |
| `PLATOON_TRACE_SERVICE` | service 名，默认 `platoon` |

上表变量都支持把 `PLATOON_` 换成 `PLTN_`（例如 `PLTN_TRACE_DIR`、`PLTN_TRACE_LEVEL`）；
没有设置任何 `PLTN_TRACE*` 时继续按 `PLATOON_TRACE*` 解析。

埋点失败不会影响业务：环境变量拼错、目录不可写或 SDK 初始化失败时只禁用
埋点，`api.launch` 和任务执行继续；修正配置后可在同一进程内重新初始化。
热路径只做编码和入 ring，磁盘写入由 tracekit 后台线程完成，不阻塞任务执行。

程序内也可以显式初始化：

```python
from platoon import api

api.configure_tracing(directory="./out/platoon", service="platoon")
org = api.launch("org.yaml", model=model, record_dir="./recordings")
# ...
org.stop()
api.shutdown_tracing()  # 发 lifecycle.stop，flush 并关闭
```

`shutdown_tracing()` 可重复调用；也可以在退出前用 `api.flush_tracing()`
只刷盘不关闭。

## 事件集

至少覆盖三类关键事件：

| 类别 | 事件 | 级别 | 常用 kv |
| --- | --- | --- | --- |
| pipeline 阶段 | `pipeline.stage.start` / `pipeline.stage.end` | info | `stage`, `task`, `role`, `to`, `dur` |
| worker 派工 | `task.dispatch` | info | `task`, `parent`, `source`, `target`, `goal_len` |
| worker 收工 | `task.deliver` | info | `task`, `parent`, `by`, `result`, `next_state` |
| 验收结果 | `acceptance.result` | info / warn | `task`, `result`, `by`, `rejections`, `next_state`, `reason` |
| 引擎检查 | `engine.check.start` / `engine.check.end` | info / warn | `engine`, `provider`, `model`, `status` |
| 引擎调用 | `engine.call.start` / `engine.call.end` | info / warn | `engine`, `provider`, `model`, `workspace`, `status`, `trace`, `cost`, `duration_s` |
| 进程生命周期 | `lifecycle.start` / `lifecycle.stop` | info | `service`, `version`, `pid` |
| 重派任务 | `platoon.redispatch` | info | `work_package`, `reason`, `service`, `detail`, `task`, `result` |

阶段名（低基数）：`submit`（人类下发）、`dispatch`（委派）、`acceptance`
（验收/打回）、`agent.turn`（某个 agent 处理一次事件）。

## 外部执行引擎的 trace

组织声明配置 `engine` 后，非 `scripted` 角色的决策由 agent-runtime 执行：

```yaml
engine:
  type: agent-runtime
  url: http://127.0.0.1:7419
  provider: openai
  token_env: AGENT_RUNTIME_TOKEN
  workspace: ./agent-workspace
  trace_dir: /var/log/tracekit/agent-runtime
```

`engine.trace_dir` 指向 agent-runtime 的 tracekit NDJSON 目录。每次引擎调用返回的
`X-Trace-Id` 会写入该次模型调用记录的 `engine.trace_id`，和 platoon 自己的 trace id
一起保留在录制里。引擎未返回 trace 标识时该字段为空，不影响任务结果。

## 录制里的 trace 索引

导出录制时，`trace` 字段汇总本次运行的 trace 索引（F-REC-004）：

```json
{
  "trace": {
    "sources": {
      "platoon": {"directory": "...", "files": ["..."], "events": 42, "trace_ids": ["..."]},
      "engine": {"directory": "...", "files": ["..."], "events": 18, "trace_ids": ["..."]}
    },
    "events": [
      {"event": "pipeline.stage.start", "origin": "platoon", "trace": "..."},
      {"event": "turn.finish", "origin": "engine", "trace": "..."}
    ]
  }
}
```

`events` 是 platoon 与引擎 NDJSON 的合并视图，每条事件带 `origin`；读取失败、目录不存在
或没有开启 trace 时索引为空，录制导出仍然成功。原始 NDJSON 文件不被修改，可继续用
`tracekit query --dir <directory>` 按 `trace_ids` 查询完整事件链。

## HTTP trace 尾部端点（I2）

`platoon serve` 提供 `GET /api/trace/tail?lines=200`，返回当前 trace 目录最近 N 条
NDJSON（`text/plain`，1–5000 行）。未开启 trace 或目录不存在时返回 `200` 空文本，
不报错；配置 `--token` / `PLTN_API_TOKEN` 后该端点与 `/metrics` 一样要求 Bearer 令牌。
I3 的 nexus-ui 通过 `docs/integration-registry.md` 的 `trace: /api/trace/tail` 抓取它。

## 查询

```bash
tracekit stats --dir ./out/platoon --by event --top 20
tracekit query --dir ./out/platoon --event 'pipeline.stage.*'
tracekit query --dir ./out/platoon --event 'task.dispatch'
tracekit query --dir ./out/platoon --event 'task.deliver'
tracekit query --dir ./out/platoon --event 'acceptance.result' --kv 'result=rejected'
tracekit tail --dir ./out --project platoon --level warn --json
```

所有事件共享进程根 span 的 trace id，因此 `tracekit query` 可以按 trace
把一次运行串起来；`pipeline.stage.end` 的 `dur` 是纳秒。

## 实现位置

- `src/platoon/tracing.py`：tracer 生命周期、stage/emit 封装；默认 no-op。
- `src/platoon/org.py`：人类 `submit` 的 stage 与 `task.dispatch`。
- `src/platoon/actions.py`：委派、收工、验收/打回的 stage 与事件。
- `src/platoon/agent.py`：`agent.turn` stage。
- `src/platoon/api.py` / `cli.py`：初始化、运行目录默认值、关闭与降级。

SDK 以 vendored fallback 放在 `src/platoon/_vendor/tracekit_embed/`（上游 v0.2.0），
安装真正的 `tracekit_embed` 时优先使用已安装版本。升级方式见该目录下的
`VENDORED.md`。

## 测试

```bash
pytest tests/e2e/test_tracing.py -q
```

测试会把 trace 写到 pytest 临时目录，关闭 tracer 后直接读取 NDJSON，断言
`pipeline.stage.*`、`task.dispatch`、`task.deliver`、`acceptance.result`
至少四类事件存在，且都属于同一个 trace。另有测试覆盖：

- 只设置 `PLATOON_TRACE=on` 时默认写到运行目录的 `trace/`；
- 坏环境变量或 tracer 初始化失败时静默禁用，不拖垮启动，且修正后可重试；
- `tests/e2e/test_integration_engine.py` 覆盖外部引擎决策、启动失败、运行期失败
  隔离、引擎 trace 标识，以及录制中 platoon / 引擎 trace 的合并索引。
