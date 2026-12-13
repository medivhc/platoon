# INTEGRATION.md — 15 项目组合蓝图与自举闭环（Integration Epic W-I1~I5）

## 目标
用 15 个项目自己的服务跑通一次完整自举闭环：platoon 编排 -> agent-runtime 执行 -> tracekit 全链路 trace -> floweye 指标聚合 -> watchtower-go 巡检 -> nexus-ui 驾驶舱 -> 异常回写 platoon 重派。

## 分阶段（I-序工作包）
- I1 编排自举（platoon + agent-runtime）：platoon 组织声明把 agent-runtime 作为执行引擎；录制回放带 tracekit 事件；验收=一次 run 全程 trace 可查。
- I2 标准接口（全部项目）：每项目暴露三件套 —— /healthz（liveness）、/metrics（Prom 文本或 JSON）、tracekit NDJSON 端点（或落盘路径约定）；统一 /version。无端口冲突约束：各服务注册表 docs/integration-registry.md（本仓维护）。
- I3 驾驶舱（nexus-ui）：聚合各项目 healthz/metrics/trace 尾部，出统一看板；可从看板触发 platoon 重派。
- I4 巡检闭环（watchtower-go）：定时探测 registry 全部服务；异常 -> 调 platoon API 触发重派工作包。
- I5 网络全家桶（tun-cake/fwdstack/quicktunnel/certwarden/certmesh/logboat/gopaste/cake-control）：隧道建立->分流->证书自动签发与 mesh 分发->审计日志->内容暂存分享，一条链路演示 + tracekit 串联定位一次注入故障。

## 组合接口要求（进各仓 issue 验收）
1. /healthz 返回 {ok,status,uptime,version}
2. /metrics 至少含 requests_total、errors_total、latency_ms_p99
3. tracekit 接入（Go 项目直接依赖 medivhc/tracekit；非 Go 项目约定 NDJSON 文件格式）
4. 配置统一走环境变量，前缀 PLTN_（platoon-native）
5. Windows/Android 支持不变（W-40 线并行，不合并验收）

## 验收定义（G-INT）
watchtower-go 注入一次模拟故障，链路：探测发现 -> trace 定位 -> platoon 重派 -> 修复 -> nexus-ui 全程可见。闭环通过即 Epic 完成。
