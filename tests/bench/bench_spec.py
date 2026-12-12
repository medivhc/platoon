"""spec 加载基准：YAML 解析、校验、规格转换与回写。

每一层都单独计时，便于判断回归发生在读文件、YAML 解析、业务校验还是对象转换。
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import yaml

from platoon.spec import load_spec, parse_spec, validate_spec

from .support import BenchmarkResult, measure, result


def build_spec_data(roles: int, *, knowledge: int = 4) -> dict[str, Any]:
    """构造一个合法组织声明：1 个顶层 PM + ``roles - 1`` 个直属下级。"""
    if roles < 1:
        raise ValueError("roles 必须 >= 1")
    spec: dict[str, Any] = {
        "org": f"bench-spec-{roles}",
        "roles": {
            "pm": {"reports_to": None, "budget": 100_000, "model": "scripted"},
        },
    }
    for index in range(1, roles):
        spec["roles"][f"w{index}"] = {
            "reports_to": "pm",
            "budget": 10_000,
            "model": "scripted",
            "tools": ["read_file", "run_tests"],
        }
    if knowledge:
        spec["knowledge"] = {
            f"note-{index}": {
                "owner": "pm",
                "value": {"title": f"共享知识 {index}", "body": "x" * 80},
            }
            for index in range(knowledge)
        }
    spec["supervision"] = {
        "heartbeat_timeout_s": 0.5,
        "max_rejections": 2,
        "max_violations": 2,
        "max_invalid_outputs": 2,
    }
    return spec


def run(*, roles: tuple[int, ...] = (1, 8, 50), repeat: int = 30) -> list[BenchmarkResult]:
    results: list[BenchmarkResult] = []
    with tempfile.TemporaryDirectory(prefix="platoon-bench-spec-") as tmp:
        root = Path(tmp)
        for role_count in roles:
            data = build_spec_data(role_count)
            text = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
            path = root / f"org-{role_count}.yaml"
            path.write_text(text, encoding="utf-8")
            params = {"roles": role_count, "yaml_bytes": len(text.encode("utf-8"))}

            results.append(
                result(
                    "spec",
                    "yaml-parse",
                    measure(lambda text=text: yaml.safe_load(text), repeat=repeat, number=10),
                    params=params,
                    number=10,
                )
            )
            results.append(
                result(
                    "spec",
                    "validate",
                    measure(lambda data=data: validate_spec(data), repeat=repeat, number=10),
                    params=params,
                    number=10,
                )
            )
            results.append(
                result(
                    "spec",
                    "parse",
                    measure(lambda data=data: parse_spec(data), repeat=repeat, number=5),
                    params=params,
                    number=5,
                )
            )
            results.append(
                result(
                    "spec",
                    "load",
                    measure(lambda path=path: load_spec(path), repeat=repeat),
                    params=params,
                )
            )
            parsed = parse_spec(data)
            results.append(
                result(
                    "spec",
                    "to-dict",
                    measure(parsed.to_dict, repeat=repeat, number=10),
                    params=params,
                    number=10,
                )
            )
    return results
