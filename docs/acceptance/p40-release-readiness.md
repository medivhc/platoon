# P40 发布就绪验收

- 分支：`p40-release-readiness`（基线 `origin/main@a5225ea`，p37/p38/p39 已合入）
- 日期：2026-12-13
- 环境：Linux x86_64；Python 3.12.11；pytest 9.2.0；ruff 0.17.7；mypy 2.4.1
- 结论：**通过**。pip 引导用例在无网络/无 uv 沙箱中可跳过，其余用例全绿；
  CHANGELOG 恢复 P38 条目并补齐 P37~P40 记录；README 与用户指南计数更新为实测值。

## 1. 沙箱 pip bootstrap 适配

`tests/release/test_install_release.py` 新增模块级标记：

```python
requires_pip_bootstrap_env = pytest.mark.skipif(
    not _network_available(),
    reason="离线沙箱：pip bootstrap 回归需要真实网络或 uv；设置 PLATOON_SKIP_NETWORK_TESTS=1 可显式跳过",
)
```

`_network_available()` 的判定顺序：

1. `PLATOON_SKIP_NETWORK_TESTS=1` → 直接跳过（显式开关）；
2. PATH 中存在 `uv` → 运行（uv 可离线完成 pip/包安装）；
3. 能连接 `bootstrap.pypa.io:443` → 运行；
4. 否则跳过。

标记覆盖 3 个依赖真实环境的用例：

| 用例 | 依赖 |
| --- | --- |
| `test_pip_bootstrap_prefers_uv_and_does_not_need_ensurepip` | 真实 venv + uv get-pip 引导 |
| `test_pip_bootstrap_falls_back_to_get_pip_when_uv_fails` | 真实 venv + get-pip 回退 |
| `test_install_script_reuses_an_existing_venv_without_reinstalling` | 真实 `pip install .`（构建依赖） |

`test_pip_bootstrap_reports_an_actionable_error_when_all_paths_fail` 使用本地假 uv 与不存在的
`file://` get-pip，完全离线可跑，因此不加跳过标记。

## 2. CHANGELOG 核对

p39 合并时覆盖了 p38 的 CHANGELOG 条目。本轮恢复：

- `改进 / README 用户旅程重排（P38）`：README 旅程重排、`team-org.yaml`、子命令示例。
- 保留 p39 审计持久化性能、p37 回归补测条目。
- 新增 `测试 / P40 发布就绪`，记录跳过标记与显式开关。

## 3. 验证

```bash
# 有网络/uv：全量
PYTHONPATH=src uv run --extra dev -p 3.12 pytest tests -q
# 435 passed, 4 skipped

# 模拟离线沙箱：显式跳过 3 条 pip 引导用例
PLATOON_SKIP_NETWORK_TESTS=1 PYTHONPATH=src uv run --extra dev -p 3.12 pytest tests -q
# 432 passed, 7 skipped

uv run --extra dev -p 3.12 ruff check .
uv run --extra dev -p 3.12 ruff format --check .
uv run --extra dev -p 3.12 mypy
```

README 与 `docs/USER-GUIDE.md` 的当前预期从 `420 passed, 4 skipped` 更新为
`435 passed, 4 skipped`（有网络/uv 的默认环境）。

## 4. 边界

- 未修改稳定错误码、退出码或安装器行为，仅调整测试可运行条件与文档。
- 跳过仅发生在“无网络且无 uv”或显式设置 `PLATOON_SKIP_NETWORK_TESTS=1` 时；
  有 uv 或网络的 CI 仍执行全部用例。
- 未修改 `main`；所有变更位于 `p40-release-readiness` 分支。
