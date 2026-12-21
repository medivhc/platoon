"""阶段三：同一份录制在不同配置/模型下的回放对比（F-REC-003）。"""

from __future__ import annotations

import copy
import shutil
import tempfile
from collections import defaultdict
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import _timing
from .errors import ERR_INVALID_RECORDING, ERR_REPLAY_DIVERGED, PlatoonError
from .org import Org
from .recorder import Recording, load_recording
from .replay import (
    ReplayModel,
    _has_pending_replay_timeouts,
    _reject_scheduler_panics,
    _spec_from_recording,
    _timeout_request_ids,
)
from .spec import OrgSpec, load_spec

_TASK_FIELDS = ("state", "rejections", "result", "failure_reason")
_BUDGET_FIELDS = ("used", "limit")


class _CountingModel:
    """记录候选运行实际取了多少次回合，同时把调用转给真正的候选模型。"""

    def __init__(self, model: Any) -> None:
        self._model = model
        self.total = 0
        self.by_role: dict[str, int] = defaultdict(int)

    def next_turn(self, role: str, observation: Any) -> Any:
        self.total += 1
        self.by_role[role] += 1
        return self._model.next_turn(role, observation)


def compare(
    recording_path: Path,
    *,
    spec: Path | None = None,
    model: Any = None,
) -> dict[str, Any]:
    """用同一份录制的输入，在候选声明/模型下重新运行并返回差异。"""
    recording = load_recording(recording_path)
    recorded_spec = _recording_spec(recording)
    candidate_spec = load_spec(spec) if spec is not None else recorded_spec
    baseline = _baseline(recording, recorded_spec)
    replay_model = ReplayModel(list(recording.get("model_calls") or [])) if model is None else model
    counting = _CountingModel(replay_model)

    record_dir = Path(tempfile.mkdtemp(prefix="platoon-compare-"))
    org = Org(candidate_spec, model=counting, llm=None, record_dir=record_dir, replay=True)
    org.set_replay_actions(list(recording.get("human_actions") or []))
    org.set_replay_timeout_ids(_timeout_request_ids(recording))
    try:
        org.start()
        _drive_to_rest(org)
        _reject_scheduler_panics(org, "对比")
        candidate = _candidate_metrics(org, counting)
        applied = len(org.recorder.snapshot()["human_actions"])
    finally:
        org.stop()
        shutil.rmtree(record_dir, ignore_errors=True)

    differences = _differences(baseline, candidate)
    return {
        "org": candidate_spec.name,
        "baseline": baseline,
        "candidate": candidate,
        "differences": differences,
        "changed": bool(differences),
        "human_actions": {
            "recorded": len(recording.get("human_actions") or []),
            "applied": applied,
        },
    }


def _recording_spec(recording: Recording) -> OrgSpec:
    return _spec_from_recording(recording, invalid=_invalid, action="对比")


def _baseline(recording: Recording, spec: OrgSpec) -> dict[str, Any]:
    raw_tasks = recording.get("tasks")
    if isinstance(raw_tasks, dict):
        tasks = {
            str(task_id): _task_metrics(snapshot)
            for task_id, snapshot in raw_tasks.items()
            if isinstance(snapshot, dict)
        }
    else:
        tasks = _tasks_from_events(list(recording.get("task_events") or []))

    raw_budget = recording.get("budget")
    if isinstance(raw_budget, dict):
        budget = _budget_metrics(raw_budget)
    else:
        budget = _budget_from_calls(list(recording.get("model_calls") or []), spec)

    return {
        "tasks": tasks,
        "budget": budget,
        "model_calls": _call_counts(list(recording.get("model_calls") or [])),
    }


def _candidate_metrics(org: Org, model: _CountingModel) -> dict[str, Any]:
    tasks = {task_id: _task_metrics(snapshot) for task_id, snapshot in org.tasks_snapshot().items()}
    budget = {
        "agents": {name: org.budget(name) for name in org.spec.roles},
        "total": org.budget(),
    }
    return {
        "tasks": tasks,
        "budget": budget,
        "model_calls": {
            "total": model.total,
            "by_role": dict(sorted(model.by_role.items())),
        },
    }


def _task_metrics(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "state": snapshot.get("state"),
        "rejections": int(snapshot.get("rejections", 0) or 0),
        "result": copy.deepcopy(snapshot.get("result")),
        "failure_reason": snapshot.get("failure_reason"),
    }


def _tasks_from_events(events: list[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """旧录制没有任务快照时，只比较能确定还原的终态。"""
    states: dict[str, Any] = {}
    for event in events:
        task = event.get("task")
        if isinstance(task, str):
            states[task] = event.get("state")
    return {task_id: {"state": state} for task_id, state in states.items()}


def _budget_metrics(raw: Mapping[str, Any]) -> dict[str, Any]:
    agents: dict[str, dict[str, int]] = {}
    raw_agents = raw.get("agents")
    if isinstance(raw_agents, Mapping):
        for name, ledger in raw_agents.items():
            if isinstance(ledger, Mapping):
                agents[str(name)] = {field: int(ledger.get(field, 0) or 0) for field in _BUDGET_FIELDS}
    raw_total = raw.get("total")
    total = (
        {field: int(raw_total.get(field, 0) or 0) for field in _BUDGET_FIELDS}
        if isinstance(raw_total, Mapping)
        else {"used": 0, "limit": 0}
    )
    return {"agents": agents, "total": total}


def _budget_from_calls(calls: list[Mapping[str, Any]], spec: OrgSpec) -> dict[str, Any]:
    used = {name: 0 for name in spec.roles}
    for call in calls:
        role = call.get("role")
        cost = call.get("cost", 0)
        if role in used and isinstance(cost, int) and not isinstance(cost, bool):
            used[str(role)] += cost
    limits = {name: role.budget for name, role in spec.roles.items()}
    return {
        "agents": {name: {"used": used[name], "limit": limits[name]} for name in spec.roles},
        "total": {
            "used": sum(used.values()),
            "limit": sum(limits.values()),
        },
    }


def _call_counts(calls: list[Mapping[str, Any]]) -> dict[str, Any]:
    by_role: dict[str, int] = defaultdict(int)
    for call in calls:
        role = call.get("role")
        if isinstance(role, str):
            by_role[role] += 1
    return {"total": len(calls), "by_role": dict(sorted(by_role.items()))}


def _differences(baseline: Mapping[str, Any], candidate: Mapping[str, Any]) -> list[dict[str, Any]]:
    differences: list[dict[str, Any]] = []
    differences.extend(_task_differences(baseline["tasks"], candidate["tasks"]))
    differences.extend(_budget_differences(baseline["budget"], candidate["budget"]))
    differences.extend(_call_differences(baseline["model_calls"], candidate["model_calls"]))
    return differences


def _task_differences(
    baseline: Mapping[str, Mapping[str, Any]],
    candidate: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    differences: list[dict[str, Any]] = []
    for task_id in sorted(set(baseline) | set(candidate)):
        before = baseline.get(task_id)
        after = candidate.get(task_id)
        if before is None or after is None:
            differences.append(
                {
                    "kind": "task",
                    "task": task_id,
                    "field": "presence",
                    "baseline": before is not None,
                    "candidate": after is not None,
                }
            )
            continue
        for field in _TASK_FIELDS:
            if field in before and field in after and before[field] != after[field]:
                differences.append(
                    {
                        "kind": "task",
                        "task": task_id,
                        "field": field,
                        "baseline": copy.deepcopy(before[field]),
                        "candidate": copy.deepcopy(after[field]),
                    }
                )
    return differences


def _budget_differences(baseline: Mapping[str, Any], candidate: Mapping[str, Any]) -> list[dict[str, Any]]:
    before_agents = baseline.get("agents") or {}
    after_agents = candidate.get("agents") or {}
    differences: list[dict[str, Any]] = []
    for agent in sorted(set(before_agents) | set(after_agents)):
        before = before_agents.get(agent)
        after = after_agents.get(agent)
        if before is None or after is None:
            differences.append(
                {
                    "kind": "budget",
                    "agent": agent,
                    "field": "presence",
                    "baseline": before is not None,
                    "candidate": after is not None,
                }
            )
            continue
        differences.extend(_ledger_differences(agent, before, after))
    differences.extend(
        _ledger_differences("total", baseline.get("total") or {}, candidate.get("total") or {})
    )
    return differences


def _ledger_differences(
    agent: str, before: Mapping[str, Any], after: Mapping[str, Any]
) -> list[dict[str, Any]]:
    return [
        {
            "kind": "budget",
            "agent": agent,
            "field": field,
            "baseline": before[field],
            "candidate": after[field],
        }
        for field in _BUDGET_FIELDS
        if field in before and field in after and before[field] != after[field]
    ]


def _call_differences(baseline: Mapping[str, Any], candidate: Mapping[str, Any]) -> list[dict[str, Any]]:
    differences: list[dict[str, Any]] = []
    if baseline.get("total") != candidate.get("total"):
        differences.append(
            {
                "kind": "model_calls",
                "role": "total",
                "field": "total",
                "baseline": baseline.get("total"),
                "candidate": candidate.get("total"),
            }
        )
    before_roles = baseline.get("by_role") or {}
    after_roles = candidate.get("by_role") or {}
    for role in sorted(set(before_roles) | set(after_roles)):
        if before_roles.get(role, 0) != after_roles.get(role, 0):
            differences.append(
                {
                    "kind": "model_calls",
                    "role": role,
                    "field": "total",
                    "baseline": before_roles.get(role, 0),
                    "candidate": after_roles.get(role, 0),
                }
            )
    return differences


def _drive_to_rest(org: Org, *, timeout: float = 10.0) -> None:
    """等待候选运行把能处理的事件都处理完；不要求到达录制终点。

    调度器“空闲”只说明当前队列为空，不能说明回放已经注入录制中的人类操作：
    首个 tick 可能在调度线程启动后的一个空闲窗口之后才执行。只要 ``after_seq``
    已经到期（``<= current_seq``）的人类操作仍挂着，就必须继续等待，否则会把
    “还没开始回放”误判成“回放完成”（W-73 复测中的 compare 偶发失败）。
    """
    guard = _timing.ProgressTimeout(timeout)
    idle_since: float | None = None
    last_progress: tuple[int, bool] | None = None
    while not guard.expired():
        error = org.scheduler.error
        if error is not None:
            if isinstance(error, PlatoonError):
                raise error
            raise _diverged(f"对比运行失败：{error}") from error
        due = _replay_action_due(org)
        signature = (org.recorder.current_seq(), due)
        if signature != last_progress:
            guard.progress()
            last_progress = signature
        if org.scheduler.is_idle() and not due and not _has_pending_replay_timeouts(org):
            if idle_since is None:
                idle_since = _timing.now()
            elif _timing.now() - idle_since >= 0.02:
                return
        else:
            idle_since = None
        _timing.sleep(0.005)
    raise _diverged("对比运行未在限定时间内到达静止点")


def _replay_action_due(org: Org) -> bool:
    """是否还有已到 ``after_seq`` 但尚未注入的人类操作。"""
    next_seq = org.next_replay_action_seq()
    return next_seq is not None and next_seq <= org.recorder.current_seq()


def _invalid(reason: str) -> PlatoonError:
    return PlatoonError(ERR_INVALID_RECORDING, reason=f"录制无法对比：{reason}")


def _diverged(reason: str) -> PlatoonError:
    return PlatoonError(ERR_REPLAY_DIVERGED, reason=f"对比运行失败：{reason}")
