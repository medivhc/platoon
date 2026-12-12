# P13 新用户 Onboarding 验收报告

> 生成时间：2026-12-12 12:58 CST
> 分支 / 基线：`p13-onboarding` / `main` 51fa587
> 环境：Linux 5.15.0-139-generic；系统 `python3` 3.8.10；实际使用 pyenv Python 3.13.7；
> 全新 venv，pip 26.3.1；验收副本中没有预装 platoon、`.venv` 或 `recordings/`
> 执行方式：从 `main` 取干净副本，严格按 [`docs/QUICKSTART.md`](../QUICKSTART.md) 第 0–8 节逐步执行
> 结论：**通过**。安装、首个任务、回放、取消、错误路径、清理全部达到预期；发现 4 个摩擦点，
> 均已修复并复验。
>
> W18 后重建（2026-12-12 14:30 CST）：本分支已从 `main@ba6d40f` 重建，P13 onboarding 内容随
> `790ceeb` 保留在 main。发布守护 smoke 已使用 `scripts/smoke_e2e.py --source`，不再依赖开发机
> 上的 platoon 安装；`PLATOON_PENDING=xfail pytest tests/` 为 `155 passed, 1 skipped`。

## 1. 验收范围

- 在干净环境中从零创建虚拟环境并安装 Platoon。
- 按 QUICKSTART 跑通 demo 与教程中的首个任务。
- 走一遍取消任务、回放、错误路径和清理。
- 记录每一步的摩擦点，只做必要的文档/脚本小修，不改变产品行为。

## 2. 逐步结果

| # | 步骤 | 命令 | 期望 | 实际 | 结果 |
| --- | --- | --- | --- | --- | --- |
| 1 | 检查解释器 | `python3 --version`；`command -v python3.13 ...` | 3.11+ | 系统是 3.8.10，pyenv 提供 3.13.7 | 通过（需切换解释器） |
| 2 | 创建虚拟环境 | `python3.13 -m venv .venv` | venv 可用 | Python 3.13.7 | 通过 |
| 3 | 安装 | `pip install --upgrade pip`；`pip install -e .` | platoon 1.0.0 | platoon 1.0.0 + pyyaml 6.0.4 | 通过 |
| 4 | 版本自检 | `platoon --version` | `platoon 1.0.0` | `platoon 1.0.0` | 通过 |
| 5 | 声明校验 | `platoon validate examples/demo/org.yaml` | org: demo，pm/dev/qa | 一致 | 通过 |
| 6 | 单命令 demo | `./scripts/demo.sh` | t1 succeeded、children t2/t3、回放 verified | t1 succeeded；children `["t2","t3"]`；`verified: true`；model_calls 10 | 通过 |
| 7 | 回放内置录制 | `platoon replay examples/demo/run.json --task t1` | `verified: true` | `verified: true`，t1 succeeded | 通过 |
| 8 | 交互式组织 | `printf 'agents\ntree\nquit\n' \| ./scripts/launch.sh` | 正常进入并退出 | 退出码 0，列出 pm/dev/qa 树 | 通过 |
| 9 | 首个任务 | `platoon run examples/tutorial/hello-org.yaml ...` | t1 succeeded，artifact=hello.txt | t1 succeeded；artifact `hello.txt`；回放 verified | 通过 |
| 10 | 取消路径 | `launch.sh` + `submit/cancel/export` + `replay` | t1 cancelled，回放 verified | t1 cancelled；`verified: true`；model_calls 2 | 通过 |
| 11 | 错误路径 | `validate` 缺失文件；`replay` 损坏 JSON | 退出码 2，稳定错误码，无 traceback | `invalid_org_spec` / `invalid_recording`，退出码 2 | 通过 |
| 12 | 验收用例 | `pip install -e ".[test]"`；`pytest tests/acceptance/test_user_journey.py -q` | 全部通过 | 5 passed | 通过 |
| 13 | 清理现场 | `./scripts/clean.sh` | 删除 recordings，保留 .venv | recordings 删除；.venv 保留；内置录制保留；`platoon --version` 仍可用 | 通过 |

录制文件字段也已核对：`messages=5`、`task_events=11`、`model_calls=10`、`human_actions=1`。

## 3. 摩擦点与修复

### F1：系统 `python3` 版本过低时，安装失败信息误导

- **现象**：本机 `python3` 是 3.8.10。用默认 pip 执行 `pip install -e .` 报
  `setup.py not found ... editable mode currently requires a setup.py based build`；
  升级 pip 后又报 `No matching distribution found for setuptools>=77`。
- **影响**：高。新用户按 QUICKSTART 的 `python3 -m venv .venv` 操作会被阻断，且错误信息
  看起来像 pip/setuptools 问题，而不是 Python 版本问题。
- **根因**：QUICKSTART 只写了「需要 3.11+」，没有告诉用户如何选择另一个解释器；
  安装命令也没有先升级 pip。
- **修复**：
  - `docs/QUICKSTART.md` 第 0 节增加解释器检测命令和 pyenv/uv 切换说明。
  - 安装命令改为显式选择 3.11+ 解释器，并先 `pip install --upgrade pip`。
  - `README.md` 的快速上手同步提示。
  - `scripts/_common.sh` 增加 Python 3.11+ 检查，低于版本时直接给出明确错误。
- **复验**：用 3.8.10 解释器执行 `PLATOON_PYTHON=/tmp/p13-py38-venv/bin/python ./scripts/demo.sh`，
  现在退出码 1，输出「需要 Python 3.11 或更高……请用 python3.11 / python3.12 / python3.13」。

### F2：免安装运行脚本时丢失 `PYTHONPATH`，报 `No module named platoon`

- **现象**：在没有 `.venv`、没有安装 platoon、但当前 Python 能通过源码树 import 的干净副本中执行
  `./scripts/demo.sh`，报错：

  ```text
  == 1/2 运行示例组织：人类 → PM → dev / qa ==
  /usr/bin/python3: No module named platoon
  ```

- **影响**：中。QUICKSTART 第 1 节和第 4 节都承诺「没有安装也可以跑脚本」，但这条路径会失败。
- **根因**：`ensure_platoon` 在命令替换 `PYTHON="$(ensure_platoon)"` 的子 shell 里
  `export PYTHONPATH=...`，导出不会传回父 shell，后续 `python -m platoon` 找不到模块。
- **修复**：
  - `_common.sh` 改为在返回前设置 `PLATOON_PYTHON_CMD`，不再依赖 stdout 传值。
  - `demo.sh`、`launch.sh` 在当前 shell 直接调用 `ensure_platoon`，让导出的 `PYTHONPATH` 生效。
- **复验**：准备一个只有 PyYAML、没有 platoon 的 Python 3.13 venv，在无 `.venv` 的干净副本中执行
  `PLATOON_PYTHON=/tmp/p13-yamlonly/bin/python ./scripts/demo.sh`，退出码 0，回放
  `verified: true`。

### F3：QUICKSTART 第 5 节要求 pytest，但第 1 节没有安装测试依赖

- **现象**：只执行 `pip install -e .` 后运行文档中的 pytest 命令，报
  `No module named pytest`。
- **影响**：低。只影响可选的验收用例步骤。
- **修复**：`docs/QUICKSTART.md` 在 pytest 命令前补充
  `python -m pip install -e ".[test]"`，并说明 pytest 不在默认安装依赖里。
- **复验**：补装测试依赖后，`pytest tests/acceptance/test_user_journey.py -q` 为 5 passed。

### F4：错误路径示例没有创建损坏录制，实际错误码与文档不一致

- **现象**：文档直接执行 `platoon replay /tmp/broken.json`，但该文件不存在。实际返回
  `cli_error`、退出码 1；文档写的是 `invalid_recording`、退出码 2。
- **影响**：低。会误导用户对错误码契约的理解。
- **修复**：文档先 `printf '{broken' > /tmp/broken.json`，并补充说明：文件不存在是
  `cli_error`（退出码 1），文件存在但内容损坏才是 `invalid_recording`（退出码 2）。
- **复验**：损坏 JSON 返回 `invalid_recording`、退出码 2；缺失文件返回 `cli_error`、退出码 1。

## 4. QUICKSTART 检查清单

- [x] `platoon --version` 输出 `platoon 1.0.0`
- [x] `./scripts/demo.sh` 退出码为 0
- [x] 根任务 `t1` 为 `succeeded`，`children` 为 `["t2", "t3"]`
- [x] `recordings/demo/run.json` 含 `messages`、`task_events`、`model_calls`、`human_actions`
- [x] `platoon replay examples/demo/run.json --task t1` 输出 `verified: true`
- [x] `./scripts/launch.sh` 能执行 `agents` / `tree` / `quit`
- [x] 非法声明和损坏录制返回稳定错误码，不打印 traceback
- [x] `./scripts/clean.sh` 删除 `recordings/`，保留 `.venv`

## 5. 回归与静态检查

在 `p13-onboarding` 工作树中执行：

| 检查 | 结果 |
| --- | --- |
| `pytest tests/acceptance/test_user_journey.py -q` | 5 passed |
| `pytest -q` | 145 passed, 1 skipped |
| `ruff check .` | 通过 |
| `ruff format --check .` | 通过（同时修正了 `docs/TRACING.md` 中一处既有 markdown 代码块空格问题） |
| `mypy` | 通过，34 个源文件无问题 |
| `python tools/check_trace.py` | 功能点 64 个，MVP 32 个，覆盖 32/32 |
| `bash -n scripts/_common.sh scripts/demo.sh scripts/launch.sh` | 通过 |

`shellcheck` 在当前环境未安装，因此没有执行 shellcheck；脚本仅做了 `bash -n` 语法检查和实际运行验证。

### 5.1 W18 后复验（2026-12-12）

从 `main@ba6d40f` 重建后重新执行：

| 检查 | 结果 |
| --- | --- |
| `PLATOON_PENDING=xfail pytest tests/` | `155 passed, 1 skipped` |
| `pytest tests/release/test_install_release.py -q` | 5 passed |
| `pytest tests/acceptance/test_user_journey.py -q` | 5 passed |
| `ruff check .` / `ruff format --check .` | 通过 |
| `mypy` | 通过，35 个源文件无问题 |
| `python tools/check_trace.py` | 功能点 67 个，MVP 35 个，覆盖 35/35 |

发布 smoke 的 2 个用例已显式使用 `--source`，因此不会命中开发机上残留的旧 `platoon` 安装。

## 6. 观察项（本次未改）

- `./scripts/clean.sh` 会删除 `src/platoon.egg-info`。实测删除后 `platoon --version` 和
  `pip show platoon` 仍正常，因为 editable 安装的元数据在 venv 内；暂不作为阻塞问题处理。
- 脚本现在会拒绝 Python 3.8/3.9/3.10，与 `pyproject.toml` 的 `requires-python = ">=3.11"`
  保持一致。如果确实需要支持更老版本，应单独评估代码兼容性与依赖版本。
- Windows 激活脚本路径和真实模型接入不在本次验收范围内。

## 7. 结论

P13 onboarding 验收**通过**。干净环境从零安装到首个任务、回放、取消、错误路径和清理均可用；
4 个摩擦点已分别通过文档修订或脚本小修解决，并完成修复后复验。没有遗留阻断项。
W18 后已从最新 main 重建并复验，发布 smoke 的 2 个用例通过。
