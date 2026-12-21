# 组织模板场景（Given / When / Then）

> 本文描述 `FEATURES.md` 中 `F-ORG-005`“从模板生成组织声明”的对外可观察行为。
> 场景 ID 与 `tests/cli/test_org_template.py` 中的用例一一对应；模板生成只写声明文本，
> 不启动组织、不调用模型。

## 公共背景

- 内置模板至少包含“软件小队” `software-team`：角色 `pm`（无上级）、`dev`（上级 `pm`）、
  `qa`（上级 `pm`），三个角色都使用 `scripted` 模型与正整数预算。
- 所有命令在空的临时目录里以 `platoon`（或 `python -m platoon`）执行。

## F-ORG-005-a 列出内置模板

**Given** 用户想先看看有哪些内置模板  
**When** 执行 `platoon template --list`  
**Then** 退出码为 `0`，stdout 显示 `software-team`、“软件小队”以及 `pm` / `dev` / `qa`，stderr 为空  
**And** 加 `--json` 时 stdout 只有 `{"templates": [...]}`，条目按模板名升序，含
`name` / `org` / `roles` / `description`。

## F-ORG-005-b 输出可直接校验的声明

**Given** 用户选择 `software-team` 模板  
**When** 执行 `platoon template software-team`  
**Then** 退出码为 `0`，stderr 为空，stdout 是确定性的 YAML（重复执行逐字节一致，以换行结尾）  
**And** 声明中 `org` 为 `software-team`，角色顺序为 `pm` / `dev` / `qa`，汇报关系为
`pm` 无上级、`dev` 与 `qa` 向 `pm` 汇报，三个角色模型为 `scripted`、预算为正整数，
`dev` 工具为 `read_file` / `write_file` / `run_tests`，`qa` 工具为 `read_file` / `run_tests`  
**And** 把 stdout 写入文件后执行 `platoon validate <file> --json` 成功，摘要包含组织名、
角色列表与生效模型。

## F-ORG-005-c 写入文件、保护已有文件并支持强制覆盖

**Given** 用户指定 `--output <路径>` 生成声明  
**When** 目标文件不存在并执行 `platoon template software-team --output <路径> --json`  
**Then** 退出码为 `0`，文件内容为标准输出声明，JSON 摘要包含
`template` / `org` / `roles` / `output` / `content`，其中 `output` 为写入路径、`content` 与文件一致  
**And** 若目标文件已存在且未加 `--force`，命令以退出码 `1` 报告 `cli_error` 与 `提示：`，
提示中包含 `--force`，原文件保持不变且不打印 traceback  
**And** 加 `--force` 后可覆盖，人类可读输出包含写入路径与“已生成”。

## F-ORG-005-d 生成后修改并启动

**Given** 用户用模板生成了组织声明  
**When** 用户修改组织名与角色预算，写入文件，再执行 `platoon validate`  
**Then** 校验成功并反映修改后的值  
**And** 配合 scripted 回合脚本执行 `platoon run --submit ... --wait 5 --export ...` 时任务进入
`succeeded`，可导出录制并确定性回放且 `verified` 为 `true`。

## F-ORG-005-e 非法参数是参数错误

**Given** 用户省略模板名、使用不存在的模板名，或把 `--list` 与模板名 / `--output` 混用  
**When** 执行 `platoon template` 对应命令  
**Then** 退出码为 `2`，stdout 为空，stderr 包含“参数错误”与 `platoon template --help`，
不打印 traceback，也不生成任何文件。

## F-ORG-005-f 输出路径错误是可操作的本地错误

**Given** `--output` 指向一个目录，或父目录不存在  
**When** 执行 `platoon template software-team --output <路径>`  
**Then** 退出码为 `1`，stdout 为空，stderr 以 `cli_error: ` 开头并给出 `提示：`，不打印 traceback  
**And** 不自动创建缺失的父目录。

## F-ORG-005-g JSON 生成摘要

**Given** 用户要求机器可读输出但未指定 `--output`  
**When** 执行 `platoon template software-team --json`  
**Then** 退出码为 `0`，stderr 为空，stdout JSON 的字段集合恰为
`template` / `org` / `roles` / `output` / `content`，其中 `output` 为 `null`，`content` 可解析为
`org: software-team` 的 YAML。
