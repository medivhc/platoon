"""agent-runtime 执行引擎适配器（F-AGENT-010）。

把 platoon 的一次决策映射为 agent-runtime 的一次 turn：创建会话、提交输入、等待完成、
读取助手文本与 usage。HTTP 契约见 agent-runtime 的 ``docs/API.md``。
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .spec import EngineSpec
from .tracing import emit as trace_emit

_TERMINAL_TURN_STATES = {"completed", "failed", "cancelled"}
_COST_SCALE = 1_000_000  # 1 USD = 1_000_000 platoon 预算单位（微美元）


class EngineError(RuntimeError):
    """执行引擎不可用或返回了无法处理的结果。"""


class AgentRuntimeProvider:
    """通过 agent-runtime HTTP API 完成一次模型决策。"""

    def __init__(
        self,
        *,
        base_url: str,
        provider: str,
        token: str | None,
        token_env: str = "AGENT_RUNTIME_TOKEN",
        workspace: Path,
        timeout_s: float = 120.0,
        poll_interval_s: float = 0.05,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.provider = provider
        self._token = token
        self._token_env = token_env
        self.workspace = Path(workspace)
        self.timeout_s = timeout_s
        self.poll_interval_s = poll_interval_s

    @classmethod
    def from_engine(
        cls,
        engine: EngineSpec,
        *,
        default_workspace: Path,
    ) -> AgentRuntimeProvider:
        return cls(
            base_url=engine.url,
            provider=engine.provider,
            token=os.environ.get(engine.token_env),
            token_env=engine.token_env,
            workspace=engine.workspace or default_workspace,
            timeout_s=engine.timeout_s,
        )

    # ---- LLMProvider 契约 ---------------------------------------------
    def check(self, model: str) -> None:
        """启动检查：引擎可达且凭据有效。"""
        self._require_token()
        trace_emit("engine.check.start", engine="agent-runtime", provider=self.provider, model=model)
        try:
            status, _headers, payload = self._request("GET", "/v1/healthz")
        except EngineError as exc:
            trace_emit(
                "engine.check.end",
                level="warn",
                engine="agent-runtime",
                provider=self.provider,
                model=model,
                status="failed",
            )
            raise EngineError(f"外部执行引擎不可用：{exc}") from exc
        if status != 200 or not isinstance(payload, dict) or payload.get("status") != "ok":
            raise EngineError(f"外部执行引擎健康检查失败（HTTP {status}）")
        trace_emit(
            "engine.check.end",
            engine="agent-runtime",
            provider=self.provider,
            model=model,
            status="ok",
        )

    def complete(self, model: str, messages: list[dict[str, str]]) -> dict[str, Any]:
        self._require_token()
        provider, model_name = self._split_model(model)
        system_prompt = "\n\n".join(
            str(message.get("content", "")) for message in messages if message.get("role") == "system"
        )
        user_input = "\n\n".join(
            str(message.get("content", "")) for message in messages if message.get("role") != "system"
        )
        self.workspace.mkdir(parents=True, exist_ok=True)
        started = time.perf_counter()
        trace_emit(
            "engine.call.start",
            engine="agent-runtime",
            provider=provider,
            model=model_name,
            workspace=str(self.workspace),
        )
        try:
            result = self._complete(provider, model_name, system_prompt, user_input)
        except Exception:
            trace_emit(
                "engine.call.end",
                level="warn",
                engine="agent-runtime",
                provider=provider,
                model=model_name,
                status="failed",
            )
            raise
        trace_emit(
            "engine.call.end",
            engine="agent-runtime",
            provider=provider,
            model=model_name,
            status="ok",
            trace=result["engine"].get("trace_id"),
            cost=result.get("cost"),
            duration_s=time.perf_counter() - started,
        )
        return result

    # ---- 内部流程 ------------------------------------------------------
    def _complete(
        self,
        provider: str,
        model: str,
        system_prompt: str,
        user_input: str,
    ) -> dict[str, Any]:
        session_payload: dict[str, Any] = {
            "provider": provider,
            "model": model,
            "workspace": str(self.workspace),
            "title": "platoon",
            "metadata": {"source": "platoon"},
        }
        if system_prompt:
            session_payload["system_prompt"] = system_prompt
        _status, _headers, session = self._request("POST", "/v1/sessions", session_payload)
        if not isinstance(session, dict) or not isinstance(session.get("id"), str):
            raise EngineError("外部执行引擎没有返回会话 ID")
        session_id = session["id"]

        _status, headers, turn = self._request(
            "POST",
            f"/v1/sessions/{session_id}/turns",
            {"input": user_input},
            extra_headers={"Idempotency-Key": f"platoon-{uuid.uuid4().hex}"},
        )
        if not isinstance(turn, dict) or not isinstance(turn.get("turn_id"), str):
            raise EngineError("外部执行引擎没有返回 turn ID")
        turn_id = turn["turn_id"]
        trace_id = headers.get("x-trace-id") or _headers.get("x-trace-id")
        self._wait_for_turn(session_id, turn_id)
        text = self._assistant_text(session_id, turn_id)
        _status, _headers, detail = self._request("GET", f"/v1/sessions/{session_id}")
        usage = detail.get("usage") if isinstance(detail, dict) else {}
        cost_usd = float(usage.get("cost_usd", 0.0) or 0.0) if isinstance(usage, dict) else 0.0
        return {
            "text": text,
            "cost": round(cost_usd * _COST_SCALE),
            "engine": {
                "type": "agent-runtime",
                "provider": provider,
                "model": model,
                "session": session_id,
                "turn": turn_id,
                "trace_id": trace_id,
            },
        }

    def _wait_for_turn(self, session_id: str, turn_id: str) -> None:
        deadline = time.monotonic() + self.timeout_s
        last_status = "unknown"
        while time.monotonic() < deadline:
            _status, _headers, payload = self._request("GET", f"/v1/sessions/{session_id}/turns")
            turns = payload.get("turns") if isinstance(payload, dict) else None
            if isinstance(turns, list):
                for turn in turns:
                    if not isinstance(turn, dict) or turn.get("id") != turn_id:
                        continue
                    last_status = str(turn.get("status", "unknown"))
                    if last_status in _TERMINAL_TURN_STATES:
                        if last_status != "completed":
                            code = turn.get("error_code") or last_status
                            message = turn.get("error_message") or ""
                            raise EngineError(f"外部执行引擎 turn 失败：{code} {message}".strip())
                        return
            time.sleep(self.poll_interval_s)
        raise EngineError(f"外部执行引擎 turn 超时（最后状态 {last_status}）")

    def _assistant_text(self, session_id: str, turn_id: str) -> str:
        _status, _headers, payload = self._request("GET", f"/v1/sessions/{session_id}/messages")
        messages = payload.get("messages") if isinstance(payload, dict) else None
        texts: list[str] = []
        if isinstance(messages, list):
            for message in messages:
                if not isinstance(message, dict):
                    continue
                if message.get("turn_id") != turn_id or message.get("role") != "assistant":
                    continue
                content = message.get("content")
                if isinstance(content, str) and content.strip():
                    texts.append(content)
        if not texts:
            raise EngineError("外部执行引擎没有返回助手文本")
        return texts[-1]

    def _split_model(self, model: str) -> tuple[str, str]:
        if "/" in model:
            provider, name = model.split("/", 1)
            if provider.strip() and name.strip():
                return provider.strip(), name.strip()
        return self.provider, model

    def _require_token(self) -> None:
        if not self._token:
            raise EngineError(f"外部执行引擎缺少凭据：环境变量 {self._token_env} 未设置")

    # ---- HTTP ----------------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], Any]:
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {self._token}",
            **(extra_headers or {}),
        }
        request = Request(
            f"{self.base_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with urlopen(request, timeout=self.timeout_s) as response:
                raw = response.read()
                status = int(response.status)
                response_headers = {key.lower(): value for key, value in response.headers.items()}
        except HTTPError as exc:
            raw = exc.read()
            status = int(exc.code)
            response_headers = {key.lower(): value for key, value in exc.headers.items()}
        except (URLError, TimeoutError, OSError) as exc:
            raise EngineError(f"无法连接外部执行引擎：{exc}") from exc
        payload = _decode(raw)
        if status >= 400:
            code, message = _error_body(payload)
            raise EngineError(f"外部执行引擎返回 {status} {code}：{message}")
        return status, response_headers, payload


def _decode(raw: bytes) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise EngineError(f"外部执行引擎返回的不是合法 JSON：{exc}") from exc


def _error_body(payload: Any) -> tuple[str, str]:
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            return str(error.get("code", "error")), str(error.get("message", ""))
    return "error", str(payload)
