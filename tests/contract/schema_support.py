"""HTTP 契约快照的加载、校验与请求回放支持。

快照用一份可读的 JSON 描述每个端点的请求/响应 schema。这里实现一个只覆盖
测试所需子集的校验器：对象、数组、标量、枚举、可空、``extends`` 与 ``$ref``。
它不是通用 JSON Schema 实现，但会把结构漂移报告成带路径的明确错误。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

SNAPSHOT_PATH = Path(__file__).with_name("http_api_snapshot.json")
TOKEN = "contract-secret"


@dataclass(frozen=True)
class Response:
    status: int
    body: Any
    headers: dict[str, str]
    content_type: str


class Snapshot:
    """加载并校验一份端点契约快照。"""

    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data

    @classmethod
    def load(cls, path: Path = SNAPSHOT_PATH) -> Snapshot:
        return cls(json.loads(path.read_text(encoding="utf-8")))

    @property
    def endpoints(self) -> dict[str, dict[str, Any]]:
        return self.data["endpoints"]

    @property
    def enums(self) -> dict[str, list[str]]:
        return self.data["enums"]

    def validate(self, value: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
        """返回所有错误；空列表表示通过。"""
        errors: list[str] = []
        self._validate(value, schema, path, errors)
        return errors

    def assert_valid(self, value: Any, schema: dict[str, Any], path: str = "$") -> None:
        errors = self.validate(value, schema, path)
        assert not errors, "契约校验失败：\n" + "\n".join(errors)

    # ---- 内部实现 ------------------------------------------------------
    def _resolve(self, node: dict[str, Any]) -> dict[str, Any]:
        if "ref" in node:
            resolved = self.data["definitions"][str(node["ref"])]
            if set(node) == {"ref"}:
                return self._resolve(resolved)
            node = {**resolved, **{key: value for key, value in node.items() if key != "ref"}}
        if "extends" not in node:
            return node
        base = self._resolve(self.data["definitions"][str(node["extends"])])
        merged = {**base, **{key: value for key, value in node.items() if key != "extends"}}
        merged["properties"] = {**base.get("properties", {}), **node.get("properties", {})}
        merged["required"] = list(dict.fromkeys([*base.get("required", []), *node.get("required", [])]))
        merged["closed"] = node.get("closed", base.get("closed", False))
        merged.setdefault("kind", "object")
        return merged

    def _validate(self, value: Any, node: dict[str, Any], path: str, errors: list[str]) -> None:
        node = self._resolve(node)
        kind = node.get("kind")
        if kind == "any":
            return
        if kind == "nullable":
            if value is not None:
                self._validate(value, node["of"], path, errors)
            return
        if kind == "enum":
            declared = node["enum"]
            allowed = self.enums[str(declared)] if isinstance(declared, str) else list(declared)
            label = declared if isinstance(declared, str) else json.dumps(declared, ensure_ascii=False)
            if value not in allowed:
                errors.append(f"{path}: 值 {value!r} 不在枚举 {label} 中 {allowed}")
            return
        if kind == "object":
            self._validate_object(value, node, path, errors)
            return
        if kind == "array":
            self._validate_array(value, node, path, errors)
            return
        if kind == "string":
            if not isinstance(value, str):
                errors.append(f"{path}: 期望字符串，实际 {type(value).__name__}")
                return
            if len(value) < int(node.get("min_length", 0)):
                errors.append(f"{path}: 字符串长度 {len(value)} 小于最小长度 {node['min_length']}")
            pattern = node.get("pattern")
            if pattern is not None and re.search(str(pattern), value) is None:
                errors.append(f"{path}: 字符串 {value!r} 不匹配 {pattern!r}")
            return
        if kind == "integer":
            if isinstance(value, bool) or not isinstance(value, int):
                errors.append(f"{path}: 期望整数，实际 {type(value).__name__}")
                return
            self._validate_bounds(value, node, path, errors)
            return
        if kind == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                errors.append(f"{path}: 期望数字，实际 {type(value).__name__}")
                return
            self._validate_bounds(value, node, path, errors)
            return
        if kind == "boolean":
            if not isinstance(value, bool):
                errors.append(f"{path}: 期望布尔值，实际 {type(value).__name__}")
            return
        if kind == "null":
            if value is not None:
                errors.append(f"{path}: 期望 null，实际 {value!r}")
            return
        errors.append(f"{path}: 未知 schema kind {kind!r}")

    def _validate_object(self, value: Any, node: dict[str, Any], path: str, errors: list[str]) -> None:
        if not isinstance(value, dict):
            errors.append(f"{path}: 期望对象，实际 {type(value).__name__}")
            return
        properties = node.get("properties", {})
        for name in node.get("required", []):
            if name not in value:
                errors.append(f"{path}: 缺少必填字段 {name!r}")
        if node.get("closed"):
            extra = sorted(set(value) - set(properties))
            if extra:
                errors.append(f"{path}: 出现未声明的字段 {extra}")
        for name, child in properties.items():
            if name in value:
                self._validate(value[name], child, f"{path}.{name}", errors)

    def _validate_array(self, value: Any, node: dict[str, Any], path: str, errors: list[str]) -> None:
        if not isinstance(value, list):
            errors.append(f"{path}: 期望数组，实际 {type(value).__name__}")
            return
        if "length" in node and len(value) != int(node["length"]):
            errors.append(f"{path}: 数组长度 {len(value)} 不等于 {node['length']}")
        if "min_length" in node and len(value) < int(node["min_length"]):
            errors.append(f"{path}: 数组长度 {len(value)} 小于 {node['min_length']}")
        items = node.get("items")
        if items is not None:
            for index, item in enumerate(value):
                self._validate(item, items, f"{path}[{index}]", errors)
        if node.get("unique"):
            seen: list[Any] = []
            for item in value:
                if item in seen:
                    errors.append(f"{path}: 数组元素重复 {item!r}")
                seen.append(item)

    @staticmethod
    def _validate_bounds(value: int | float, node: dict[str, Any], path: str, errors: list[str]) -> None:
        if "minimum" in node and value < node["minimum"]:
            errors.append(f"{path}: {value} 小于最小值 {node['minimum']}")
        if "maximum" in node and value > node["maximum"]:
            errors.append(f"{path}: {value} 大于最大值 {node['maximum']}")


def request_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    token: str | None = TOKEN,
) -> Response:
    """发送一次 JSON 请求，返回状态、解析后的响应体与响应头。"""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, data=data, method=method, headers=headers)
    try:
        with urlopen(request, timeout=10) as response:
            raw = response.read()
            body = json.loads(raw) if raw else None
            return Response(
                status=int(response.status),
                body=body,
                headers={name.lower(): value for name, value in response.headers.items()},
                content_type=response.headers.get("Content-Type", ""),
            )
    except HTTPError as exc:
        raw = exc.read()
        body = json.loads(raw) if raw else None
        return Response(
            status=int(exc.code),
            body=body,
            headers={name.lower(): value for name, value in exc.headers.items()},
            content_type=exc.headers.get("Content-Type", ""),
        )


def request_view(case: Case) -> dict[str, Any]:
    """把用例中的 body/query 归一化成请求 schema 的校验对象。"""
    query = {
        name: values[0]
        for name, values in parse_qs(urlsplit(case.path).query, keep_blank_values=True).items()
    }
    if case.request_in == "query":
        return query
    return dict(case.payload or {})


@dataclass(frozen=True)
class Case:
    """一条需要回放的 HTTP 请求及其期望。"""

    name: str
    method: str
    path: str
    status: int
    endpoint: str | None = None
    payload: dict[str, Any] | None = None
    token: str | None = TOKEN
    error: bool = False
    expected_headers: tuple[tuple[str, str], ...] = ()
    request_in: str = "body"
