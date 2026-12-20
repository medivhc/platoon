"""公开入口：launch / replay / load_recording 与异常转换。

外部契约只有 ``tests/e2e/harness/harness.py`` 的 PlatoonAPI / OrgHandle。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .errors import ERR_MODEL_UNAVAILABLE, PlatoonError
from .llm import LLMProvider
from .org import Org
from .recorder import Recording
from .recorder import load_recording as _load_recording
from .spec import SCRIPTED_MODEL, load_spec
from .tracing import ensure_configured


def configure_tracing(
    directory: Path | str | None = None,
    *,
    service: str | None = None,
    enabled: bool | None = None,
) -> None:
    """显式初始化 tracekit（测试/嵌入式调用）；生产通常用 PLATOON_TRACE_* 环境变量。"""
    from .tracing import configure

    configure(directory, service=service, enabled=enabled)


def shutdown_tracing() -> None:
    """flush 并关闭 tracekit；进程退出前调用一次，重复调用安全。"""
    from .tracing import shutdown

    shutdown()


def flush_tracing() -> None:
    """把已产生的事件刷到 NDJSON，但不关闭 tracer。"""
    from .tracing import flush

    flush()


def launch(
    spec_path: Path,
    *,
    model: Any,
    llm: LLMProvider | None = None,
    record_dir: Path,
) -> Org:
    """读取声明、校验、检查模型，然后启动组织。"""
    ensure_configured(default_directory=Path(record_dir) / "trace")
    spec = load_spec(spec_path)
    if llm is None and spec.engine is not None:
        from .agent_runtime import AgentRuntimeProvider

        llm = AgentRuntimeProvider.from_engine(
            spec.engine,
            default_workspace=Path(record_dir) / "agent-runtime",
        )
    unsupported = sorted(
        {
            spec.resolve_model(role.model)
            for role in spec.roles.values()
            if spec.resolve_model(role.model) != SCRIPTED_MODEL
        }
    )
    for model_name in unsupported:
        if llm is None:
            raise PlatoonError(
                ERR_MODEL_UNAVAILABLE,
                reason=f"模型不可用：{model_name}（未提供 llm）",
            )
        try:
            llm.check(model_name)
        except Exception as exc:
            raise PlatoonError(
                ERR_MODEL_UNAVAILABLE,
                reason=f"模型不可用：{model_name}（{exc}）",
            ) from exc
    org = Org(spec, model=model, llm=llm, record_dir=record_dir)
    org.start()
    return org


def replay(recording: Path, *, model: Any) -> Org:
    """同步重放一份录制，返回时已到达录制终点。"""
    ensure_configured()
    from .replay import Replayer

    return Replayer(_load_recording(recording), model=model).run()


def compare(recording: Path, *, spec: Path | None = None, model: Any = None) -> dict[str, Any]:
    """用同一份录制在不同声明/模型下重新运行，返回任务、预算与调用次数差异。"""
    from .compare import compare as _compare

    return _compare(recording, spec=spec, model=model)


def load_recording(recording: Path) -> Recording:
    """返回录制中的 messages / task_events / model_calls。"""
    return _load_recording(recording)
