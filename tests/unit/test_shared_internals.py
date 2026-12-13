"""P69 去重后抽出的共享内部工具：原子写 JSON 与从录制重建组织声明。

这些函数原先在 ``recorder`` / ``membership`` / ``replay`` / ``compare`` 里各有一份
实现；用例锁定抽出后的行为（文件落盘形状与原错误文案）不漂移。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from platoon._io import write_json_atomic
from platoon.compare import _recording_spec
from platoon.errors import ERR_INVALID_RECORDING, PlatoonError
from platoon.recorder import Recorder, load_recording
from platoon.replay import _invalid as replay_invalid
from platoon.replay import _spec_from_recording

ORG = {
    "org": "shared-internals",
    "roles": {"pm": {"reports_to": None, "budget": 100, "model": "scripted"}},
}


def test_write_json_atomic_writes_payload_and_leaves_no_tmp_file(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "state.json"

    result = write_json_atomic(target, {"b": 2, "a": 1})

    assert result == target
    assert json.loads(target.read_text(encoding="utf-8")) == {"a": 1, "b": 2}
    assert [path.name for path in target.parent.iterdir()] == ["state.json"]


def test_write_json_atomic_accepts_pid_style_tmp_name(tmp_path: Path) -> None:
    target = tmp_path / "members.json"
    target.write_text('{"stale": true}', encoding="utf-8")

    write_json_atomic(target, {"version": 1}, tmp_name=".members.1234.tmp")

    assert json.loads(target.read_text(encoding="utf-8")) == {"version": 1}
    assert sorted(path.name for path in tmp_path.iterdir()) == ["members.json"]


def test_write_json_atomic_uses_default_for_non_json_values(tmp_path: Path) -> None:
    target = tmp_path / "audit.json"

    write_json_atomic(target, {"path": Path("/tmp/x")}, default=str)

    assert json.loads(target.read_text(encoding="utf-8")) == {"path": "/tmp/x"}


def test_recorder_export_still_roundtrips_through_load_recording(tmp_path: Path) -> None:
    recorder = Recorder(org_spec=ORG)
    recorder.record_message(source="human", target="agent:pm", event="submit")
    target = tmp_path / "recordings" / "run.json"

    exported = recorder.export(target, metadata={"tasks": {"t1": {"state": "succeeded"}}})

    assert exported == target
    recording = load_recording(exported)
    assert recording["org"] == ORG
    assert recording["tasks"] == {"t1": {"state": "succeeded"}}
    assert [path.name for path in target.parent.iterdir()] == ["run.json"]


def test_spec_from_recording_rebuilds_spec_and_keeps_phase_specific_errors() -> None:
    spec = _spec_from_recording({"org": ORG}, invalid=replay_invalid, action="回放")
    assert spec.name == "shared-internals"

    recording: dict[str, Any] = {}
    with pytest.raises(PlatoonError) as replay_error:
        _spec_from_recording(recording, invalid=replay_invalid, action="回放")
    assert replay_error.value.code == ERR_INVALID_RECORDING
    assert replay_error.value.reason == "录制无法回放：录制缺少组织声明，无法回放"

    with pytest.raises(PlatoonError) as compare_error:
        _recording_spec(recording)
    assert compare_error.value.code == ERR_INVALID_RECORDING
    assert compare_error.value.reason == "录制无法对比：录制缺少组织声明，无法对比"


def test_spec_from_recording_reports_invalid_spec_with_original_reason() -> None:
    recording = {"org": {"org": "broken", "roles": {}}}

    with pytest.raises(PlatoonError) as error:
        _spec_from_recording(recording, invalid=replay_invalid, action="回放")

    assert error.value.code == ERR_INVALID_RECORDING
    assert "组织声明无法重建" in (error.value.reason or "")
