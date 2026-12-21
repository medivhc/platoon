"""回放：读取录制，按录制中的输入位置注入人类操作，并同步重放到终点。"""

from __future__ import annotations

import copy
import shutil
import tempfile
from collections import defaultdict, deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import _timing
from .errors import ERR_INVALID_RECORDING, ERR_REPLAY_DIVERGED, PlatoonError
from .org import Org
from .recorder import Recording, load_recording
from .spec import OrgSpec, parse_spec

_INVALID = {"action": "__invalid__"}


class ReplayModel:
    """按 (role, 第 n 次决策尝试) 返回录制中的结果，不触碰真实模型。"""

    def __init__(self, calls: list[dict[str, Any]]) -> None:
        self._queues: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
        for call in calls:
            self._queues[str(call.get("role"))].append(call)
        self._total = len(calls)
        self._misses = 0
        self._first_miss_role: str | None = None

    def next_turn(self, role: str, observation: Any) -> dict[str, Any] | None:
        queue = self._queues.get(role)
        if not queue:
            self._misses += 1
            if self._first_miss_role is None:
                self._first_miss_role = role
            return None
        call = queue.popleft()
        self._total -= 1
        if call.get("invalid"):
            return dict(_INVALID)
        turn = call.get("turn")
        return copy.deepcopy(turn) if isinstance(turn, dict) else None

    def remaining(self) -> int:
        return self._total

    @property
    def misses(self) -> int:
        return self._misses

    @property
    def first_miss_role(self) -> str | None:
        return self._first_miss_role


class Replayer:
    def __init__(self, recording: Recording, *, model: Any = None) -> None:
        self.recording = recording
        self.model = model

    def run(self) -> Org:
        spec = _spec_from_recording(self.recording, invalid=_invalid, action="回放")

        replay_model = ReplayModel(list(self.recording.get("model_calls") or []))
        record_dir = Path(tempfile.mkdtemp(prefix="platoon-replay-"))
        org = Org(spec, model=replay_model, llm=None, record_dir=record_dir, replay=True)
        org.set_replay_actions(list(self.recording.get("human_actions") or []))
        org.set_replay_timeout_ids(_timeout_request_ids(self.recording))
        # 临时目录在调用方 stop() 后清理；返回的 Org 仍可读取任务/录制快照或再次导出，
        # 但不会把 ``platoon-replay-*`` 永久留在 /tmp（并发回放下尤其明显）。
        org.add_stop_hook(lambda: shutil.rmtree(record_dir, ignore_errors=True))
        org.start()
        try:
            self._drive_to_end(org, replay_model)
            self._verify(org, replay_model)
        except BaseException:
            org.stop()
            raise
        return org

    def _drive_to_end(self, org: Org, replay_model: ReplayModel, *, timeout: float = 10.0) -> None:
        guard = _timing.ProgressTimeout(timeout)
        last_progress: tuple[int, int, bool] | None = None
        while not guard.expired():
            error = org.scheduler.error
            if error is not None:
                if isinstance(error, PlatoonError):
                    raise error
                raise _diverged(f"回放执行失败：{error}") from error
            signature = (
                org.recorder.current_seq(),
                replay_model.remaining(),
                org.replay_actions_done(),
            )
            if signature != last_progress:
                guard.progress()
                last_progress = signature
            if org.scheduler.is_idle():
                remaining = replay_model.remaining()
                if org.replay_actions_done() and not _has_pending_replay_timeouts(org):
                    if remaining == 0:
                        return
                    raise _diverged(f"录制中还有 {remaining} 次模型调用，但回放已无事件可处理")
                next_seq = org.next_replay_action_seq()
                if next_seq is not None and next_seq > org.recorder.current_seq():
                    raise _diverged(
                        f"人类操作 after_seq={next_seq} 超出回放终点 {org.recorder.current_seq()}，无法继续"
                    )
            _timing.sleep(0.005)
        raise _diverged("回放未在限定时间内到达录制终点")

    def _verify(self, org: Org, replay_model: ReplayModel) -> None:
        _reject_scheduler_panics(org, "回放")
        if replay_model.remaining():
            raise _diverged(f"录制中还有 {replay_model.remaining()} 次模型调用没有被重放")
        if replay_model.misses:
            role = replay_model.first_miss_role
            raise _diverged(f"回放产生了录制中不存在的 {replay_model.misses} 次模型调用（首个角色 {role}）")

        actual = org.recorder.snapshot()
        _compare("messages", list(self.recording.get("messages") or []), actual["messages"])
        _compare("task_events", list(self.recording.get("task_events") or []), actual["task_events"])
        expected_actions = list(self.recording.get("human_actions") or [])
        actual_actions = list(actual["human_actions"])
        _compare_human_actions(expected_actions, actual_actions)


def _has_pending_replay_timeouts(org: Org) -> bool:
    """兼容只实现回放驱动最小接口的测试替身。"""
    check = getattr(org, "has_pending_replay_timeouts", None)
    return bool(check()) if callable(check) else False


def _timeout_request_ids(recording: Recording) -> list[str]:
    """按消息顺序提取录制中实际以 timeout 拒绝的协作请求 ID。"""
    request_ids: list[str] = []
    for message in recording.get("messages") or []:
        if not isinstance(message, dict) or message.get("event") != "collab_answered":
            continue
        payload = message.get("payload")
        request = payload.get("request") if isinstance(payload, dict) else None
        if not isinstance(request, dict) or request.get("reason") != "timeout":
            continue
        request_id = request.get("id")
        if isinstance(request_id, str) and request_id:
            request_ids.append(request_id)
    return request_ids


def _reject_scheduler_panics(org: Org, phase: str) -> None:
    """调度器捕获到异常时回放/对比不能报“已验证”。

    人类操作和事件都由调度线程执行；异常被 ``panic_handler`` 收进 ``panics`` 后
    循环仍会继续，若不检查就会得到“状态一致”的假阳性。
    """
    panics = getattr(org.scheduler, "panics", None) or []
    if not panics:
        return
    stage, exc = panics[0]
    raise _diverged(f"{phase}期间调度器捕获异常 {stage}: {type(exc).__name__}: {exc}（共 {len(panics)} 次）")


def _canonical_submit_payload(payload: Any) -> Any:
    """旧录制 submit payload 缺少 priority/deadline 时按默认值比较。"""
    if not isinstance(payload, dict):
        return payload
    normalized = copy.deepcopy(payload)
    normalized.setdefault("priority", 0)
    normalized.setdefault("deadline", None)
    return normalized


def _canonical_action(action: Any) -> Any:
    if not isinstance(action, dict):
        return action
    normalized = copy.deepcopy(action)
    if normalized.get("action") == "submit":
        normalized["payload"] = _canonical_submit_payload(normalized.get("payload"))
    return normalized


def _compare_human_actions(expected: list[Any], actual: list[Any]) -> None:
    """比较人类操作；``actor`` 与调度字段是后加字段，旧录制缺省时按旧默认值比较。"""
    limit = min(len(expected), len(actual))
    for index in range(limit):
        want = _canonical_action(expected[index])
        got = _canonical_action(actual[index])
        for field in ("action", "payload", "after_seq"):
            if want.get(field) != got.get(field):
                raise _diverged(f"human_actions 在第 {index} 项分叉：录制 {want!r}，回放 {got!r}")
        if "actor" in want and want.get("actor") != got.get("actor"):
            raise _diverged(f"human_actions 在第 {index} 项分叉：录制 {want!r}，回放 {got!r}")
    if len(expected) != len(actual):
        raise _diverged(f"human_actions 长度不一致：录制 {len(expected)}，回放 {len(actual)}")


def _canonical_message(message: Any) -> Any:
    """旧录制的任务快照缺少 priority/deadline 时补齐默认值再比较。"""
    if not isinstance(message, dict):
        return message
    normalized = copy.deepcopy(message)
    payload = normalized.get("payload")
    if isinstance(payload, dict) and isinstance(payload.get("task"), dict):
        task = payload["task"]
        task.setdefault("priority", 0)
        task.setdefault("deadline", None)
        # 旧录制没有协作追溯列表；回放总有空列表，按空列表归一化再比较。
        task.setdefault("collaborations", [])
    return normalized


def _compare(kind: str, expected: list[Any], actual: list[Any]) -> None:
    normalize = _canonical_message if kind == "messages" else (lambda item: item)
    limit = min(len(expected), len(actual))
    for index in range(limit):
        want = normalize(expected[index])
        got = normalize(actual[index])
        if want != got:
            raise _diverged(f"{kind} 在第 {index} 项分叉：录制 {want!r}，回放 {got!r}")
    if len(expected) != len(actual):
        raise _diverged(f"{kind} 长度不一致：录制 {len(expected)}，回放 {len(actual)}")


def _spec_from_recording(
    recording: Recording,
    *,
    invalid: Callable[[str], PlatoonError],
    action: str,
) -> OrgSpec:
    """从录制里的组织声明重建 ``OrgSpec``；错误文案由调用方（回放/对比）决定。"""
    data = recording.get("org")
    if not isinstance(data, dict):
        raise invalid(f"录制缺少组织声明，无法{action}")
    try:
        return parse_spec(data)
    except PlatoonError as exc:
        raise invalid(f"组织声明无法重建：{exc.reason or exc}") from exc


def _invalid(reason: str) -> PlatoonError:
    return PlatoonError(ERR_INVALID_RECORDING, reason=f"录制无法回放：{reason}")


def _diverged(reason: str) -> PlatoonError:
    return PlatoonError(ERR_REPLAY_DIVERGED, reason=f"回放与录制不一致：{reason}")


def replay(recording: Path, *, model: Any) -> Org:
    return Replayer(load_recording(recording), model=model).run()
