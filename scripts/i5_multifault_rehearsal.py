#!/usr/bin/env python3
"""P97 I5 多故障级联注入排练：一次实验内注入多个故障，修复一跳后推进到下一跳。

与 P93 八跳矩阵“每次只隔离一个故障跳、各自独立临时环境”不同，本排练在**同一个**
真实 ``platoon serve`` 进程与同一组八个 I5 合同替身上同时注入多个 503 故障，验证：

1. 基线：注入前八跳链路完整通过；
2. 同时注入多个故障跳后，链路停在链路顺序上最靠前的故障跳，并写入 ``audit.fault``；
3. 脚本调用真实 ``POST /api/redispatch`` 重派该跳，重派任务执行并交付
   ``i5-netlink-repair``；
4. 修复该跳后以**新的 attempt trace** 重跑链路，链路越过已修复跳、继续推进到
   下一个故障跳，再次定位、重派与收口；
5. 全部故障修复后以新的修复重放 trace 完成八跳，且 platoon 只收到与故障跳数量
   一致的重派任务，主/各 attempt/修复重放/重派 trace 两两分离。

脚本不生成任何预置结果：所有检查条件都来自真实 ``python -m platoon serve`` 子进程
的 HTTP 响应、合同替身 trace 尾部与任务快照。八个 I5 网络服务仍全部是明确标注的
``contract_double``，不宣称真实八项目、真实集群或 15 项目全量真实联调完成。

用法::

    python scripts/i5_multifault_rehearsal.py --contract-doubles
    python scripts/i5_multifault_rehearsal.py --contract-doubles --json
    python scripts/i5_multifault_rehearsal.py --contract-doubles \\
        --fault-hops certmesh,quicktunnel --report /tmp/i5-multifault.md
"""

from __future__ import annotations

import argparse
import importlib.util
import itertools
import json
import platform
import shlex
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REHEARSAL_PATH = ROOT / "scripts" / "i5_netlink_rehearsal.py"
DEFAULT_REPORT = ROOT / "docs" / "acceptance" / "p97-i5-multifault-cascade-report.md"

HOP_EVENTS = {"netlink.hop.start", "netlink.hop.end", "netlink.hop.failed"}
# 每次故障跳都会触发一次真实 POST /api/redispatch，组织脚本需要足够的 pm 回合，
# 让每个重派任务都能交付 i5-netlink-repair（默认 8 回合，超过八跳故障上限）。
MAX_FAULT_HOPS = 8
ORG_SPEC = """\
org: i5-multifault-rehearsal
roles:
  pm:
    reports_to: null
    budget: 100000
    model: scripted
"""
ORG_SCRIPT = "pm:\n" + "".join(
    "  - {action: deliver, status: success, artifact: i5-netlink-repair}\n" for _ in range(MAX_FAULT_HOPS)
)


def _load_rehearsal() -> ModuleType:
    """加载 P87 单故障排练脚本，复用其真实 serve 子进程与合同替身实现。"""
    spec = importlib.util.spec_from_file_location("i5_netlink_rehearsal", REHEARSAL_PATH)
    if spec is None or spec.loader is None:  # pragma: no cover - 仅在脚本缺失时触发
        raise RuntimeError(f"无法加载排练脚本：{REHEARSAL_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _new_trace_id() -> str:
    return f"0x{time.time_ns():016x}"


def _same_trace(rehearsal: ModuleType, value: Any, expected: str) -> bool:
    return bool(rehearsal._same_trace_id(value, expected))


def _ordered_hops(rehearsal: ModuleType, raw: str) -> list[str]:
    """按八跳链路顺序归一化故障跳；重复项报错。"""
    names = [item.strip() for item in raw.split(",") if item.strip()]
    unknown = [name for name in names if name not in rehearsal.HOP_NAMES]
    if unknown:
        raise ValueError(f"未知故障跳 {', '.join(unknown)}；可选：{', '.join(rehearsal.HOP_NAMES)}")
    if len(set(names)) != len(names):
        raise ValueError("故障跳重复；多故障排练要求每个故障跳只出现一次")
    if len(names) < 2:
        raise ValueError("多故障排练至少需要两个故障跳（例如 --fault-hops certmesh,logboat）")
    return [name for name in rehearsal.HOP_NAMES if name in set(names)]


def _attempt_evidence(
    rehearsal: ModuleType,
    events: list[dict[str, Any]],
    *,
    trace_id: str,
    fault_hop: str,
) -> dict[str, Any]:
    """逐条核对某次故障尝试 trace 的 hop 事件序列。"""
    index = rehearsal.HOP_NAMES.index(fault_hop)
    sequences: dict[str, list[str]] = {name: [] for name in rehearsal.HOP_NAMES}
    errors: list[str] = []
    hop_events = 0
    for event in events:
        name = str(event.get("event") or "")
        if name not in HOP_EVENTS or not _same_trace(rehearsal, event.get("trace"), trace_id):
            continue
        hop_events += 1
        kv = event.get("kv") if isinstance(event.get("kv"), dict) else {}
        hop = str(kv.get("hop") or "")
        if hop not in sequences:
            errors.append(f"未知 hop={hop!r}")
            continue
        if kv.get("chain_id") != rehearsal.CHAIN_ID:
            errors.append(f"{hop}: chain_id={kv.get('chain_id')!r}")
        if name == "netlink.hop.failed" and str(kv.get("status")) != "503":
            errors.append(f"{hop}: failed status={kv.get('status')!r}")
        sequences[hop].append(name)

    for position, hop in enumerate(rehearsal.HOP_NAMES):
        if position < index:
            expected = ["netlink.hop.start", "netlink.hop.end"]
        elif position == index:
            expected = ["netlink.hop.failed"]
        else:
            expected = []
        if sequences[hop] != expected:
            errors.append(f"{hop}: {sequences[hop]} != {expected}")

    return {
        "ok": not errors and hop_events == 2 * index + 1,
        "fault_hop": fault_hop,
        "hop_index": index + 1,
        "trace_id": trace_id,
        "hop_events": hop_events,
        "expected_hop_events": 2 * index + 1,
        "errors": errors,
    }


def _replay_evidence(
    rehearsal: ModuleType,
    events: list[dict[str, Any]],
    *,
    trace_id: str,
) -> dict[str, Any]:
    """核对修复重放 trace 是否八跳各写一次 start/end 且无 failed。"""
    sequences: dict[str, list[str]] = {name: [] for name in rehearsal.HOP_NAMES}
    errors: list[str] = []
    hop_events = 0
    for event in events:
        name = str(event.get("event") or "")
        if name not in HOP_EVENTS or not _same_trace(rehearsal, event.get("trace"), trace_id):
            continue
        hop_events += 1
        kv = event.get("kv") if isinstance(event.get("kv"), dict) else {}
        hop = str(kv.get("hop") or "")
        if hop not in sequences:
            errors.append(f"未知 hop={hop!r}")
            continue
        if kv.get("chain_id") != rehearsal.CHAIN_ID:
            errors.append(f"{hop}: chain_id={kv.get('chain_id')!r}")
        sequences[hop].append(name)

    for hop in rehearsal.HOP_NAMES:
        expected = ["netlink.hop.start", "netlink.hop.end"]
        if sequences[hop] != expected:
            errors.append(f"{hop}: {sequences[hop]} != {expected}")

    return {
        "ok": not errors and hop_events == len(rehearsal.HOP_NAMES) * 2,
        "trace_id": trace_id,
        "hop_events": hop_events,
        "expected_hop_events": len(rehearsal.HOP_NAMES) * 2,
        "errors": errors,
    }


def _redispatch(rehearsal: ModuleType, url: str, fault_hop: str, trace_id: str) -> tuple[int, str, str]:
    """调用真实 ``POST /api/redispatch``，返回（状态码、任务 ID、工作包）。"""
    work_package = f"i5:{fault_hop}"
    status, body = rehearsal._http_request(
        f"{url}/api/redispatch",
        method="POST",
        payload={
            "work_package": work_package,
            "reason": f"I5 cascade fault at {fault_hop}",
            "service": fault_hop,
            "detail": f"chain={rehearsal.CHAIN_ID} attempt_trace={trace_id} hop={fault_hop}",
        },
        timeout=15.0,
    )
    payload = rehearsal._json(body)
    task_id = ""
    if isinstance(payload, dict):
        task_value = payload.get("task")
        if isinstance(task_value, dict):
            task_id = str(task_value.get("id") or task_value.get("task_id") or "")
        elif isinstance(task_value, str):
            task_id = task_value
        if not task_id:
            task_id = str(payload.get("task_id") or "")
    return status, task_id, work_package


def _platoon_events(rehearsal: ModuleType, url: str) -> tuple[int, list[dict[str, Any]], str]:
    status, text = rehearsal._http_request(f"{url}/api/trace/tail?lines=500", timeout=10.0)
    return status, rehearsal._parse_trace_lines(text), text


def _collect(
    tmp: Path,
    *,
    fault_hops: list[str],
) -> tuple[list[Any], dict[str, dict[str, str]], dict[str, Any]]:
    rehearsal = _load_rehearsal()
    Check = rehearsal.Check
    checks: list[Any] = []

    spec_path = tmp / "org.yaml"
    script_path = tmp / "turns.yaml"
    spec_path.write_text(ORG_SPEC, encoding="utf-8")
    script_path.write_text(ORG_SCRIPT, encoding="utf-8")

    platoon_port = rehearsal._free_port()
    trace_id = _new_trace_id()

    doubles: dict[str, Any] = {}
    for name, role in rehearsal.HOPS:
        doubles[name] = rehearsal.HopDouble(
            name=name,
            role=role,
            port=rehearsal._free_port(),
            trace_id=trace_id,
            tmp=tmp,
        )
    registry_path = tmp / "i5-registry.json"

    components: dict[str, dict[str, str]] = {
        "platoon": {
            "mode": "python_subprocess",
            "detail": "python -m platoon serve (real HTTP + trace)",
        }
    }
    for name, _ in rehearsal.HOPS:
        components[name] = {"mode": doubles[name].mode, "detail": doubles[name].detail}

    extra: dict[str, Any] = {
        "chain_id": rehearsal.CHAIN_ID,
        "fault_hops": list(fault_hops),
        "baseline_trace_id": trace_id,
        "attempts": [],
        "serve": {},
        "metrics_tasks": {},
        "repaired_trace_id": "",
    }

    platoon = rehearsal.PlatoonServer(
        port=platoon_port,
        tmp=tmp,
        spec_path=spec_path,
        script_path=script_path,
        log_path=tmp / "platoon.log",
    )

    def _all_events() -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for name, _ in rehearsal.HOPS:
            events.extend(rehearsal._tail_events(doubles[name]))
        return events

    def _health(name: str) -> int:
        return rehearsal._http_request(f"{doubles[name].base_url}/healthz", timeout=5.0)[0]

    try:
        platoon.start()
        for double in doubles.values():
            double.start()
        rehearsal._write_registry(registry_path, trace_id=trace_id, doubles=doubles)
        rehearsal._wait_until(
            lambda: all(_health(name) == 200 for name in rehearsal.HOP_NAMES),
            timeout=30.0,
            interval=0.01,
            description="八跳合同替身健康检查",
        )
        proc = platoon._proc
        identity_ok = rehearsal._platoon_identity_ok(platoon.base_url)
        extra["serve"] = {
            "pid": int(proc.pid) if proc is not None else 0,
            "base_url": platoon.base_url,
            "health_status": rehearsal._http_request(f"{platoon.base_url}/healthz", timeout=5.0)[0],
            "identity": "platoon" if identity_ok else "mismatch",
            "listening": platoon._listening_logged(),
            "log": platoon.log_path.name,
        }
        checks.append(
            Check(
                "准备",
                "真实 platoon 与八个 I5 合同替身启动并完成健康基线",
                extra["serve"]["health_status"] == 200
                and identity_ok
                and extra["serve"]["listening"]
                and extra["serve"]["pid"] > 0,
                f"registry={registry_path.name}; platoon=python_subprocess; "
                f"pid={extra['serve']['pid']}; health={extra['serve']['health_status']}; "
                f"url={platoon.base_url}; identity={extra['serve']['identity']}; "
                "eight_services=contract_double",
            )
        )

        ok, completed, failed_hop, artifacts, error = rehearsal._run_chain(
            rehearsal.CHAIN_ID, trace_id, doubles
        )
        checks.append(
            Check(
                "基线链路",
                "注入故障前八跳链路完整通过",
                ok
                and len(completed) == len(rehearsal.HOPS)
                and all(artifacts.get(name) for name, _ in rehearsal.HOPS),
                f"hops={len(completed)}/{len(rehearsal.HOPS)}; failed_hop={failed_hop or '-'}; "
                f"trace={trace_id}; error={error or '-'}",
            )
        )

        for hop in fault_hops:
            doubles[hop].state.set_fault(True)
        injected = {hop: _health(hop) for hop in fault_hops}
        checks.append(
            Check(
                "多故障注入",
                "多个故障跳同时返回 503，其余跳保持健康",
                all(status == 503 for status in injected.values())
                and all(_health(name) == 200 for name in rehearsal.HOP_NAMES if name not in injected),
                f"fault_hops={','.join(fault_hops)}; "
                f"health={','.join(f'{hop}:{status}' for hop, status in injected.items())}",
            )
        )

        attempts: list[dict[str, Any]] = []
        for position, hop in enumerate(fault_hops):
            index = rehearsal.HOP_NAMES.index(hop)
            attempt_trace = _new_trace_id()
            hop_health = _health(hop)
            for double in doubles.values():
                with double.state.lock:
                    double.state.trace_id = attempt_trace
            ok, completed, failed_hop, _attempt_artifacts, error = rehearsal._run_chain(
                rehearsal.CHAIN_ID, attempt_trace, doubles
            )
            events = _all_events()
            evidence = _attempt_evidence(rehearsal, events, trace_id=attempt_trace, fault_hop=hop)
            audit_status, _ = rehearsal._http_request(
                f"{doubles['logboat'].base_url}/i5/audit-fault",
                method="POST",
                payload={
                    "chain_id": rehearsal.CHAIN_ID,
                    "fault_hop": hop,
                    "fault": "step_503",
                },
                timeout=10.0,
            )
            events = _all_events()
            audit_fault = [
                event
                for event in events
                if event.get("event") == "audit.fault"
                and _same_trace(rehearsal, event.get("trace"), attempt_trace)
                and isinstance(event.get("kv"), dict)
                and event["kv"].get("chain_id") == rehearsal.CHAIN_ID
                and event["kv"].get("fault_hop") == hop
            ]
            stopped_ok = (
                not ok
                and failed_hop == hop
                and completed == list(rehearsal.HOP_NAMES[:index])
                and audit_status == 200
                and len(audit_fault) == 1
                and hop_health == 503
            )
            checks.append(
                Check(
                    f"故障定位 #{position + 1}",
                    f"链路停在故障跳 {hop} 并写入 audit.fault",
                    stopped_ok,
                    f"fault_hop={hop}; hop_index={index + 1}; completed={len(completed)}; "
                    f"failed_hop={failed_hop or '-'}; audit_fault_events={len(audit_fault)}; "
                    f"trace={attempt_trace}; error={error or '-'}",
                )
            )

            status, task_id, work_package = _redispatch(rehearsal, platoon.base_url, hop, attempt_trace)
            checks.append(
                Check(
                    f"重派 #{position + 1}",
                    "脚本调用真实 POST /api/redispatch 并收到 202",
                    status == 202 and bool(task_id),
                    f"work_package={work_package}; status={status}; task={task_id or '-'}",
                )
            )

            _, platoon_events, _ = _platoon_events(rehearsal, platoon.base_url)
            redispatch_events = [
                event
                for event in platoon_events
                if event.get("event") == "platoon.redispatch"
                and isinstance(event.get("kv"), dict)
                and event["kv"].get("work_package") == work_package
                and event["kv"].get("task") == task_id
            ]
            redispatch_trace = str(redispatch_events[-1].get("trace") or "") if redispatch_events else ""

            def _terminal(target: str) -> dict[str, Any] | None:
                if not target:
                    return None
                code, body = rehearsal._http_request(f"{platoon.base_url}/tasks/{target}", timeout=10.0)
                if code != 200:
                    return None
                snapshot = rehearsal._json(body)
                if not isinstance(snapshot, dict):
                    return None
                return snapshot if snapshot.get("state") in rehearsal.TERMINAL_STATES else None

            snapshot = rehearsal._wait_until(
                lambda target=task_id: _terminal(target),
                timeout=30.0,
                interval=0.01,
                description=f"I5 多故障重派任务 #{position + 1} 进入终态",
            )
            result = snapshot.get("result") if isinstance(snapshot.get("result"), dict) else {}
            checks.append(
                Check(
                    f"重派收口 #{position + 1}",
                    "platoon 重派任务执行并交付 i5-netlink-repair",
                    snapshot.get("state") == "succeeded" and result.get("artifact") == "i5-netlink-repair",
                    f"task={task_id}; state={snapshot.get('state')}; "
                    f"artifact={result.get('artifact')}; trace={redispatch_trace or '-'}",
                )
            )

            _note_status, _ = rehearsal._http_request(
                f"{doubles['logboat'].base_url}/i5/redispatch",
                method="POST",
                payload={
                    "chain_id": rehearsal.CHAIN_ID,
                    "fault_hop": hop,
                    "result": "accepted",
                    "task": task_id,
                },
                timeout=10.0,
            )
            logboat_events = rehearsal._tail_events(doubles["logboat"])
            netlink_notes = [
                event
                for event in logboat_events
                if event.get("event") == "netlink.redispatch"
                and isinstance(event.get("kv"), dict)
                and event["kv"].get("chain_id") == rehearsal.CHAIN_ID
                and event["kv"].get("fault_hop") == hop
                and event["kv"].get("task") == task_id
            ]

            attempts.append(
                {
                    "index": position + 1,
                    "hop": hop,
                    "hop_index": index + 1,
                    "trace_id": attempt_trace,
                    "completed": list(completed),
                    "completed_count": len(completed),
                    "failed_hop": failed_hop,
                    "health_status": hop_health,
                    "audit_fault_events": len(audit_fault),
                    "netlink_redispatch_events": len(netlink_notes),
                    "task_id": task_id,
                    "work_package": work_package,
                    "task_state": str(snapshot.get("state") or ""),
                    "artifact": str(result.get("artifact") or ""),
                    "redispatch_trace_id": redispatch_trace,
                    "redispatch_trace_events": len(redispatch_events),
                    "trace_evidence": evidence,
                }
            )

            doubles[hop].state.set_fault(False)
            rehearsal._wait_until(
                lambda target=hop: _health(target) == 200,
                timeout=15.0,
                interval=0.01,
                description=f"故障跳 {hop} 恢复健康",
            )

        advance_ok = True
        advance_detail: list[str] = []
        for previous, current in itertools.pairwise(attempts):
            advanced = (
                current["completed_count"] > previous["completed_count"]
                and previous["hop"] in current["completed"]
            )
            advance_ok = advance_ok and advanced
            advance_detail.append(
                f"{previous['hop']}->{current['hop']}: "
                f"{previous['completed_count']}->{current['completed_count']}"
            )
        checks.append(
            Check(
                "级联推进",
                "修复前一跳后链路越过已修复跳并推进到下一个故障跳",
                advance_ok,
                "; ".join(advance_detail) or "单故障跳，无推进校验",
            )
        )

        trace_ids = [attempt["trace_id"] for attempt in attempts]
        redispatch_traces = [attempt["redispatch_trace_id"] for attempt in attempts]
        task_ids = [attempt["task_id"] for attempt in attempts]
        work_packages = [attempt["work_package"] for attempt in attempts]
        per_attempt_ok = all(
            attempt["trace_evidence"]["ok"]
            and attempt["audit_fault_events"] == 1
            and attempt["netlink_redispatch_events"] == 1
            and attempt["redispatch_trace_events"] == 1
            and attempt["task_state"] == "succeeded"
            and attempt["artifact"] == "i5-netlink-repair"
            for attempt in attempts
        )
        checks.append(
            Check(
                "逐跳重派收口",
                "每个故障跳各自一次 audit.fault、netlink.redispatch、platoon.redispatch 与重派任务",
                per_attempt_ok
                and len(set(task_ids)) == len(task_ids)
                and len(set(work_packages)) == len(work_packages)
                and all(task_ids),
                "attempts="
                + "; ".join(
                    f"{attempt['hop']}:audit={attempt['audit_fault_events']},"
                    f"netlink={attempt['netlink_redispatch_events']},"
                    f"platoon={attempt['redispatch_trace_events']},"
                    f"task={attempt['task_id'] or '-'},"
                    f"hops={attempt['trace_evidence']['hop_events']}/"
                    f"{attempt['trace_evidence']['expected_hop_events']}"
                    for attempt in attempts
                ),
            )
        )

        repaired_trace = _new_trace_id()
        for double in doubles.values():
            with double.state.lock:
                double.state.trace_id = repaired_trace
        repaired_ok, repaired_completed, repaired_failed, repaired_artifacts, repaired_error = (
            rehearsal._run_chain(rehearsal.CHAIN_ID, repaired_trace, doubles)
        )
        metrics_status, metrics_body = rehearsal._http_request(f"{platoon.base_url}/metrics", timeout=10.0)
        metrics_payload = rehearsal._json(metrics_body)
        tasks_metrics: dict[str, Any] = {}
        metrics_ok = False
        if metrics_status == 200 and isinstance(metrics_payload, dict):
            tasks_metrics = metrics_payload.get("tasks", {})
            metrics_ok = (
                tasks_metrics.get("total") == len(attempts)
                and tasks_metrics.get("non_terminal") == 0
                and tasks_metrics.get("terminal", {}).get("succeeded") == len(attempts)
            )
        extra["metrics_tasks"] = {
            "total": tasks_metrics.get("total"),
            "non_terminal": tasks_metrics.get("non_terminal"),
            "succeeded": tasks_metrics.get("terminal", {}).get("succeeded"),
        }
        checks.append(
            Check(
                "全链修复重放",
                "全部故障修复后八跳重放成功且 platoon 重派任务数与故障跳数一致",
                repaired_ok
                and len(repaired_completed) == len(rehearsal.HOPS)
                and all(repaired_artifacts.get(name) for name, _ in rehearsal.HOPS)
                and metrics_ok,
                f"hops={len(repaired_completed)}/{len(rehearsal.HOPS)}; "
                f"failed_hop={repaired_failed or '-'}; trace={repaired_trace}; "
                f"tasks_total={tasks_metrics.get('total')}; "
                f"non_terminal={tasks_metrics.get('non_terminal')}; "
                f"succeeded={tasks_metrics.get('terminal', {}).get('succeeded')}; "
                f"error={repaired_error or '-'}",
            )
        )

        events = _all_events()
        replay = _replay_evidence(rehearsal, events, trace_id=repaired_trace)
        chain_traces = [trace_id, *trace_ids, repaired_trace]
        chain_traces_unique = len(set(chain_traces)) == len(chain_traces)
        # 真实 platoon serve 进程内所有 HTTP 请求共享同一 trace 上下文，因此多次
        # ``platoon.redispatch`` 的 trace id 相同；这里要求重派 trace 与基线/各次
        # 故障尝试/修复重放 trace 分离，并按工作包与任务 ID 逐次区分事件。
        redispatch_traces_isolated = all(
            redispatch and not any(_same_trace(rehearsal, redispatch, other) for other in chain_traces)
            for redispatch in redispatch_traces
        )
        platoon_status, platoon_events, _ = _platoon_events(rehearsal, platoon.base_url)
        final_redispatches = [
            event
            for event in platoon_events
            if event.get("event") == "platoon.redispatch"
            and isinstance(event.get("kv"), dict)
            and event["kv"].get("work_package") in work_packages
        ]
        healthy = sum(1 for name in rehearsal.HOP_NAMES if _health(name) == 200)
        checks.append(
            Check(
                "全链收口",
                "八跳恢复全健康，多故障 trace 与重派 trace 分离且重派事件可回溯",
                healthy == len(rehearsal.HOPS)
                and platoon_status == 200
                and len(final_redispatches) == len(attempts)
                and replay["ok"]
                and chain_traces_unique
                and redispatch_traces_isolated,
                f"healthy={healthy}/{len(rehearsal.HOPS)}; platoon_http={platoon_status}; "
                f"redispatch_events={len(final_redispatches)}/{len(attempts)}; "
                f"repaired_hops={replay['hop_events']}/{replay['expected_hop_events']}; "
                f"chain_traces_unique={'yes' if chain_traces_unique else 'no'}; "
                f"redispatch_traces_isolated={'yes' if redispatch_traces_isolated else 'no'}; "
                f"replay_errors={len(replay['errors'])}",
            )
        )

        extra.update(
            {
                "attempts": attempts,
                "repaired_trace_id": repaired_trace,
                "replay_evidence": replay,
                "chain_trace_separation_ok": chain_traces_unique,
                "redispatch_trace_isolated": redispatch_traces_isolated,
                "task_ids": task_ids,
                "work_packages": work_packages,
                "redispatch_trace_ids": redispatch_traces,
                "attempt_trace_ids": trace_ids,
            }
        )
    except Exception as exc:
        checks.append(
            Check(
                "排练失败",
                "I5 多故障级联排练未完成",
                False,
                f"{type(exc).__name__}: {exc}",
            )
        )
    finally:
        for double in doubles.values():
            double.stop()
        platoon.stop()

    return checks, components, extra


def _git(rehearsal: ModuleType, *args: str) -> str:
    return rehearsal._git(*args)


def _render(
    rehearsal: ModuleType,
    checks: list[Any],
    components: dict[str, dict[str, str]],
    extra: dict[str, Any],
    *,
    started: float,
    tmp_name: str,
    command: str,
) -> str:
    escape = rehearsal._escape
    sanitize = lambda text: rehearsal._sanitize(text, tmp_name=tmp_name)  # noqa: E731
    passed = sum(1 for check in checks if check.ok)
    failed = len(checks) - passed
    status = "通过" if failed == 0 else "失败"
    branch = _git(rehearsal, "rev-parse", "--abbrev-ref", "HEAD")
    commit = _git(rehearsal, "rev-parse", "--short", "HEAD")
    now = datetime.now(UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    modes = "；".join(f"{name}={item['mode']}" for name, item in components.items())
    serve = extra.get("serve", {}) if isinstance(extra.get("serve"), dict) else {}
    attempts = extra.get("attempts", []) if isinstance(extra.get("attempts"), list) else []
    metrics = extra.get("metrics_tasks", {}) if isinstance(extra.get("metrics_tasks"), dict) else {}

    lines = [
        "# P97 · I5 多故障级联注入排练报告",
        "",
        f"> 生成时间：{now}",
        f"> 分支 / 提交：`{branch}` / `{commit}`",
        f"> 环境：Python {platform.python_version()}，{platform.system()} {platform.release()}",
        f"> 命令：`{sanitize(command).replace('`', '')}`",
        f"> 结论：**{status}**（{passed}/{len(checks)}）",
        "",
        "## 组件模式",
        "",
        "| 组件 | 模式 | 说明 |",
        "| --- | --- | --- |",
    ]
    for name, item in components.items():
        lines.append(f"| {escape(name)} | `{escape(item['mode'])}` | {escape(sanitize(item['detail']))} |")
    lines.extend(
        [
            "",
            "## 排练参数",
            "",
            f"- chain id：`{extra.get('chain_id', '-')}`",
            f"- 同时注入故障跳：`{', '.join(extra.get('fault_hops', []))}`",
            f"- 基线 trace id：`{extra.get('baseline_trace_id', '-')}`",
            f"- 修复重放 trace id：`{extra.get('repaired_trace_id', '-')}`",
            f"- 真实 serve 子进程：pid=`{serve.get('pid', 0)}`；"
            f"url=`{serve.get('base_url', '-')}`；"
            f"health={serve.get('health_status', 0)}；"
            f"identity={serve.get('identity', '-')}；"
            f"listening={'yes' if serve.get('listening') else 'no'}",
            f"- 重派任务数：`{metrics.get('total')}`；非终态 `{metrics.get('non_terminal')}`；"
            f"成功 `{metrics.get('succeeded')}`",
            "",
            "## 级联明细",
            "",
            "| # | 故障跳 | 跳序 | attempt trace | 已完成跳 | 停在第几跳 | 503 健康 | "
            "audit.fault | 重派 trace | 任务 | 交付 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for attempt in attempts:
        evidence = attempt.get("trace_evidence", {})
        lines.append(
            f"| {attempt.get('index')} | {escape(str(attempt.get('hop')))} | "
            f"{attempt.get('hop_index')} | `{attempt.get('trace_id')}` | "
            f"{attempt.get('completed_count')} | {escape(str(attempt.get('failed_hop') or '-'))} | "
            f"{attempt.get('health_status')} | {attempt.get('audit_fault_events')} | "
            f"`{attempt.get('redispatch_trace_id') or '-'}` | "
            f"{escape(str(attempt.get('task_id') or '-'))} | "
            f"{escape(str(attempt.get('artifact') or '-'))}"
            f"（hop 事件 {evidence.get('hop_events')}/{evidence.get('expected_hop_events')}） |"
        )
    lines.extend(
        [
            "",
            "## 检查明细",
            "",
            "| # | 阶段 | 检查 | 实际 | 结果 |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for index, check in enumerate(checks, 1):
        outcome = "通过" if check.ok else "失败"
        lines.append(
            f"| {index} | {escape(check.section)} | {escape(check.title)} | "
            f"{escape(sanitize(check.detail))} | {outcome} |"
        )
    lines.extend(
        [
            "",
            "## 边界与未宣称项",
            "",
            "- 本次真实组件：`platoon serve`（真实子进程 HTTP + tracekit）；quicktunnel、"
            "cake-control、tun-cake、fwdstack、certwarden、certmesh、logboat、gopaste 八个 "
            "I5 链路跳仍全部为明确标注的进程内合同替身，不是八跳链路使用的真实服务进程。",
            "- 多故障指同一实验内同时在多个合同替身跳注入 503，并由脚本按链路顺序逐跳修复；"
            "故障注入与清除都由排练脚本完成，platoon 重派任务以组织脚本交付 "
            "`i5-netlink-repair` 记录修复收口。",
            "- 合同替身实现了 I2 的 `/healthz`、Prometheus 文本 `/metrics`、`/version`、"
            "`/api/trace/tail` 与链路动作，并写入 `netlink.hop.start` / `netlink.hop.end` / "
            "`netlink.hop.failed` / `audit.chain` / `audit.fault` / `netlink.redispatch` 事件；"
            "这些结果只证明 platoon 侧重派、级联推进与 tracekit 链路契约，不证明真实网络"
            "服务的转发、证书签发、审计或分享能力。",
            "- 本次不是真实集群故障注入，也不是真实八项目或 15 项目全量真实联调；"
            "quicktunnel、certmesh、logboat、gopaste 仍处于设计阶段。",
            "- 本轮不宣称 I5 网络全家桶已在真实八项目或真实集群完成，"
            "不宣称 15 个项目全量真实联调完成，也不创建 tag 或修改版本号。",
            f"- 汇总：组件模式 {modes}；耗时 {time.monotonic() - started:.1f}s。",
            "",
        ]
    )
    return "\n".join(lines)


def _command_line() -> str:
    return " ".join(shlex.quote(part) for part in [sys.executable, *sys.argv])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P97 I5 多故障级联注入排练")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT, help="Markdown 报告路径")
    parser.add_argument(
        "--fault-hops",
        default="quicktunnel,certmesh",
        help="同时注入故障的链路跳，逗号分隔且至少两个；按八跳链路顺序处理",
    )
    parser.add_argument(
        "--contract-doubles",
        action="store_true",
        help="声明八个 I5 网络服务使用合同替身（本排练只支持合同替身八跳）",
    )
    parser.add_argument("--json", action="store_true", help="向 stdout 输出 JSON 摘要")
    args = parser.parse_args(argv)

    rehearsal = _load_rehearsal()
    try:
        fault_hops = _ordered_hops(rehearsal, args.fault_hops)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="platoon-p97-i5-multifault-") as tmp_name:
        checks, components, extra = _collect(Path(tmp_name), fault_hops=fault_hops)
        report_text = _render(
            rehearsal,
            checks,
            components,
            extra,
            started=started,
            tmp_name=tmp_name,
            command=_command_line(),
        )

    report = args.report
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(report_text, encoding="utf-8")

    attempts = extra.get("attempts", []) if isinstance(extra.get("attempts"), list) else []
    passed = sum(1 for check in checks if check.ok)
    summary = {
        "ok": passed == len(checks),
        "total": len(checks),
        "passed": passed,
        "failed": len(checks) - passed,
        "report": str(report),
        "components": components,
        "chain_id": extra.get("chain_id", ""),
        "fault_hops": list(fault_hops),
        "fault_count": len(fault_hops),
        "baseline_trace_id": extra.get("baseline_trace_id", ""),
        "repaired_trace_id": extra.get("repaired_trace_id", ""),
        "attempt_trace_ids": extra.get("attempt_trace_ids", []),
        "redispatch_trace_ids": extra.get("redispatch_trace_ids", []),
        "task_ids": extra.get("task_ids", []),
        "work_packages": extra.get("work_packages", []),
        "chain_trace_separation_ok": bool(extra.get("chain_trace_separation_ok")),
        "redispatch_trace_isolated": bool(extra.get("redispatch_trace_isolated")),
        "attempts": attempts,
        "metrics_tasks": extra.get("metrics_tasks", {}),
        "serve": extra.get("serve", {}),
        "replay_evidence": extra.get("replay_evidence", {}),
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(f"验收报告：{report}")
        print(f"结果：{passed}/{len(checks)} 通过")
        for check in checks:
            if not check.ok:
                print(f"FAIL {check.section} / {check.title}: {check.detail}", file=sys.stderr)
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
