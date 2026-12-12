"""决策链路基准：上下文构造、模型返回解析、完整一次决策。

决策链路是 agent 每回合的热路径：``build_messages → provider.complete → parse``。
这里用固定 provider 隔离网络与模型耗时，只观察 Platoon 自身的上下文拼装和协议校验成本。
"""

from __future__ import annotations

import json
from typing import Any

from platoon.llm import DecisionLoop
from platoon.task import Task

from .support import BenchmarkResult, measure, result


class ConstantProvider:
    """固定返回一段文本的模型替身；``complete`` 的开销可忽略。"""

    def __init__(self, text: str) -> None:
        self._text = text
        self.calls = 0

    def check(self, model: str) -> None:
        return None

    def complete(self, model: str, messages: list[dict[str, str]]) -> dict[str, Any]:
        self.calls += 1
        return {"text": self._text, "cost": 0}


def _task() -> Task:
    task = Task(
        id="t1",
        issuer="pm",
        assignee="dev",
        parent=None,
        goal="实现登录接口并补齐单元测试",
        acceptance="pytest 通过，错误路径有覆盖",
    )
    task.state = "running"
    return task


def _large_inputs() -> dict[str, Any]:
    task = _task()
    task.progress = [f"已完成第 {index} 个模块的改造" for index in range(20)]
    task.rejection_reasons = [f"第 {index} 次验收缺少错误路径测试" for index in range(5)]
    observation = task.observation("task_assigned")
    observation["payload"] = {f"field-{index}": "y" * 40 for index in range(20)}
    return {
        "task": task,
        "observation": observation,
        "progress": task.progress,
        "rejection_reasons": task.rejection_reasons,
        "knowledge": [
            {"key": f"note-{index}", "value": "z" * 40, "version": index + 1} for index in range(20)
        ],
        "last_action_result": {
            "event": "action_result",
            "action": "report",
            "ok": True,
            "result": {"progress": "已完成接口"},
        },
        "instruction": "优先保证错误码稳定，再补成功路径。",
    }


_VALID_DELIVER = json.dumps(
    {"action": "deliver", "status": "success", "artifact": "login.py", "tests": 42},
    ensure_ascii=False,
)
_VALID_DELIVER_LARGE = json.dumps(
    {"action": "deliver", "status": "success", "artifact": "a" * 2000, "summary": "b" * 2000},
    ensure_ascii=False,
)
_INVALID_JSON = '{"action": "deliver", "status": "success"'
_UNKNOWN_ACTION = json.dumps({"action": "teleport", "target": "prod"}, ensure_ascii=False)
_MISSING_FIELD = json.dumps(
    {"action": "delegate", "to": "w1", "goal": "写代码"},
    ensure_ascii=False,
)


def run(*, repeat: int = 30) -> list[BenchmarkResult]:
    loop = DecisionLoop(
        ConstantProvider(_VALID_DELIVER),
        "bench-model",
        duty="负责交付登录功能",
        tools=("read_file", "run_tests"),
    )
    small_inputs = {
        "task": _task(),
        "observation": _task().observation("task_assigned"),
    }
    large_inputs = _large_inputs()
    small_chars = len("".join(item["content"] for item in loop.build_messages(**small_inputs)))
    large_chars = len("".join(item["content"] for item in loop.build_messages(**large_inputs)))

    results: list[BenchmarkResult] = []
    results.append(
        result(
            "decision",
            "build-messages",
            measure(lambda: loop.build_messages(**small_inputs), repeat=repeat, number=20),
            params={"context": "small", "chars": small_chars},
            number=20,
        )
    )
    results.append(
        result(
            "decision",
            "build-messages",
            measure(lambda: loop.build_messages(**large_inputs), repeat=repeat, number=10),
            params={"context": "large", "chars": large_chars},
            number=10,
        )
    )

    parse_cases = {
        "valid-deliver": _VALID_DELIVER,
        "valid-deliver-4k": _VALID_DELIVER_LARGE,
        "invalid-json": _INVALID_JSON,
        "unknown-action": _UNKNOWN_ACTION,
        "missing-field": _MISSING_FIELD,
    }
    for name, text in parse_cases.items():
        results.append(
            result(
                "decision",
                "parse",
                measure(lambda payload=text: loop.parse(payload), repeat=repeat, number=50),
                params={"input": name, "chars": len(text)},
                number=50,
            )
        )

    valid_provider = ConstantProvider(_VALID_DELIVER)
    invalid_provider = ConstantProvider(_UNKNOWN_ACTION)
    valid_loop = DecisionLoop(valid_provider, "bench-model", tools=("read_file",))
    invalid_loop = DecisionLoop(invalid_provider, "bench-model", tools=("read_file",))
    messages = valid_loop.build_messages(**small_inputs)

    results.append(
        result(
            "decision",
            "decide",
            measure(lambda: valid_loop.decide(messages), repeat=repeat, number=20),
            params={"outcome": "valid", "chars": len(_VALID_DELIVER)},
            number=20,
        )
    )
    results.append(
        result(
            "decision",
            "decide",
            measure(lambda: invalid_loop.decide(messages), repeat=repeat, number=20),
            params={"outcome": "invalid", "chars": len(_UNKNOWN_ACTION)},
            number=20,
        )
    )
    return results
