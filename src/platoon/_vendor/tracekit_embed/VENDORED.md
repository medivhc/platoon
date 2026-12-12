# tracekit_embed (vendored)

- 上游：`tracekit` 仓库 `sdk/python/tracekit_embed`
- 版本：`0.2.0`（上游提交 `2c54526`，2026-12-12）
- 原因：platoon 需要离线 CI 与零额外安装即可输出 tracekit NDJSON；上游尚未发布
  PyPI 包，因此按 tracekit `docs/integration-audit.md` 的 P0 建议做 vendored fallback。

`platoon.tracing` 会优先 `import tracekit_embed`；只有未安装时才回退到这里。
升级 tracekit 时请整目录替换，不要在上游副本里做业务修改。
