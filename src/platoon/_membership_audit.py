"""审计日志的追加式持久化与拒绝记录（P75 从 ``membership`` 拆出）。

审计条目保存在 ``members.audit.jsonl``，以 seq 单调递增追加；内存状态由
``MemberRegistry`` 持有，本 mixin 只负责日志读写与校验。调用方必须持有
``MemberRegistry`` 的进程内锁与文件锁，因此这里不再重复加锁。
"""

from __future__ import annotations

import copy
import json
import os
from collections.abc import Callable, Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any

from ._membership_model import AUDIT_OUTCOMES
from ._membership_store import fingerprint_for
from .errors import ERR_INVALID_MEMBERSHIP, PlatoonError


class _Fd:
    """可重复关闭的文件描述符持有者。

    用 ``__del__`` 而不是 ``weakref.finalize`` 兜底释放：后者会为每个
    ``MemberRegistry`` 注册一个 finalizer，在快照发布等高频路径上制造可观测的
    GC 停顿（基准里表现为每隔一个样本多出约 60µs）。``_Fd`` 只持有整数，
    不构成引用环，引用计数归零即可关闭。
    """

    def __init__(self, fd: int) -> None:
        self.fd: int | None = fd

    def close(self) -> None:
        fd, self.fd = self.fd, None
        if fd is not None:
            with suppress(OSError):
                os.close(fd)

    def __del__(self) -> None:
        self.close()


class AuditMixin:
    """追加式审计日志的读写；依赖宿主类持有的状态与锁。"""

    _audit_path: Path | None
    _audit: list[dict[str, Any]]
    _next_seq: int
    _audit_offset: int
    _audit_fingerprint: tuple[int, int, int] | None
    _audit_written_seq: int
    _audit_loaded: bool
    _audit_fd: _Fd | None
    _now: Callable[[], str]

    def _append_audit(
        self,
        actor: str,
        action: str,
        target: str | None,
        outcome: str,
        detail: Mapping[str, Any] | None = None,
    ) -> None:
        entry: dict[str, Any] = {
            "seq": self._next_seq,
            "at": self._now(),
            "actor": actor,
            "action": action,
            "target": target,
            "outcome": outcome,
        }
        if detail is not None:
            entry["detail"] = copy.deepcopy(dict(detail))
        self._audit.append(entry)
        self._next_seq += 1

    def _reject(
        self,
        actor: str,
        action: str,
        target: str | None,
        code: str,
        reason: str,
        detail: Mapping[str, Any] | None = None,
    ) -> None:
        self._append_audit(actor, action, target, "rejected", detail)
        raise PlatoonError(code, reason=reason)

    def _load_audit_locked(self, *, initial: bool = False) -> None:
        if self._audit_path is None:
            self._audit_loaded = True
            return
        fingerprint = self._fingerprint_for(self._audit_path)
        if fingerprint is None:
            if self._audit_fingerprint is not None:
                self._audit_offset = 0
                self._audit_fingerprint = None
                self._audit_written_seq = 0
                self._close_audit_fd_locked()
            self._audit_loaded = True
            return
        if initial and fingerprint[1] == 0:
            # 旧快照可能带着审计条目。空 sidecar 先让位给旧数据，随后一次性
            # 迁移到追加式日志。
            self._audit_offset = 0
            self._audit_fingerprint = fingerprint
            self._audit_written_seq = 0
            self._audit_loaded = True
            self._flush_audit_locked()
            return

        previous_fingerprint = self._audit_fingerprint
        replaced = previous_fingerprint is None or (
            fingerprint[2] != previous_fingerprint[2] or fingerprint[1] < self._audit_offset
        )
        if initial or replaced:
            self._close_audit_fd_locked()
            entries, offset = self._read_audit_file_locked(0, previous_seq=0)
            merged = {entry["seq"]: entry for entry in self._audit}
            merged.update({entry["seq"]: entry for entry in entries})
            self._audit = [merged[seq] for seq in sorted(merged)]
            self._audit_written_seq = entries[-1]["seq"] if entries else 0
            self._next_seq = max(merged) + 1 if merged else 1
            self._audit_offset = offset
            self._audit_fingerprint = fingerprint
            file_seqs = {entry["seq"] for entry in entries}
            if any(seq not in file_seqs for seq in merged):
                # 旧快照、sidecar 重建或轮转后条目可能交错；按 seq 重排一次。
                self._rewrite_audit_locked()
            else:
                self._flush_audit_locked()
        elif fingerprint == previous_fingerprint:
            # 文件仍是上次写入后的状态：没有其它进程追加，直接复用内存审计，
            # 避免每次任务动作都重新打开并读取 sidecar。
            self._audit_loaded = True
            return
        else:
            entries, offset = self._read_audit_file_locked(
                self._audit_offset,
                previous_seq=self._audit_written_seq,
            )
            if entries:
                merged = {entry["seq"]: entry for entry in self._audit}
                merged.update({entry["seq"]: entry for entry in entries})
                self._audit = [merged[seq] for seq in sorted(merged)]
                self._audit_written_seq = max(self._audit_written_seq, entries[-1]["seq"])
                self._next_seq = max(merged) + 1
            self._audit_offset = offset
            self._audit_fingerprint = fingerprint
        self._audit_loaded = True

    def _refresh_audit_locked(self) -> None:
        self._load_audit_locked()

    def _close_audit_fd_locked(self) -> None:
        if self._audit_fd is not None:
            self._audit_fd.close()
            self._audit_fd = None

    def _ensure_audit_fd_locked(self) -> _Fd:
        holder = self._audit_fd
        if holder is not None and holder.fd is not None:
            return holder
        path = self._audit_path
        if path is None:
            raise RuntimeError("审计路径未配置")
        path.parent.mkdir(parents=True, exist_ok=True)
        holder = _Fd(os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o644))
        self._audit_fd = holder
        return holder

    def _flush_audit_locked(self) -> None:
        if self._audit_path is None:
            return
        # ``_audit`` 始终按 seq 升序，``_audit_written_seq`` 单调递增；
        # 从尾部取未落盘条目即可，避免每次追加都扫描整份历史审计。
        pending: list[dict[str, Any]] = []
        for entry in reversed(self._audit):
            if entry["seq"] <= self._audit_written_seq:
                break
            pending.append(entry)
        pending.reverse()
        if not pending:
            return
        holder = self._ensure_audit_fd_locked()
        fd = holder.fd
        assert fd is not None
        stat = os.fstat(fd)
        if stat.st_size > self._audit_offset:
            # 崩溃可能留下半行；只回退到最后一个完整条目，避免污染后续 JSONL。
            os.ftruncate(fd, self._audit_offset)
        elif stat.st_size < self._audit_offset:
            self._audit_offset = stat.st_size
        payload = b"".join(
            json.dumps(entry, ensure_ascii=False, default=str, sort_keys=True).encode("utf-8") + b"\n"
            for entry in pending
        )
        written = 0
        while written < len(payload):
            written += os.write(fd, payload[written:])
        stat = os.fstat(fd)
        self._audit_offset = stat.st_size
        self._audit_fingerprint = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        self._audit_written_seq = pending[-1]["seq"]

    def _rewrite_audit_locked(self) -> None:
        if self._audit_path is None:
            return
        self._close_audit_fd_locked()
        self._audit_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._audit_path.with_name(f".{self._audit_path.name}.{os.getpid()}.tmp")
        try:
            with tmp.open("w", encoding="utf-8") as handle:
                for entry in self._audit:
                    line = json.dumps(entry, ensure_ascii=False, default=str, sort_keys=True)
                    handle.write(line + "\n")
            tmp.replace(self._audit_path)
        finally:
            if tmp.exists():
                tmp.unlink()
        stat = self._audit_path.stat()
        self._audit_offset = stat.st_size
        self._audit_fingerprint = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        self._audit_written_seq = self._audit[-1]["seq"] if self._audit else 0

    def _read_audit_file_locked(
        self,
        start: int,
        *,
        previous_seq: int,
    ) -> tuple[list[dict[str, Any]], int]:
        if self._audit_path is None:
            return [], start
        try:
            with self._audit_path.open("rb") as handle:
                handle.seek(start)
                data = handle.read()
        except OSError as exc:
            raise self._invalid_audit(f"无法读取审计日志：{exc}") from exc
        entries: list[dict[str, Any]] = []
        consumed = 0
        for raw_line in data.split(b"\n")[:-1]:
            consumed += len(raw_line) + 1
            if not raw_line.strip():
                continue
            try:
                payload = json.loads(raw_line.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise self._invalid_audit(f"审计日志条目不是合法 JSON：{exc}") from exc
            entry = self._validate_audit_entry(payload, previous_seq)
            entries.append(entry)
            previous_seq = entry["seq"]
        return entries, start + consumed

    def _validate_audit_entry(self, raw: Any, previous_seq: int) -> dict[str, Any]:
        if not isinstance(raw, dict):
            raise self._invalid_audit("审计条目必须是对象")
        seq = raw.get("seq")
        if isinstance(seq, bool) or not isinstance(seq, int) or seq <= previous_seq:
            raise self._invalid_audit("审计条目的 seq 必须是递增整数")
        for field_name in ("at", "actor", "action", "outcome"):
            if not isinstance(raw.get(field_name), str):
                raise self._invalid_audit(f"审计条目缺少字符串字段 {field_name}")
        if raw["outcome"] not in AUDIT_OUTCOMES:
            raise self._invalid_audit(f"审计结果非法：{raw['outcome']!r}")
        return copy.deepcopy(raw)

    def _invalid_audit(self, reason: str) -> PlatoonError:
        location = str(self._audit_path) if self._audit_path is not None else None
        return PlatoonError(
            ERR_INVALID_MEMBERSHIP,
            location=location,
            reason=f"审计日志非法：{reason}",
        )

    def _fingerprint_for(self, path: Path) -> tuple[int, int, int] | None:
        return fingerprint_for(path)
