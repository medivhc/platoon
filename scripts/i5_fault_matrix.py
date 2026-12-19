#!/usr/bin/env python3
"""P93 I5 八跳故障注入矩阵：逐个链路跳验证故障定位、重派、修复与重放。

读取 ``scripts/i5_netlink_rehearsal.py`` 的八跳顺序，对每一跳在独立临时环境
分别执行一次 ``--fault-hop <hop>`` 子排练：启动真实 ``platoon serve`` 与八个
明确标注的进程内合同替身，校验链路在指定跳返回 503、写入 ``audit.fault``、
由真实 ``POST /api/redispatch`` 重派并收口 ``i5-netlink-repair``、修复后以新的
修复重放 trace id 完成八跳并能从 trace 回溯重派。矩阵汇总每次子排练的 JSON 摘要
与 Markdown 报告，输出每跳的故障前完成跳数、观察到的 ``failed_hop``、主 trace id、
修复重放 trace id、重派 trace id 与任务 ID，以及通过/失败的检查计数；P95 追加逐跳校验
三 trace 的 ``trace_contract``（NDJSON 字段、逐跳序列、事件集合与事件计数）。

八个 I5 网络服务仍全部是合同替身；显式传入的真实 ``tun-cake`` / certwarden /
cake-control / fwdstack / tun-cake-probe / agent-runtime / agent-fleet / tracekit
探针与 P88–P92 相同，只作为各次排练的独立边界证据，不替代八跳链路，也不宣称
I5 网络全家桶已在真实八项目或 15 项目全量联调完成。

用法::

    python scripts/i5_fault_matrix.py --contract-doubles
    python scripts/i5_fault_matrix.py --contract-doubles --json
    python scripts/i5_fault_matrix.py --contract-doubles \\
        --hops certmesh,gopaste --report /tmp/i5-matrix.md
    python scripts/i5_fault_matrix.py --contract-doubles \\
        --tracekit /tmp/opencode/p92-bin/tracekit
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shlex
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REHEARSAL = ROOT / "scripts" / "i5_netlink_rehearsal.py"
DEFAULT_REPORT = ROOT / "docs" / "acceptance" / "p93-i5-fault-matrix-report.md"

# 顺序与 i5_netlink_rehearsal.py 的 I5 八跳一致：
# 隧道 → 控制策略 → 整形 → 转发 → 公网证书 → 私网身份 → 审计 → 内容分享。
HOPS: tuple[tuple[str, str], ...] = (
    ("quicktunnel", "tunnel"),
    ("cake-control", "control-plane"),
    ("tun-cake", "shaper"),
    ("fwdstack", "forwarder"),
    ("certwarden", "public-ca"),
    ("certmesh", "private-identity"),
    ("logboat", "audit"),
    ("gopaste", "share"),
)
HOP_NAMES = tuple(name for name, _ in HOPS)
HOP_ROLES = dict(HOPS)


@dataclass
class HopRun:
    index: int
    hop: str
    role: str
    ok: bool
    checks_total: int
    checks_passed: int
    checks_failed: int
    fault_completed: int
    failed_hop: str
    fault_health_status: int
    trace_id: str
    repaired_trace_id: str
    redispatch_trace_id: str
    trace_boundary: dict[str, Any]
    trace_contract: dict[str, Any]
    task_id: str
    error: str

    def to_summary(self) -> dict[str, Any]:
        boundary = self.trace_boundary if isinstance(self.trace_boundary, dict) else {}
        contract = self.trace_contract if isinstance(self.trace_contract, dict) else {}
        return {
            "hop": self.hop,
            "hop_index": self.index + 1,
            "role": self.role,
            "ok": self.ok,
            "expected_completed": self.index,
            "fault_completed": self.fault_completed,
            "failed_hop": self.failed_hop,
            "fault_health_status": self.fault_health_status,
            "checks_total": self.checks_total,
            "checks_passed": self.checks_passed,
            "checks_failed": self.checks_failed,
            "trace_id": self.trace_id,
            "repaired_trace_id": self.repaired_trace_id,
            "redispatch_trace_id": self.redispatch_trace_id,
            "trace_boundary_ok": boundary.get("ok") is True,
            "main_trace_hop_events": _as_int(boundary.get("main_hop_events")),
            "main_trace_failed_events": _as_int(boundary.get("main_failed_events")),
            "main_audit_fault_events": _as_int(boundary.get("main_audit_fault_events")),
            "main_netlink_redispatch_events": _as_int(boundary.get("main_netlink_redispatch_events")),
            "repaired_trace_hop_events": _as_int(boundary.get("repaired_hop_events")),
            "repaired_trace_failed_events": _as_int(boundary.get("repaired_failed_events")),
            "repaired_audit_chain_events": _as_int(boundary.get("repaired_audit_chain_events")),
            "redispatch_trace_events": _as_int(boundary.get("redispatch_trace_events")),
            "trace_contract_ok": contract.get("ok") is True,
            "main_trace_total_events": _as_int(contract.get("main_events")),
            "repaired_trace_total_events": _as_int(contract.get("repaired_events")),
            "main_contract_hop_start_events": _as_int(contract.get("main_hop_start_events")),
            "main_contract_hop_end_events": _as_int(contract.get("main_hop_end_events")),
            "main_contract_hop_failed_events": _as_int(contract.get("main_hop_failed_events")),
            "main_contract_audit_chain_events": _as_int(contract.get("main_audit_chain_events")),
            "main_contract_fault_injected_events": _as_int(contract.get("main_fault_injected_events")),
            "main_contract_fault_repaired_events": _as_int(contract.get("main_fault_repaired_events")),
            "repaired_contract_hop_start_events": _as_int(contract.get("repaired_hop_start_events")),
            "repaired_contract_hop_end_events": _as_int(contract.get("repaired_hop_end_events")),
            "repaired_contract_hop_failed_events": _as_int(contract.get("repaired_hop_failed_events")),
            "repaired_contract_audit_chain_events": _as_int(contract.get("repaired_audit_chain_events")),
            "platoon_contract_redispatch_events": _as_int(contract.get("platoon_redispatch_events")),
            "trace_contract_schema_ok": contract.get("schema_ok") is True,
            "trace_contract_sequence_ok": contract.get("sequence_ok") is True,
            "trace_contract_event_set_ok": contract.get("event_set_ok") is True,
            "trace_contract_schema_errors": _as_int(contract.get("schema_errors")),
            "trace_contract_sequence_errors": _as_int(contract.get("sequence_errors")),
            "trace_contract_event_count_errors": _as_int(contract.get("event_count_errors")),
            "task_id": self.task_id,
            "error": self.error,
        }


def _git(*args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError:
        return "unknown"
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def _command_line() -> str:
    script = Path(sys.argv[0])
    shown = "scripts/i5_fault_matrix.py" if script.resolve() == Path(__file__).resolve() else str(script)
    return shlex.join([Path(sys.executable).name, shown, *sys.argv[1:]])


def _escape(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _as_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return 0


def _selected_hops(raw: str) -> list[str]:
    selected = [part.strip() for part in raw.split(",") if part.strip()]
    if not selected:
        raise ValueError(f"--hops 不能为空；可选：{', '.join(HOP_NAMES)}")
    unknown = [name for name in selected if name not in HOP_NAMES]
    if unknown:
        raise ValueError(f"未知链路跳 {', '.join(unknown)}；可选：{', '.join(HOP_NAMES)}")
    wanted = set(selected)
    return [name for name in HOP_NAMES if name in wanted]


def _child_command(args: argparse.Namespace, *, hop: str, report: Path) -> list[str]:
    command = [sys.executable, str(REHEARSAL)]
    if args.contract_doubles:
        command.append("--contract-doubles")
    passthrough = (
        ("tun_cake", "--tun-cake"),
        ("certwarden", "--certwarden"),
        ("cake_control", "--cake-control"),
        ("fwdstack", "--fwdstack"),
        ("tun_cake_probe", "--tun-cake-probe"),
        ("agent_runtime", "--agent-runtime"),
        ("agent_fleet", "--agent-fleet"),
        ("tracekit", "--tracekit"),
    )
    for attribute, flag in passthrough:
        value = getattr(args, attribute)
        if value:
            command.extend([flag, str(value)])
    if args.require_real:
        command.append("--require-real")
    command.extend(["--fault-hop", hop, "--report", str(report), "--json"])
    return command


def _failed_run(index: int, hop: str, error: str, *, payload: dict[str, Any] | None = None) -> HopRun:
    data = payload if isinstance(payload, dict) else {}
    total = _as_int(data.get("total"))
    passed = _as_int(data.get("passed"))
    boundary = data.get("trace_boundary")
    contract = data.get("trace_contract")
    return HopRun(
        index=index,
        hop=hop,
        role=HOP_ROLES[hop],
        ok=False,
        checks_total=total,
        checks_passed=passed,
        checks_failed=max(total - passed, 0),
        fault_completed=_as_int(data.get("fault_completed")),
        failed_hop=str(data.get("failed_hop") or ""),
        fault_health_status=_as_int(data.get("fault_health_status")),
        trace_id=str(data.get("trace_id") or ""),
        repaired_trace_id=str(data.get("repaired_trace_id") or ""),
        redispatch_trace_id=str(data.get("redispatch_trace_id") or ""),
        trace_boundary=boundary if isinstance(boundary, dict) else {},
        trace_contract=contract if isinstance(contract, dict) else {},
        task_id=str(data.get("task_id") or ""),
        error=error,
    )


def _run_hop(
    args: argparse.Namespace,
    *,
    index: int,
    hop: str,
    report: Path,
) -> tuple[HopRun, dict[str, dict[str, str]]]:
    command = _child_command(args, hop=hop, report=report)
    env = os.environ.copy()
    result: subprocess.CompletedProcess[str] | None = None
    for attempt in range(3):
        try:
            result = subprocess.run(
                command,
                cwd=ROOT,
                env=env,
                text=True,
                capture_output=True,
                timeout=120,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return _failed_run(index, hop, "子排练超时：120s"), {}
        except OSError as exc:
            return _failed_run(index, hop, f"{type(exc).__name__}: {exc}"), {}
        # 并行隔离排练的临时端口由内核随机分配，极小概率与并发子排练撞端口；
        # 仅对明确的 Address already in use 瞬态错误重跑该跳，失败报告会被新尝试覆盖。
        if (
            attempt < 2
            and result.returncode != 0
            and "Address already in use" in (result.stdout + result.stderr)
        ):
            time.sleep(0.05 * (attempt + 1))
            continue
        break
    assert result is not None

    payload: dict[str, Any] | None = None
    try:
        parsed = json.loads(result.stdout)
    except ValueError:
        parsed = None
    if isinstance(parsed, dict):
        payload = parsed

    components: dict[str, dict[str, str]] = {}
    if payload is not None and isinstance(payload.get("components"), dict):
        components = {
            str(name): {
                "mode": str(item.get("mode", "")),
                "detail": str(item.get("detail", "")),
            }
            for name, item in payload["components"].items()
            if isinstance(item, dict)
        }

    if result.returncode != 0 or payload is None:
        failed_checks: list[str] = []
        if report.is_file():
            try:
                for line in report.read_text(encoding="utf-8").splitlines():
                    if not line.rstrip().endswith("| 失败 |"):
                        continue
                    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
                    if len(cells) >= 3:
                        failed_checks.append(
                            f"{cells[1]} / {cells[2]}: {cells[3] if len(cells) >= 4 else '无详情'}"
                        )
            except OSError:
                failed_checks = []
        if failed_checks:
            detail = " / ".join(failed_checks)[:600]
        else:
            lines = (result.stderr or result.stdout or "").strip().splitlines()
            detail = " / ".join(line.strip() for line in lines[-2:] if line.strip())[:600]
        error = f"rc={result.returncode}; {detail or 'missing JSON summary'}"
        return _failed_run(index, hop, error, payload=payload), components

    trace_id = str(payload.get("trace_id") or "")
    repaired_trace_id = str(payload.get("repaired_trace_id") or "")
    redispatch_trace_id = str(payload.get("redispatch_trace_id") or "")
    task_id = str(payload.get("task_id") or "")
    failed_hop = str(payload.get("failed_hop") or "")
    fault_completed = _as_int(payload.get("fault_completed"))
    fault_health = _as_int(payload.get("fault_health_status"))
    total = _as_int(payload.get("total"))
    passed = _as_int(payload.get("passed"))
    issues: list[str] = []
    if payload.get("ok") is not True:
        issues.append(f"子排练未通过（{passed}/{total}）")
    if payload.get("fault_hop") != hop:
        issues.append(f"fault_hop={payload.get('fault_hop')!r} 与目标 {hop!r} 不一致")
    if failed_hop != hop:
        issues.append(f"观察到的 failed_hop={failed_hop!r} 与目标 {hop!r} 不一致")
    if fault_completed != index:
        issues.append(f"故障前完成跳数 {fault_completed} 应为 {index}")
    if fault_health != 503:
        issues.append(f"故障跳健康检查 {fault_health} 应为 503")
    for field, value in (
        ("trace_id", trace_id),
        ("repaired_trace_id", repaired_trace_id),
        ("redispatch_trace_id", redispatch_trace_id),
        ("task_id", task_id),
    ):
        if not value:
            issues.append(f"缺少 {field}")
    if trace_id and repaired_trace_id and trace_id == repaired_trace_id:
        issues.append("修复重放 trace id 未与主 trace id 分离")
    if (
        trace_id
        and repaired_trace_id
        and redispatch_trace_id
        and len({trace_id, repaired_trace_id, redispatch_trace_id}) != 3
    ):
        issues.append("主 trace、修复重放 trace 与重派 trace id 未完全分离")

    boundary = payload.get("trace_boundary")
    trace_boundary: dict[str, Any] = boundary if isinstance(boundary, dict) else {}
    if not trace_boundary:
        issues.append("缺少 trace_boundary 证据")
    else:
        minimum_main_hops = 17 + 2 * index
        expected_main_failed = 1
        expected_repaired_hops = len(HOPS) * 2
        boundary_rules = (
            ("trace 边界未通过", trace_boundary.get("ok") is True),
            (
                "trace 边界 fault_hop 不一致",
                trace_boundary.get("fault_hop") == hop,
            ),
            (
                "trace 边界 main_trace_id 不一致",
                trace_boundary.get("main_trace_id") == trace_id,
            ),
            (
                "trace 边界 repaired_trace_id 不一致",
                trace_boundary.get("repaired_trace_id") == repaired_trace_id,
            ),
            (
                "trace 边界 redispatch_trace_id 不一致",
                trace_boundary.get("redispatch_trace_id") == redispatch_trace_id,
            ),
            (
                f"主 trace hop 事件数 {trace_boundary.get('main_hop_events')} 应为 {minimum_main_hops}",
                _as_int(trace_boundary.get("main_hop_events")) == minimum_main_hops,
            ),
            (
                f"主 trace failed 事件数 {trace_boundary.get('main_failed_events')} 应为 "
                f"{expected_main_failed}",
                _as_int(trace_boundary.get("main_failed_events")) == expected_main_failed,
            ),
            (
                "主 trace 缺少 audit.fault 事件",
                _as_int(trace_boundary.get("main_audit_fault_events")) == 1,
            ),
            (
                "主 trace 缺少 netlink.redispatch 事件",
                _as_int(trace_boundary.get("main_netlink_redispatch_events")) == 1,
            ),
            (
                f"修复重放 trace hop 事件数 {trace_boundary.get('repaired_hop_events')} 应为 "
                f"{expected_repaired_hops}",
                _as_int(trace_boundary.get("repaired_hop_events")) == expected_repaired_hops,
            ),
            (
                "修复重放 trace 不应包含 failed 事件",
                _as_int(trace_boundary.get("repaired_failed_events")) == 0,
            ),
            (
                "修复重放 trace 缺少 audit.chain 事件",
                _as_int(trace_boundary.get("repaired_audit_chain_events")) == 1,
            ),
            (
                "重派 trace 缺少 platoon.redispatch 事件",
                _as_int(trace_boundary.get("redispatch_trace_events")) == 1,
            ),
            (
                "trace 边界未确认主/修复/重派 trace 隔离",
                trace_boundary.get("trace_separation") is True,
            ),
        )
        for message, passed_rule in boundary_rules:
            if not passed_rule:
                issues.append(message)

    contract = payload.get("trace_contract")
    trace_contract: dict[str, Any] = contract if isinstance(contract, dict) else {}
    if not trace_contract:
        issues.append("缺少 trace_contract 证据")
    else:
        expected_main_events = 22 + 2 * index + (1 if index > HOP_NAMES.index("logboat") else 0)
        expected_repaired_events = len(HOPS) * 2 + 1
        expected_extra_chain = 1 if index > HOP_NAMES.index("logboat") else 0
        contract_rules = (
            ("trace 事件契约未通过", trace_contract.get("ok") is True),
            ("trace 事件契约 fault_hop 不一致", trace_contract.get("fault_hop") == hop),
            (
                "trace 事件契约 main_trace_id 不一致",
                trace_contract.get("main_trace_id") == trace_id,
            ),
            (
                "trace 事件契约 repaired_trace_id 不一致",
                trace_contract.get("repaired_trace_id") == repaired_trace_id,
            ),
            (
                "trace 事件契约 redispatch_trace_id 不一致",
                trace_contract.get("redispatch_trace_id") == redispatch_trace_id,
            ),
            (
                f"主 trace 事件契约计数 {trace_contract.get('main_events')} 应为 {expected_main_events}",
                _as_int(trace_contract.get("main_events")) == expected_main_events,
            ),
            (
                f"修复 trace 事件契约计数 {trace_contract.get('repaired_events')} 应为 "
                f"{expected_repaired_events}",
                _as_int(trace_contract.get("repaired_events")) == expected_repaired_events,
            ),
            (
                "主 trace hop.start 事件契约计数不一致",
                _as_int(trace_contract.get("main_hop_start_events")) == len(HOPS) + index,
            ),
            (
                "主 trace hop.end 事件契约计数不一致",
                _as_int(trace_contract.get("main_hop_end_events")) == len(HOPS) + index,
            ),
            (
                "主 trace hop.failed 事件契约计数应为 1",
                _as_int(trace_contract.get("main_hop_failed_events")) == 1,
            ),
            (
                "主 trace audit.chain 事件契约计数不一致",
                _as_int(trace_contract.get("main_audit_chain_events")) == 1 + expected_extra_chain,
            ),
            (
                "主 trace fault.injected 事件契约计数应为 1",
                _as_int(trace_contract.get("main_fault_injected_events")) == 1,
            ),
            (
                "主 trace fault.repaired 事件契约计数应为 1",
                _as_int(trace_contract.get("main_fault_repaired_events")) == 1,
            ),
            (
                "修复 trace hop.start 事件契约计数不一致",
                _as_int(trace_contract.get("repaired_hop_start_events")) == len(HOPS),
            ),
            (
                "修复 trace hop.end 事件契约计数不一致",
                _as_int(trace_contract.get("repaired_hop_end_events")) == len(HOPS),
            ),
            (
                "修复 trace 不应包含 failed 事件契约计数",
                _as_int(trace_contract.get("repaired_hop_failed_events")) == 0,
            ),
            (
                "修复 trace audit.chain 事件契约计数应为 1",
                _as_int(trace_contract.get("repaired_audit_chain_events")) == 1,
            ),
            (
                "重派 trace platoon.redispatch 事件契约计数应为 1",
                _as_int(trace_contract.get("platoon_redispatch_events")) == 1,
            ),
            (
                "trace 事件契约 schema 校验未通过",
                trace_contract.get("schema_ok") is True and _as_int(trace_contract.get("schema_errors")) == 0,
            ),
            (
                "trace 事件契约逐跳序列校验未通过",
                trace_contract.get("sequence_ok") is True
                and _as_int(trace_contract.get("sequence_errors")) == 0,
            ),
            (
                "trace 事件契约事件集合校验未通过",
                trace_contract.get("event_set_ok") is True
                and _as_int(trace_contract.get("event_count_errors")) == 0,
            ),
        )
        for message, passed_rule in contract_rules:
            if not passed_rule:
                issues.append(message)

    ok = not issues
    run = HopRun(
        index=index,
        hop=hop,
        role=HOP_ROLES[hop],
        ok=ok,
        checks_total=total,
        checks_passed=passed,
        checks_failed=max(total - passed, 0),
        fault_completed=fault_completed,
        failed_hop=failed_hop,
        fault_health_status=fault_health,
        trace_id=trace_id,
        repaired_trace_id=repaired_trace_id,
        redispatch_trace_id=redispatch_trace_id,
        trace_boundary=trace_boundary,
        trace_contract=trace_contract,
        task_id=task_id,
        error="; ".join(issues),
    )
    return run, components


def _render(
    runs: list[HopRun],
    components: dict[str, dict[str, str]],
    *,
    started: float,
    command: str,
) -> str:
    passed_hops = sum(1 for run in runs if run.ok)
    failed_hops = len(runs) - passed_hops
    trace_boundary_passed = sum(1 for run in runs if run.trace_boundary.get("ok") is True)
    trace_contract_passed = sum(1 for run in runs if run.trace_contract.get("ok") is True)
    checks_total = sum(run.checks_total for run in runs)
    checks_passed = sum(run.checks_passed for run in runs)
    checks_failed = sum(run.checks_failed for run in runs)
    status = "通过" if failed_hops == 0 else "失败"
    now = datetime.now(UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    commit = _git("rev-parse", "--short", "HEAD")
    lines = [
        "# P93 · I5 八跳故障注入矩阵报告",
        "",
        f"> 生成时间：{now}",
        f"> 分支 / 提交：`{branch}` / `{commit}`",
        f"> 环境：Python {platform.python_version()}，{platform.system()} {platform.release()}",
        f"> 命令：`{command.replace('`', '')}`",
        f"> 结论：**{status}**（{passed_hops}/{len(runs)} 跳，{checks_passed}/{checks_total} 项检查）",
        "",
        "## 组件模式",
        "",
        "| 组件 | 模式 | 说明 |",
        "| --- | --- | --- |",
    ]
    if components:
        for name, item in components.items():
            lines.append(f"| {_escape(name)} | `{_escape(item['mode'])}` | {_escape(item['detail'])} |")
    else:
        lines.append("| - | - | 未取得子排练组件摘要 |")
    lines.extend(
        [
            "",
            "## 故障注入矩阵",
            "",
            "| # | 故障跳 | 角色 | 故障前完成 | 观察 failed_hop | 故障健康 | 主 trace id | "
            "修复重放 trace id | 重派 trace id / 任务 | 主 trace 事件 | 修复 trace 事件 | "
            "trace 事件契约 | 检查 | 结果 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for run in runs:
        outcome = "通过" if run.ok else "失败"
        redispatch = f"{run.redispatch_trace_id or '-'} / {run.task_id or '-'}"
        boundary = run.trace_boundary if isinstance(run.trace_boundary, dict) else {}
        contract = run.trace_contract if isinstance(run.trace_contract, dict) else {}
        main_trace_events = (
            f"{_as_int(boundary.get('main_hop_events'))} "
            f"(failed={_as_int(boundary.get('main_failed_events'))})"
            if boundary
            else "-"
        )
        repaired_trace_events = (
            f"{_as_int(boundary.get('repaired_hop_events'))} "
            f"(failed={_as_int(boundary.get('repaired_failed_events'))})"
            if boundary
            else "-"
        )
        contract_events = (
            f"{_as_int(contract.get('main_events'))}/"
            f"{_as_int(contract.get('repaired_events'))} "
            f"({'ok' if contract.get('ok') is True else 'fail'})"
            if contract
            else "-"
        )
        lines.append(
            f"| {run.index + 1} | {_escape(run.hop)} | {_escape(run.role)} | "
            f"{run.index} | {_escape(run.failed_hop or '-')} | "
            f"{run.fault_health_status or '-'} | {_escape(run.trace_id or '-')} | "
            f"{_escape(run.repaired_trace_id or '-')} | {_escape(redispatch)} | "
            f"{_escape(main_trace_events)} | {_escape(repaired_trace_events)} | "
            f"{_escape(contract_events)} | {run.checks_passed}/{run.checks_total} | {outcome} |"
        )
    failures = [run for run in runs if not run.ok]
    if failures:
        lines.extend(["", "## 失败明细", ""])
        for run in failures:
            lines.append(f"- `{run.hop}`：{_escape(run.error or '未知失败')}")
    lines.extend(
        [
            "",
            "## 边界与未宣称项",
            "",
            "- P93 把 P87–P92 的单跳故障排练扩展为八个故障跳逐一隔离执行：每一行都由独立的 "
            "`scripts/i5_netlink_rehearsal.py --fault-hop <hop>` 子进程启动真实 "
            "`platoon serve` 与八个进程内合同替身，分别核对故障前完成跳数、故障跳健康 503、"
            "`audit.fault`、`platoon.redispatch` 重派与 trace 定位、`i5-netlink-repair` 收口、"
            "修复重放及全链恢复。",
            "- quicktunnel、cake-control、tun-cake、fwdstack、certwarden、certmesh、logboat、"
            "gopaste 八个 I5 链路跳仍全部为明确标注的 `contract_double`；矩阵不把任何真实服务"
            "探针接入八跳链路，也不宣称 I5 网络全家桶已在真实八项目或 15 项目全量真实联调完成。",
            "- quicktunnel、certmesh、logboat、gopaste 仍处于设计阶段，fwdstack 的 conntrack / "
            "NAT / 端口映射与 cake-control 上游接线仍未完成。",
            "- 八个故障跳由八个独立临时环境分别验证，不是同时注入多故障，也不证明真实集群"
            "故障注入、真实数据面或真实网络服务写入 trace 的能力。",
            "- 每行检查数来自该跳子排练的全部检查；若显式传入真实二进制探针，也只证明各自"
            "隔离临时配置下的边界契约，不替代八跳合同替身。",
            "- trace 边界（主/修复/重派 trace 边界隔离）：主 trace 只在初始八跳与故障尝试中、"
            "故障跳之前的跳写 hop 事件，"
            "故障跳只写 1 条 status=503 的 `netlink.hop.failed` 且后续跳不执行；`audit.fault` "
            "与 `netlink.redispatch` 归属主 trace，`platoon.redispatch` 归属第 3 个独立重派 "
            "trace；修复重放 trace 独立记录 8 跳各 1 次 start/end、0 条 failed 与 1 条 "
            f"`audit.chain`。主 trace、修复重放 trace 与重派 trace 必须两两分离；trace 边界 "
            f"{trace_boundary_passed}/{len(runs)} 通过。",
            "- trace 事件契约（NDJSON 字段/级别/逐跳序列与事件集合）：主 trace 每个 hop 事件携带 "
            "`service` / `hop` / `role` / `chain_id` / `mode=contract_double`，hop.end 携带 "
            "`result=ok` "
            "与 artifact，failed 唯一且 `status=503`；`fault.injected` / `fault.repaired` / "
            "`audit.chain` / `audit.fault` / `netlink.redispatch` 与 platoon `platoon.redispatch` "
            "字段/值契约逐一匹配；修复重放 trace 仅含 8 跳双份 start/end 与 1 条 `audit.chain`；"
            f"schema / 序列 / 事件集合错误均为 0；trace 事件契约 {trace_contract_passed}/{len(runs)} 通过。",
            "- 组件表中的真实探针项（如 tun-cake-netlink-check、certwarden-probe、"
            "cake-control-probe、fwdstack-probe、tun-cake-probe、agent-runtime-probe、"
            "agent-fleet-probe、tracekit-probe）与八个链路服务跳分开登记。",
            f"- 汇总：故障跳 {passed_hops}/{len(runs)} 通过，检查 {checks_passed}/{checks_total} "
            f"通过、{checks_failed} 失败；trace 事件契约 {trace_contract_passed}/{len(runs)} 通过；"
            f"耗时 {time.monotonic() - started:.1f}s。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P93 I5 八跳故障注入矩阵")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT, help="Markdown 报告路径")
    parser.add_argument(
        "--hops",
        default=",".join(HOP_NAMES),
        help=f"逗号分隔的故障跳子集（默认全部八跳：{', '.join(HOP_NAMES)}）",
    )
    parser.add_argument(
        "--contract-doubles",
        action="store_true",
        help="向每次子排练传递 --contract-doubles（八个 I5 网络服务使用合同替身）",
    )
    parser.add_argument("--tun-cake", metavar="PATH", help="真实 tun-cake 可执行文件（netlink check）")
    parser.add_argument("--certwarden", metavar="PATH", help="真实 certwarden 可执行文件探针")
    parser.add_argument("--cake-control", metavar="PATH", help="真实 cake-control 可执行文件探针")
    parser.add_argument("--fwdstack", metavar="PATH", help="真实 fwdstack 可执行文件探针")
    parser.add_argument("--tun-cake-probe", metavar="PATH", help="真实 tun-cake 数据面边界探针")
    parser.add_argument("--agent-runtime", metavar="PATH", help="真实 agent-runtime 边界探针")
    parser.add_argument("--agent-fleet", metavar="PATH", help="真实 agent-fleet 边界探针")
    parser.add_argument("--tracekit", metavar="PATH", help="真实 tracekit CLI 闭环探针")
    parser.add_argument(
        "--require-real",
        action="store_true",
        help="向每次子排练传递 --require-real（要求真实 tun-cake netlink check）",
    )
    parser.add_argument("--json", action="store_true", help="向 stdout 输出 JSON 摘要")
    args = parser.parse_args(argv)

    try:
        selected = _selected_hops(args.hops)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    started = time.monotonic()
    runs: list[HopRun] = []
    components: dict[str, dict[str, str]] = {}
    with tempfile.TemporaryDirectory(prefix="platoon-p93-i5-matrix-") as tmp_name:
        tmp = Path(tmp_name)

        def _execute(hop: str) -> tuple[HopRun, dict[str, dict[str, str]]]:
            index = HOP_NAMES.index(hop)
            child_report = tmp / f"{index + 1:02d}-{hop}.md"
            return _run_hop(args, index=index, hop=hop, report=child_report)

        # 每个子排练使用独立 tmp 目录、随机端口与报告文件，可并行执行以缩短矩阵墙钟耗时；
        # executor.map 保持 selected 顺序，报告行序与首个非空 components 选择保持确定性。
        workers = min(4, len(selected))
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="i5-matrix") as executor:
            results = list(executor.map(_execute, selected))
        for run, hop_components in results:
            runs.append(run)
            if hop_components and not components:
                components = hop_components
        report_text = _render(runs, components, started=started, command=_command_line())
        report_text = report_text.replace(tmp_name, "<tmp>")

    report = args.report
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(report_text, encoding="utf-8")

    passed_hops = sum(1 for run in runs if run.ok)
    trace_boundary_passed_hops = sum(1 for run in runs if run.trace_boundary.get("ok") is True)
    trace_contract_passed_hops = sum(1 for run in runs if run.trace_contract.get("ok") is True)
    summary = {
        "ok": passed_hops == len(runs),
        "total_hops": len(runs),
        "passed_hops": passed_hops,
        "failed_hops": len(runs) - passed_hops,
        "trace_boundary_ok": bool(runs) and trace_boundary_passed_hops == len(runs),
        "trace_boundary_passed_hops": trace_boundary_passed_hops,
        "trace_contract_ok": bool(runs) and trace_contract_passed_hops == len(runs),
        "trace_contract_passed_hops": trace_contract_passed_hops,
        "checks_total": sum(run.checks_total for run in runs),
        "checks_passed": sum(run.checks_passed for run in runs),
        "checks_failed": sum(run.checks_failed for run in runs),
        "report": str(report),
        "components": components,
        "hops": [run.to_summary() for run in runs],
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(f"验收报告：{report}")
        print(
            f"结果：{passed_hops}/{len(runs)} 跳通过"
            f"（{summary['checks_passed']}/{summary['checks_total']} 项检查）"
        )
        for run in runs:
            if not run.ok:
                print(f"FAIL {run.hop}: {run.error}", file=sys.stderr)
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
