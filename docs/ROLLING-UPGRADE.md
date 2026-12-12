# 滚动升级与回滚（F-REL-001）

`scripts/rolling_upgrade.py` 用文件系统布局管理多节点部署：每个节点有独立版本目录，
`current` 指向当前版本，`previous` 保留上一可用版本。升级逐个节点进行，切换前先做健康检查，
任一节点失败就把已经切换的节点自动回滚。

## 1. 目录布局

```text
<root>/
  node-a/
    releases/
      0.9.0/
      1.0.0/
    current -> releases/1.0.0
    previous -> releases/0.9.0
  node-b/
    ...
```

- `releases/<version>/` 可以是一个 venv（脚本安装 wheel 时创建），也可以是预先暂存的版本目录。
- `current` / `previous` 都是相对符号链接；切换使用临时链接 + `os.replace`，不会出现半切换状态。
- 脚本不会删除旧版本目录；回滚只是交换符号链接。

## 2. 升级

先构建 wheel：

```bash
python -m build
```

逐节点升级：

```bash
python scripts/rolling_upgrade.py upgrade \
  --root /srv/platoon \
  --version 1.0.0 \
  --wheel dist/platoon-1.0.0-py3-none-any.whl \
  --node node-a --node node-b
```

每个节点的流程：

1. 在 `releases/<version>/` 创建全新 venv 并安装 wheel；
2. 用健康检查命令验证新版本，默认 `{python} -m platoon --version`；
3. 把 `current` 原子切换到新版本，旧目标写入 `previous`；
4. 继续下一个节点。

省略 `--node` 时处理 `<root>` 下所有节点目录。`--json` 输出机器可读摘要，`--timeout` 控制单步超时。

## 3. 健康检查

健康检查命令是一个模板，可用变量：

| 变量 | 含义 |
| --- | --- |
| `{node}` | 节点名 |
| `{release}` | 待检查的版本目录 |
| `{current}` | 节点当前 `current` 路径 |
| `{python}` | `<release>/bin/python` |
| `{platoon}` | `<release>/bin/platoon` |
| `{version}` | 期望版本 |

命令必须返回 0，且输出中包含期望版本号。例如使用安装后的 CLI 跑一次快速验证：

```bash
python scripts/rolling_upgrade.py upgrade ... \
  --health-check "{platoon} --version"
```

## 4. 自动回滚

任何节点安装或健康检查失败时，脚本会：

1. 不切换失败节点；
2. 按相反顺序回滚本轮已经切换的节点；
3. 对回滚后的版本再次执行健康检查；
4. 返回非 0，并在 stderr / `--json` 中报告回滚结果。

因此不会出现一部分节点已升级、另一部分仍停在旧版本且无人处理的状态。

## 5. 手动回滚与状态

```bash
python scripts/rolling_upgrade.py rollback --root /srv/platoon
python scripts/rolling_upgrade.py status --root /srv/platoon --json
```

`rollback` 交换每个节点的 `current` 与 `previous`，然后对回滚目标做健康检查；回滚后
`previous` 会指回回滚前的版本，便于再次前进或回退。

`status` 输出每个节点的 `current`、`previous`、已安装版本列表和健康状态；全部健康时退出码为 0。

## 6. 只切换已暂存版本

测试或离线环境可以用 `--no-install`，跳过 venv 与 pip，只切换已经存在的版本目录：

```bash
python scripts/rolling_upgrade.py upgrade \
  --root /tmp/deploy --version 1.0.0 --no-install \
  --health-check "{release}/bin/platoon --version"
```

回归测试见 [`tests/release/test_rolling_upgrade.py`](../tests/release/test_rolling_upgrade.py)：
覆盖多节点升级、健康检查失败时回滚已切换节点、手动回滚与回滚后的健康检查。
