# 5 分钟快速上手

目标：从仓库根目录出发，用**一条命令**跑完一次「人类下发目标 → PM 拆解 → 开发/测试交付 →
PM 验收 → 交回人类」，再回放同一份录制、取消一个任务、看清错误路径并清理现场。

全程不需要真实大模型、API key 或外部服务；demo 使用确定性的 scripted 模型。

---

## 0. 准备

- Python **3.11 或更高**
- `git`
- 当前目录是 Platoon 仓库根目录

先确认解释器版本。很多系统自带的 `python3` 仍是 3.8/3.9，不能用来安装 Platoon：

```bash
python3 --version        # 期望 3.11+；低于 3.11 就不要继续用它
command -v python3.13 || command -v python3.12 || command -v python3.11
```

如果 `python3` 低于 3.11，`./install.sh` 会自动尝试 `python3.13` / `python3.12` /
`python3.11`；都不可用时用 `--python` 或 `PLATOON_PYTHON` 指定实际路径。手动创建 venv 时，
请直接用检测到的版本化命令（例如 `python3.12 -m venv .venv`）。用低版本创建 venv 后，
安装失败信息通常只会提示找不到 `setuptools` 或 pip 无法进行 editable 安装，不容易看出
根因是解释器太旧。

如果系统 Python 缺少 `venv` / `ensurepip`（常见于未安装 `python3-venv` 的 Debian/Ubuntu
最小系统），`./install.sh` 会在创建目录前直接退出，并提示对应的安装命令，例如：

```bash
sudo apt update && sudo apt install python3.12-venv   # 或 python3-venv
```

按提示装好系统包后重试即可；不要根据“检查网络”类提示排查，venv 缺失与网络无关。

---

## 1. 安装（约 1 分钟）

一条命令完成 venv、pip 安装、入口校验和安装后 smoke：

```bash
./install.sh
# 默认 python3 低于 3.11 且找不到 python3.13/3.12/3.11 时，显式指定：
# ./install.sh --python python3.12
# PLATOON_PYTHON=python3.12 ./install.sh
source .venv/bin/activate          # Windows: .venv\Scripts\activate
platoon --version
# platoon 1.2.1
```

`install.sh` 会依次验证 `init → turn → task → replay`：组织声明可校验、scripted 回合能运行、
根任务 `t1` 成功交付 `release-1`、录制可确定性回放。只想手动安装时：

```bash
python3 -m venv .venv              # 低版本机器换成 python3.13 / python3.12 / python3.11
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

升级 pip 是为了让 editable 安装走标准构建流程；旧 pip（例如 Python 3.8 自带的 pip 20）
会报 `setup.py not found` 之类误导性错误。

没有安装也可以用 `PYTHONPATH=src python3 -m platoon ...` 代替 `platoon ...`；`./scripts/` 下的
命令会自动选择可用解释器，必要时才在仓库内创建 `.venv`。脚本会先检查解释器版本，
低于 3.11 时直接给出明确提示，不会静默用不支持的版本继续跑。

---

## 2. 一条命令跑完 demo（约 30 秒）

```bash
./scripts/demo.sh
```

你会先看到根任务快照：

```json
{
  "id": "t1",
  "state": "succeeded",
  "issuer": "human",
  "assignee": "pm",
  "goal": "交付登录功能",
  "acceptance": "可以登录",
  "progress": [],
  "result": {"artifact": "release-1"},
  "failure_reason": null,
  "rejections": 0,
  "children": ["t2", "t3"]
}
```

随后脚本立即回放刚生成的录制：

```text
org: demo
verified: true
model_calls: 10
tasks:
  t1:
    state: succeeded
    ...
```

看到 `state` 为 `succeeded`、`children` 有两条子任务、回放 `verified: true`，就说明闭环跑通了。

### 刚刚发生了什么

```text
human
  └─ t1 交付登录功能（pm）
       ├─ t2 实现登录接口（dev）  → 交付 login.py
       └─ t3 回归测试（qa）       → 交付 report.html
```

1. 人类把 `t1` 交给 `pm`；
2. `pm` 委派 `t2` 给 `dev`、`t3` 给 `qa`；
3. `dev` 汇报进度并交付，`qa` 交付测试结果；
4. `pm` 分别验收 `t2`、`t3`；
5. `pm` 把最终结果 `release-1` 交回人类，`t1` 直接 `succeeded`。

组织声明在 [`examples/demo/org.yaml`](../examples/demo/org.yaml)，回合脚本在
[`examples/demo/turns.yaml`](../examples/demo/turns.yaml)。录制写到
`recordings/demo/run.json`。

---

## 3. 直接回放随发布包提供的录制（约 10 秒）

仓库里已经带了一份同样的示例录制，不先跑组织也能回放：

```bash
platoon replay examples/demo/run.json --task t1
```

回放不调用模型，只按录制中的模型回合和人类操作位置重建运行；输出 `verified: true` 表示
任务状态事件与人类操作位置都和录制一致。

---

## 4. 启动交互式组织（可选，约 1 分钟）

```bash
./scripts/launch.sh
```

默认打开 `examples/demo/org.yaml`，但不加载回合脚本；这里只查看组织状态，`submit` 的任务会
停在运行中。想看完整交付闭环，请像下面这样显式传入 `--script examples/demo/turns.yaml`。
在提示符下可以输入：

```text
agents
tree
tasks
budget
usage
supervisor
help
quit
```

也可以用管道喂命令，适合脚本化演示：

```bash
printf 'agents\ntree\nquit\n' | ./scripts/launch.sh
```

`launch.sh` 会把参数原样传给 `platoon run`，例如换一份组织声明或回合脚本：

```bash
./scripts/launch.sh examples/demo/org.yaml --script examples/demo/turns.yaml
```

### 4.1 通过 HTTP / webhook 触发（可选）

```bash
PLATOON_API_TOKEN=secret platoon serve examples/demo/org.yaml \
  --script examples/demo/turns.yaml --port 8080 --json
```

另开一个终端：

```bash
curl -s localhost:8080/health
curl -s -X POST localhost:8080/tasks \
  -H "Authorization: Bearer secret" -H 'Content-Type: application/json' \
  -d '{"goal":"交付登录功能","acceptance":"可以登录","to":"pm"}'
curl -s -H "Authorization: Bearer secret" localhost:8080/tasks/t1
curl -s -H "Authorization: Bearer secret" localhost:8080/usage
```

除 `/health` 外都要带令牌。若不需要鉴权，启动时不要设置 `PLATOON_API_TOKEN`，也不要传
`--token ""`；空字符串会被当成空令牌，反而让请求返回 `401`。8080 被占用时把 `--port 8080`
改成 `--port 0`，再用 `--json` 首行 `url` 里的实际地址替换下面的 URL。

任务打回超限进入 `awaiting_human` 后，也可以在另一个终端用顶层命令查询和接管，不需要再开
交互式 shell：

```bash
platoon approvals --url http://127.0.0.1:8080 --token secret
platoon takeover t2 continue "补上错误处理" \
  --url http://127.0.0.1:8080 --token secret
```

完整路由、鉴权与错误码见[用户指南 8.2](USER-GUIDE.md#82-http--webhook-渠道已实现)。

---

## 5. 真实用户路径：下发 → 取消 → 回放

取消路径需要组织里有任务停在运行中，所以用一个只等待的 dev 角色演示：

```bash
cat > /tmp/cancel-org.yaml <<'YAML'
org: cancel-demo
roles:
  dev:
    reports_to: null
    budget: 10000
    model: scripted
YAML
cat > /tmp/cancel-turns.yaml <<'YAML'
dev:
  - {action: wait}
YAML

printf 'submit --to dev --acceptance 能运行 实现登录\ncancel t1\nexport /tmp/cancelled.json\nquit\n' \
  | ./scripts/launch.sh /tmp/cancel-org.yaml \
      --script /tmp/cancel-turns.yaml \
      --record-dir /tmp/cancel-recordings --json

platoon replay /tmp/cancelled.json --task t1
```

`cancel` 之后任务进入 `cancelled`；回放该录制应看到 `verified: true` 且 `t1` 仍为 `cancelled`。

同样的路径由发布包验收用例用真实 CLI 子进程守护。`pytest` 不在默认安装依赖里，
如果第 1 步只执行了 `pip install -e .`，先补装测试依赖：

```bash
python -m pip install -e ".[test]"
pytest tests/acceptance/test_user_journey.py::test_user_can_launch_send_cancel_and_replay -q
```

---

## 6. 错误路径也应该清楚

```bash
platoon validate /tmp/does-not-exist.yaml
# invalid_org_spec: ...（退出码 2，没有 traceback）
# 提示：检查组织声明的必填字段与角色引用，可先运行 `platoon validate <spec>` 预检。

printf '{broken' > /tmp/broken.json
platoon replay /tmp/broken.json
# invalid_recording: ...（退出码 2，没有 traceback）
# 提示：确认录制由当前版本导出且未被手工修改……
```

不确定命令参数时，先看分组帮助和示例：

```bash
platoon --help
platoon run --help
```

注意：如果录制文件根本不存在，CLI 会以 `cli_error` 退出码 1 报错；`invalid_recording`
针对的是文件存在但内容损坏的情况。缺少 `version`、版本不是 `1`、缺少
`messages` / `task_events` / `model_calls` 列表，或列表元素字段类型错误，同样返回
`invalid_recording` 和退出码 2；错误信息会指出具体字段。修好文件后可以直接重新执行
`platoon replay`。

错误码与退出码约定见[用户指南第 6.3 节](USER-GUIDE.md#63-命令行cli)。

---

## 7. 清理现场

```bash
./scripts/clean.sh          # 删除 recordings、构建产物和各种缓存，保留 .venv
./scripts/clean.sh --all    # 连 .venv 一起删
```

---

## 8. 5 分钟检查清单

- [ ] `platoon --version` 能输出版本
- [ ] `./scripts/demo.sh` 退出码为 0
- [ ] 根任务 `t1` 为 `succeeded`，`children` 为 `["t2", "t3"]`
- [ ] `recordings/demo/run.json` 含 `messages`、`task_events`、`model_calls`、`human_actions`
- [ ] `platoon replay recordings/demo/run.json --task t1` 输出 `verified: true`
- [ ] `./scripts/launch.sh` 能进入交互式 shell 并执行 `agents` / `quit`
- [ ] 非法声明和损坏录制都返回稳定错误码，不打印 traceback
- [ ] `./scripts/clean.sh` 能删掉 `recordings/`，但保留 `.venv`

---

## 9. 下一步

- 想按「安装 → 首个任务 → 验收闭环」一步步学：看[新手教程](tutorial/README.md)，遇到问题查 [FAQ](tutorial/FAQ.md)。
- 想改组织、加角色、配预算或工作区：看[用户指南](USER-GUIDE.md)。
- 想理解内部怎么跑起来：看[设计文档](DESIGN.md)。
- 想写自己的 scripted 回合或 e2e 用例：看 [`tests/e2e/README.md`](../tests/e2e/README.md)。
- 想跑发布前的用户视角验收：看 [`tests/acceptance/README.md`](../tests/acceptance/README.md)。

> 当前 CLI 只内置 scripted 模型。接入真实模型需要实现 `LLMProvider` 并通过 Python API 传入，
> 见[用户指南第 10 节](USER-GUIDE.md#10-当前能力边界)。
