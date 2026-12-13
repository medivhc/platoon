# 1. 安装与自检

本篇目标：在 5 分钟内装好 Platoon，并确认 `platoon` 命令能正常运行。
下一篇：[跑通第一个任务](02-first-task.md)。

---

## 1. 准备环境

| 项 | 要求 |
| --- | --- |
| Python | 3.11 或更高 |
| 运行时依赖 | `pyyaml>=6`（安装 Platoon 时自动安装） |
| 命令行 | 任意 POSIX shell；Windows 10/11 请使用 PowerShell（也可用 Git Bash） |
| `git` | 从仓库克隆、使用工作区能力时需要 |

先确认版本：

```bash
python3 --version
# 期望输出 Python 3.11.x、3.12.x 或 3.13.x
```

如果本机 `python3` 低于 3.11，请先升级，或用 pyenv、uv 等工具切换到 3.11+。
`./install.sh` 会自动尝试 `python3.13` / `python3.12` / `python3.11`；也可以用
`./install.sh --python python3.12` 或 `PLATOON_PYTHON=python3.12 ./install.sh` 指定。
版本不够时安装会直接失败，不会生成半可用的环境。

---

## 2. 创建虚拟环境并安装

在仓库根目录执行：

```bash
./install.sh
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
```

`install.sh` 会创建 `.venv`、用 pip 安装、验证 `platoon` 与 `python -m platoon` 入口，并跑一次
安装后 smoke：`init → turn → task → replay`。常用变体：

```bash
./install.sh --dev                 # 可编辑安装 + pytest / ruff / mypy
./install.sh --no-smoke            # 只安装
./install.sh --python python3.12   # 指定解释器
./install.sh --wheel dist/platoon-1.2.0-py3-none-any.whl
```

Windows 使用参数风格对应的 PowerShell 脚本（覆盖安装、`-Wheel`、`-Dev`、`-NoSmoke`、
`-Report`/`-Json`；暂不提供 `-Reuse`）：

```powershell
.\install.ps1 -Dev
.\install.ps1 -NoSmoke
.\install.ps1 -Wheel dist\platoon-1.2.0-py3-none-any.whl
```

Android/Termux 的安装、临时目录与端口限制见 [跨平台支持](../PLATFORMS.md)。

也可以手动安装：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

- `-e` 是可编辑安装：修改 `src/platoon/` 后立即生效，不需要重新安装。
- `[dev]` 会一并安装 `pytest`、`ruff`、`mypy` 等开发工具；只运行时用
  `python -m pip install -e .` 即可。
- 如果系统 Python 受 PEP 668 保护并提示 `externally-managed-environment`，说明你正在往系统
  Python 里装包；先激活虚拟环境再执行，不要加 `--break-system-packages`。

---

## 3. 自检

### 3.1 命令可用

```bash
platoon --version
# platoon 1.2.0
python -c "import platoon; print(platoon.__version__)"
# 1.2.0
```

看到版本号即安装成功。`platoon` 入口由 `pyproject.toml` 的 `[project.scripts]` 提供。

### 3.2 能读组织声明

```bash
platoon validate examples/demo/org.yaml
```

期望输出组织名、角色列表、成员、共享知识与工作区摘要：

```text
org: demo
roles:
- pm
- dev
- qa
members: []
knowledge:
- policy/code-style
workspace: null
```

校验只读取声明，不启动组织，也不调用模型。

### 3.3 能跑完一条演示

```bash
./scripts/demo.sh
```

脚本会启动 `examples/demo` 组织、跑完一次「人类 → PM → dev / qa」的交付，并立即回放录制。
最后应看到根任务 `t1` 为 `succeeded`，回放输出 `verified: true`。

---

## 4. 不安装也能从源码运行

如果只想临时试用，不想改动 Python 环境，可以不安装，直接用 `src` 作为模块路径：

```bash
PYTHONPATH=src python3 -m platoon --version
PYTHONPATH=src python3 -m platoon validate examples/demo/org.yaml
```

`./scripts/` 下的脚本会自动选择解释器：优先用当前 Python，缺少依赖时在仓库内创建 `.venv`。
因此即使还没手动安装，也可以直接运行：

```bash
./scripts/demo.sh
./scripts/launch.sh
```

`launch.sh` 默认只启动组织，不加载回合脚本；想在下发任务后看到自动交付，请带上
`examples/demo/org.yaml --script examples/demo/turns.yaml`。

---

## 5. 清场与重装

```bash
./scripts/clean.sh          # 删除录制、构建产物和缓存，保留 .venv
./scripts/clean.sh --all    # 连 .venv 一起删
```

需要重新安装时，删掉 `.venv` 后从第 2 节重新执行即可。

---

## 6. 安装检查清单

- [ ] `python3 --version` 为 3.11+
- [ ] `./install.sh` 成功，安装后 smoke 四个阶段全部通过
- [ ] `platoon --version` 输出版本号
- [ ] `platoon validate examples/demo/org.yaml` 成功
- [ ] `./scripts/demo.sh` 退出码为 0，回放显示 `verified: true`
- [ ] 知道 `./scripts/clean.sh` 会删掉哪些本地文件

下一步：[跑通第一个任务](02-first-task.md)。
