"""tracekit 埋点接入：生命周期、pipeline 阶段、派工与验收结果。

默认关闭，不创建文件、不启动线程。生产通过环境变量开启（目录约定见
``docs/TRACING.md``）::

    PLATOON_TRACE_DIR=/var/log/tracekit/platoon
    PLATOON_TRACE_LEVEL=info

也可在进程入口显式调用 ``configure(directory=...)``。事件写入的是 tracekit
Python SDK 的标准 NDJSON 分段，可直接用 ``tracekit query/stats/tail`` 查询。

埋点只记录稳定、低基数标识（task/role/stage/result）；不记录 goal、acceptance、
完整模型输出或凭据。
"""

from __future__ import annotations

import atexit
import contextlib
import json
import os
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import __version__
from .env import get_env, has_pltn_env

try:  # 优先使用已安装的官方 SDK
    from tracekit_embed import Bool, Config, Dur, Float, Int, Level, Str, Tracer
except ImportError:  # pragma: no cover - 仅在未安装 tracekit-embed 时走 vendored 副本
    from ._vendor.tracekit_embed import Bool, Config, Dur, Float, Int, Level, Str, Tracer

_SERVICE = "platoon"

_lock = threading.Lock()
_tracer: Tracer | None = None
_configured = False
_atexit_registered = False


def configure(
    directory: str | os.PathLike[str] | None = None,
    *,
    service: str | None = None,
    enabled: bool | None = None,
    default_directory: str | os.PathLike[str] | None = None,
) -> None:
    """初始化进程级 tracer；重复调用只有第一次生效。

    - ``directory`` 显式给出时写入该目录；
    - 否则读取 ``PLATOON_TRACE_DIR`` / ``PLATOON_TRACE_PATH``；
    - 只设置 ``PLATOON_TRACE=on`` 时使用 ``default_directory``（运行目录）；
    - 两者都没有时默认关闭（不发事件、不创建文件）；
    - ``service`` 未给出时读取 ``PLATOON_TRACE_SERVICE``，再回退到 ``platoon``。
    """
    global _tracer, _configured, _atexit_registered

    with _lock:
        if _configured:
            return

        raw_trace = (get_env("TRACE", "") or "").strip().lower()
        env_off = raw_trace in {"off", "0", "false", "no", "disabled"}
        env_dir = get_env("TRACE_DIR")
        env_path = get_env("TRACE_PATH")
        if enabled is None:
            enabled = (
                directory is not None
                or bool(env_dir or env_path)
                or raw_trace
                in {
                    "on",
                    "1",
                    "true",
                    "yes",
                }
            )
        if env_off or not enabled:
            _tracer = None
            _configured = True
            return

        try:
            resolved_service = (service or get_env("TRACE_SERVICE") or _SERVICE).strip()
            prefix = "PLTN" if has_pltn_env() else "PLATOON"
            config = Config.from_env(prefix, service=resolved_service or _SERVICE)
            if directory is not None:
                config.dir = str(directory)
            elif env_dir:
                config.dir = str(env_dir)
            elif not env_path and default_directory is not None:
                # PLATOON_TRACE_PATH 已由 Config.from_env 解析到父目录，不能再覆盖。
                config.dir = str(default_directory)
            config.disabled = False
            tracer = Tracer(config)
        except Exception:
            # 埋点配置错误（例如 PLATOON_TRACE_LEVEL 拼错、目录不可写）不能反向
            # 影响业务启动：保持禁用并允许下次重试，而不是把异常抛给调用方。
            _tracer = None
            _configured = False
            return

        _tracer = tracer
        _configured = True
        if not _atexit_registered:
            atexit.register(shutdown)
            _atexit_registered = True
        _emit(
            Level.INFO,
            "lifecycle.start",
            service=tracer.service,
            version=__version__,
            pid=os.getpid(),
        )


def ensure_configured(
    service: str | None = None,
    *,
    default_directory: str | os.PathLike[str] | None = None,
) -> None:
    """首次进入 platoon 运行路径时按环境变量初始化；已配置则不动。"""
    if _configured:
        return
    configure(service=service, default_directory=default_directory)


def enabled() -> bool:
    return _tracer is not None


def shutdown() -> None:
    """发 lifecycle.stop，flush 并关闭；幂等，未配置时无操作。"""
    global _tracer, _configured

    with _lock:
        tracer, _tracer = _tracer, None
        _configured = False
    if tracer is None:
        return
    try:
        tracer.emit(
            Level.INFO,
            "lifecycle.stop",
            Str("service", tracer.service),
            Str("version", __version__),
        )
    finally:
        tracer.close()


def flush() -> None:
    """把 ring 中的事件刷到 NDJSON；关闭后调用是 no-op。"""
    tracer = _tracer
    if tracer is None:
        return
    # flush 失败不能影响业务；tracekit 自身会累计 write_errors。
    with contextlib.suppress(Exception):
        tracer.flush()


def stage_start(stage: str, **kv: Any) -> float:
    """记录 pipeline 阶段开始，返回用于 ``stage_end`` 的单调时间。"""
    if _tracer is None:
        return 0.0
    started = time.perf_counter()
    _emit(Level.INFO, "pipeline.stage.start", stage=stage, **kv)
    return started


def stage_end(stage: str, started: float, **kv: Any) -> None:
    """记录 pipeline 阶段结束与耗时（纳秒字段 ``dur``）。"""
    if _tracer is None:
        return
    duration = max(0.0, time.perf_counter() - started) if started else 0.0
    _emit(
        Level.INFO,
        "pipeline.stage.end",
        stage=stage,
        dur=Dur("dur", duration),
        **kv,
    )


def _emit(level: Level, event: str, *, dur: Any = None, **kv: Any) -> None:
    tracer = _tracer
    if tracer is None:
        return
    fields = [] if dur is None else [dur]
    for key, value in kv.items():
        if value is None:
            continue
        if isinstance(value, bool):
            fields.append(Bool(key, value))
        elif isinstance(value, int):
            fields.append(Int(key, value))
        elif isinstance(value, float):
            fields.append(Float(key, value))
        else:
            fields.append(Str(key, str(value)))
    tracer.emit(level, event, *fields)


def emit(event: str, *, level: str = "info", **kv: Any) -> None:
    """写一条业务事件；``level`` 接受 trace/debug/info/warn/error。"""
    if _tracer is None:
        return
    parsed = {
        "trace": Level.TRACE,
        "debug": Level.DEBUG,
        "info": Level.INFO,
        "warn": Level.WARN,
        "warning": Level.WARN,
        "error": Level.ERROR,
    }.get(str(level).lower(), Level.INFO)
    _emit(parsed, event, **kv)


def trace_tail(limit: int = 200) -> str:
    """返回当前 trace 目录最近 ``limit`` 条 NDJSON 记录，供 I2 trace 端点读取。

    未开启 trace 或目录不存在时返回空串；损坏或不可读的文件跳过，不影响服务。
    先 flush ring，保证刚产生的事件可立即被看板看到。
    """
    flush()
    directory: Path | None = None
    tracer = _tracer
    if tracer is not None:
        raw = getattr(tracer, "dir", None)
        if raw:
            directory = Path(str(raw))
    if directory is None:
        raw_dir = get_env("TRACE_DIR") or get_env("TRACE_PATH")
        if raw_dir:
            path = Path(str(raw_dir))
            directory = path if get_env("TRACE_DIR") else path.parent
    if directory is None or not directory.is_dir():
        return ""
    lines: list[str] = []
    for path in sorted(directory.glob("*.ndjson")):
        if not path.is_file():
            continue
        try:
            lines.extend(line for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
        except OSError:
            continue
    selected = lines[-max(1, int(limit)) :]
    return "\n".join(selected) + ("\n" if selected else "")


def collect_trace(extra_sources: Mapping[str, Path | None] | None = None) -> dict[str, Any]:
    """把当前进程与外部引擎的 NDJSON 汇总成录制里的 trace 索引（F-REC-004）。

    先 flush 当前 tracer，再读取各目录的 ``*.ndjson``。读取失败或目录不存在时只返回空
    索引，不影响录制导出。相同文件只会读取一次。
    """
    flush()
    sources: dict[str, Path | None] = {"platoon": None}
    tracer = _tracer
    if tracer is not None:
        directory = getattr(tracer, "dir", None)
        if directory:
            sources["platoon"] = Path(str(directory))
    if extra_sources:
        sources.update(
            {str(name): (Path(path) if path is not None else None) for name, path in extra_sources.items()}
        )

    result: dict[str, Any] = {"sources": {}, "events": []}
    seen_files: set[Path] = set()
    for origin, directory in sources.items():
        files: list[Path] = []
        if directory is not None and directory.is_dir():
            files = sorted(path for path in directory.glob("*.ndjson") if path.is_file())
        events: list[dict[str, Any]] = []
        for path in files:
            resolved = path.resolve()
            if resolved in seen_files:
                continue
            seen_files.add(resolved)
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            for line in lines:
                if not line.strip():
                    continue
                try:
                    payload = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(payload, dict):
                    continue
                item = dict(payload)
                item["origin"] = origin
                events.append(item)
        result["sources"][origin] = {
            "directory": str(directory) if directory is not None else None,
            "files": [path.name for path in files],
            "events": len(events),
            "trace_ids": sorted({str(event.get("trace")) for event in events if event.get("trace")}),
        }
        result["events"].extend(events)
    return result
