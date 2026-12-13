# 常见问题（FAQ）

先按现象找答案；每一条都给出可直接执行的检查或修复方式。更完整的字段、状态机和 API 说明见
[用户指南](../USER-GUIDE.md)。

---

## 安装与启动

### Q1：安装时提示 `requires-python >=3.11` 或语法错误？

你的 Python 版本低于 3.11。确认：

```bash
python3 --version
```

用 pyenv、uv 或系统包管理器装一个 3.11+，再重新创建虚拟环境。已有的 `.venv` 会记住旧版本，
需要先删掉：

```bash
rm -rf .venv
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

### Q2：`pip install` 报 `externally-managed-environment`？

这是 PEP 668 在阻止你往系统 Python 里装包。先创建并激活虚拟环境，再安装：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

不要用 `--break-system-packages` 绕过，那会污染系统环境。

### Q3：安装成功但 `platoon: command not found`？

通常是没有激活安装时用的虚拟环境。检查：

```bash
which python
which platoon
python -c "import platoon; print(platoon.__file__)"
```

确认 `platoon` 和 `python` 来自同一个 `.venv`。也可以不依赖入口，直接运行：

```bash
python -m platoon --version
```

### Q4：Windows 上激活脚本失败？

PowerShell 默认可能禁止执行本地脚本。可以改用：

```powershell
.venv\Scripts\Activate.ps1
```

或在 Git Bash 中：

```bash
source .venv/Scripts/activate
```

也可以完全不激活，直接用 `.venv/Scripts/python.exe -m platoon ...`。

### Q5：`./scripts/demo.sh: Permission denied`？

用 bash 显式执行，或补上执行权限：

```bash
bash scripts/demo.sh
# 或
chmod +x scripts/*.sh
./scripts/demo.sh
```

脚本会自动寻找可用的 Python；缺少依赖时会在仓库内创建 `.venv`，不需要先手动安装。

### Q6：怎么确认自己跑的是当前仓库的代码？

```bash
python -c "import platoon; print(platoon.__file__)"
platoon --version
```

如果 `platoon.__file__` 指向别的目录，说明当前环境装的是另一份代码。重新在仓库根目录执行
`python -m pip install -e .`，或临时用：

```bash
PYTHONPATH=src python3 -m platoon ...
```

---

## 任务与状态

### Q7：任务一直停在 `running`，怎么办？

先确认对应的 `scripted` 角色还有没有回合：

- 回合用完后，角色只会返回 `wait`，不会自动交付，任务就会停住。
- 没有传 `--script` 时，所有角色都只会 `wait`。

检查任务：

```text
task t1
tasks
agents
```

修复方式是补齐回合脚本，例如：

```yaml
dev:
  - {action: report, progress: 完成 100%}
  - {action: deliver, status: success, artifact: result.txt}
```

### Q8：任务停在 `delivered`，为什么没有自动完成？

`delivered` 表示「已交付，等发起方验收」，只出现在 **agent 发起的任务**上。需要发起方执行
`accept` 或 `reject`：

```yaml
pm:
  - {action: accept}
```

人类或组织成员直接发起的任务不会经过 `delivered`，成功交付后直接 `succeeded`。

### Q9：人类能直接验收一个 `delivered` 任务吗？

当前版本没有「人类验收已交付任务」的 CLI 命令。人类或组织成员发起的任务本来就会在成功交付后
直接完成；agent 发起的子任务由发起它的 agent 验收。只有进入 `awaiting_human` 的任务才能用
`takeover` 由人工处理。人工 `deliver` 子任务后会通知发起方 agent，父任务不会停在 `running`；
人工 `cancel` 子任务时也会发送 `task_cancelled`，发起方可以继续决定重试、失败或结束父任务。

### Q10：`accepted`、`running`、`delivered`、`succeeded` 到底差在哪？

| 状态 | 含义 |
| --- | --- |
| `accepted` | 已分配，执行方还没开始 |
| `running` | 执行方正在做 |
| `delivered` | 已交付，等待发起方验收 |
| `succeeded` | 已通过验收或人类任务直接成功 |
| `failed` | 失败，看 `failure_reason` |
| `cancelled` | 已取消 |
| `awaiting_human` | 打回超限，等待人工接管 |

终态是 `succeeded` / `failed` / `cancelled`；进入终态后不能再取消或接管。

### Q11：为什么任务刚下发就 `failed`，原因是 `budget_exhausted`？

角色声明的 `budget` 是总上限。`spend` 动作或模型调用会把用量推到上限，`used >= limit` 后，
该 agent 名下 `accepted` / `running` 的任务会失败并通知发起方。调大 `budget`，或减少 `spend`
回合即可。

### Q12：为什么 `delegate` 没有创建子任务？

只能委派给**直接下级**。委派给同级、上级或不存在的角色会返回：

```json
{"event": "action_result", "action": "delegate", "ok": false, "error": "not_direct_subordinate"}
```

检查 `reports_to` 是否形成正确的汇报线，例如 `dev.reports_to: pm`。

### Q13：打回几次后会停？

由组织声明的 `max_rejections` 决定。上限为 2 时：

- 第 1、2 次打回：任务回到 `running`，执行方带原因重做；
- 第 3 次打回：任务转入 `awaiting_human`，不再自动重做。

之后用 `takeover <id> continue <指示>`、`takeover <id> deliver <JSON>` 或
`takeover <id> cancel` 处理。`deliver` 的 JSON 在交互式 shell 里要用单引号包住：
`takeover t2 deliver '{"artifact":"manual.zip"}'`。如果组织由 `platoon serve` 托管，改用顶层
`platoon approvals --url http://127.0.0.1:8080 --token secret` 查询，再用
`platoon takeover t2 continue "补上错误处理" --token secret` 接管，不需要进入交互式 shell；
`secret` 换成与服务端相同的令牌（或先 `export PLATOON_API_TOKEN`）。

### Q14：`--wait` 超时、退出码 3 是什么意思？

任务没有在指定时间内进入你等待的状态。常见原因：

- 它还在等下级交付或发起方验收；
- 你等的是另一条任务（例如等根任务，但卡住的是子任务）；
- 回合脚本不够，执行方停住了。

超时仍会导出 `--export` 指定的录制。用 `tasks` / `task <id>` 看真实状态，或显式指定：

```bash
--wait 10 --wait-state awaiting_human
```

---

## 组织声明与模型

### Q15：`invalid_org_spec` 怎么定位？

命令会输出人类可读原因。用 Python 捕获时可以读 `.location` 和 `.reason`：

```python
from platoon.errors import PlatoonError
from platoon.spec import load_spec

try:
    load_spec("org.yaml")
except PlatoonError as exc:
    print(exc.code, exc.location, exc.reason)
```

常见原因：`reports_to` 指向未定义角色、汇报关系成环、`budget` 为负数、`tools` 含未知工具、
`knowledge` 的 owner 未定义。

### Q16：启动时报 `model_unavailable: 模型不可用：xxx`？

角色声明了非 `scripted` 的 `model`，但 CLI 没有提供真实模型。两种解决方式：

1. 教程和本地演示中把角色改成 `model: scripted`；
2. 用 Python API 的 `launch(..., llm=...)` 传入实现了 `LLMProvider`（`check()` / `complete()`）
   的对象。

当前 CLI 只内置脚本模型，不直接连接任何云服务。

### Q17：`unknown_agent` 是什么？

`--to` 或 `submit` 指定的角色不在组织声明里。先看 `platoon validate org.yaml` 的角色列表，
或启动后输入 `agents`。

### Q18：改了组织声明要重装吗？

不需要。可编辑安装（`pip install -e .`）下，声明文件和源代码都立即生效。重新执行
`platoon validate` 或重新 `platoon run` 即可。

---

## 录制、回放与对比

### Q19：录制文件在哪里？

取决于 `--record-dir`，例如：

```bash
--record-dir recordings/tutorial-rework --export recordings/tutorial-rework/run.json
```

教程默认写到 `recordings/`，`./scripts/clean.sh` 会把它删掉。录制包含组织声明、消息、任务状态
事件、模型调用和人类操作位置。

### Q20：`replay` 的 `verified: true` 代表什么？

代表回放得到的任务状态与人类操作位置都和录制一致，并且回放没有调用模型。它不代表外部副作用
（例如真的写了文件）被重放；回放只重建纯组织行为。

### Q21：`invalid_recording` 和 `replay_diverged` 有什么区别？

- `invalid_recording`：录制本身不合法，例如不是 JSON、缺少 `version` 或版本不支持、缺少
  `messages` / `task_events` / `model_calls`、元素字段类型错误、人类动作非法。
- `replay_diverged`：录制合法，但回放出来的任务状态或人类操作位置与录制不一致。

两者都是契约错误，CLI 退出码为 2，不会打印 traceback。

### Q22：`compare` 和 `replay` 有什么不同？

- `replay` 验证同一份录制能否被确定性重建，要求结果一致。
- `compare` 用同一份录制的输入重跑候选配置或脚本，输出差异；有差异也返回退出码 0。

```bash
platoon compare recordings/tutorial-rework/run.json --org candidate.yaml
platoon compare recordings/tutorial-rework/run.json --script candidate-turns.yaml
```

### Q23：想清空录制和缓存？

```bash
./scripts/clean.sh          # 删录制、构建产物、缓存，保留 .venv
./scripts/clean.sh --all    # 连 .venv 一起删
```

---

## 继续阅读

- [安装与自检](01-install.md)
- [跑通第一个任务](02-first-task.md)
- [走完验收闭环](03-acceptance-loop.md)
- [用户指南](../USER-GUIDE.md)
- [5 分钟快速上手](../QUICKSTART.md)
