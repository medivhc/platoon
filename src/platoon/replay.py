"""回放：读取录制，构造 replay 模式的 Org，同步重放到终点。"""

from __future__ import annotations

import copy
import tempfile
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from .errors import TERMINAL_TASK_STATES
from .org import Org
from .recorder import Recording, load_recording
from .spec import parse_spec

_INVALID = {"action": "__invalid__"}


class ReplayModel:
    """按 (role, 第 n 次决策尝试) 返回录制中的结果，不触碰真实模型。"""

    def __init__(self, calls: list[dict[str, Any]]) -> None:
        self._queues: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
        for call in calls:
            self._queues[str(call.get("role"))].append(call)
        self._total = len(calls)

    def next_turn(self, role: str, observation: Any) -> dict[str, Any] | None:
        queue = self._queues.get(role)
        if not queue:
            return None
        call = queue.popleft()
        self._total -= 1
        if call.get("invalid"):
            return dict(_INVALID)
        turn = call.get("turn")
        return copy.deepcopy(turn) if isinstance(turn, dict) else None

    def remaining(self) -> int:
        return self._total


class Replayer:
    def __init__(self, recording: Recording, *, model: Any = None) -> None:
        self.recording = recording
        self.model = model

    def run(self) -> Org:
        spec_data = self.recording.get("org")
        if not isinstance(spec_data, dict):
            raise ValueError("录制缺少组织声明，无法回放")
        spec = parse_spec(spec_data)
        replay_model = ReplayModel(list(self.recording.get("model_calls") or []))
        record_dir = Path(tempfile.mkdtemp(prefix="platoon-replay-"))
        org = Org(spec, model=replay_model, llm=None, record_dir=record_dir, replay=True)
        org.start()
        try:
            for action in self.recording.get("human_actions") or []:
                self._inject(org, action)
            self._drive_to_end(org, replay_model)
        except BaseException:
            org.stop()
            raise
        return org

    def _inject(self, org: Org, action: dict[str, Any]) -> None:
        kind = action.get("action")
        payload = action.get("payload") or {}
        if not isinstance(payload, dict):
            payload = {}
        if kind == "submit":
            org.submit(str(payload["goal"]), str(payload["acceptance"]), str(payload["to"]))
        elif kind == "publish":
            org.publish(str(payload["channel"]), payload.get("body"))
        elif kind == "cancel":
            org.cancel(str(payload["task"]))
        elif kind == "takeover":
            task_id = str(payload["task"])
            self._wait_state(org, task_id, {"awaiting_human"})
            org.takeover(task_id, str(payload["decision"]), payload.get("payload"))
        elif kind == "stop":
            org.stop()

    def _wait_state(self, org: Org, task_id: str, states: set[str], *, timeout: float = 10.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                task = org.task(task_id)
            except Exception:
                task = None
            if task is not None and task["state"] in states:
                return
            time.sleep(0.005)
        raise RuntimeError(f"回放等待任务 {task_id} 进入 {states} 超时")

    def _drive_to_end(self, org: Org, replay_model: ReplayModel, *, timeout: float = 10.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            tasks = org.tasks_snapshot()
            pending = any(
                task["state"] not in TERMINAL_TASK_STATES and task["state"] != "awaiting_human"
                for task in tasks.values()
            )
            if replay_model.remaining() == 0 and not pending and org.scheduler.is_idle():
                return
            time.sleep(0.005)
        raise RuntimeError("回放未在限定时间内到达录制终点")


def replay(recording: Path, *, model: Any) -> Org:
    return Replayer(load_recording(recording), model=model).run()
