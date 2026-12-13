"""性能基准回归门禁：比较两次 JSON 结果，定位变慢的场景。

用法（在仓库根目录）::

    # 第一次运行：把当前结果保存为同机基线
    python tools/bench_gate.py --current bench.json --write-baseline baseline.json

    # 之后的运行：与基线比较；中位数慢超过 1.25 倍即失败
    python tools/bench_gate.py --current bench.json --baseline baseline.json --max-ratio 1.25

支持两种 JSON 输出：

- ``python -m tests.bench --json``：条目带 ``suite`` / ``scenario`` / ``params`` / ``median_ms``；
- ``python tools/bench.py --json``：条目带 ``scenario`` / ``median`` 以及 ``agents`` 等参数。

只比较两边都有的场景的中位数（毫秒），并始终按场景参数区分（例如 roles=1 与 roles=8）。
绝对数字受机器与负载影响，基线应当来自同一台机器或同一类 CI runner；跨机比较只适合
观察数量级异常。``--warn-only`` 让回归只报告不改变退出码，适合刚接入时的观察期。
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# 参数里只取这些字段作为场景标识；其余字段（如 tasks/samples）不参与匹配。
_PARAM_NAMES = ("agents", "sessions", "rounds", "roles", "tasks")
_STATUS_LABELS = {
    "regressed": "回归",
    "improved": "变快",
    "ok": "持平",
    "new": "新增",
    "missing": "基线独有",
}


@dataclass(frozen=True)
class Sample:
    """一个可比较的基准场景。"""

    key: str
    suite: str
    scenario: str
    params: dict[str, Any]
    median_ms: float


@dataclass(frozen=True)
class Comparison:
    """基线与当前结果的一行对比。"""

    key: str
    baseline_ms: float | None
    current_ms: float | None
    ratio: float | None
    status: str


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SystemExit(f"无法读取 {path}：{exc}") from exc
    except ValueError as exc:
        raise SystemExit(f"{path} 不是合法 JSON：{exc}") from exc
    if not isinstance(payload, dict):
        raise SystemExit(f"{path} 顶层必须是 JSON 对象")
    return payload


def _params(row: dict[str, Any]) -> dict[str, Any]:
    params = row.get("params")
    if isinstance(params, dict):
        return dict(params)
    return {name: row[name] for name in _PARAM_NAMES if name in row}


def _key(suite: str, scenario: str, params: dict[str, Any]) -> str:
    if not params:
        return f"{suite}/{scenario}"
    rendered = ",".join(
        f"{name}={json.dumps(params[name], ensure_ascii=False, sort_keys=True)}" for name in sorted(params)
    )
    return f"{suite}/{scenario}[{rendered}]"


def load_samples(payload: dict[str, Any]) -> dict[str, Sample]:
    """把两种基准 JSON 归一化成 ``key -> Sample``。"""
    results = payload.get("results")
    if not isinstance(results, list) or not results:
        raise SystemExit("基准结果缺少非空的 results 列表")

    samples: dict[str, Sample] = {}
    for index, row in enumerate(results):
        if not isinstance(row, dict):
            raise SystemExit(f"results[{index}] 必须是对象")
        scenario = row.get("scenario")
        if not isinstance(scenario, str) or not scenario:
            raise SystemExit(f"results[{index}] 缺少字符串字段 scenario")
        suite = "e2e"
        suite_value = row.get("suite")
        if isinstance(suite_value, str):
            suite = suite_value
        params = _params(row)
        median = row.get("median_ms", row.get("median"))
        if not isinstance(median, (int, float)) or isinstance(median, bool):
            raise SystemExit(f"results[{index}] 缺少数值字段 median_ms / median")
        median_ms = float(median)
        if not math.isfinite(median_ms) or median_ms <= 0:
            raise SystemExit(f"results[{index}] 的中位数必须为正的有限数：{median!r}")
        key = _key(suite, scenario, params)
        if key in samples:
            raise SystemExit(f"基准结果里出现重复场景：{key}")
        samples[key] = Sample(
            key=key,
            suite=suite,
            scenario=scenario,
            params=params,
            median_ms=median_ms,
        )
    return samples


def compare(
    current: dict[str, Sample],
    baseline: dict[str, Sample],
    *,
    max_ratio: float = 1.5,
    improve_ratio: float = 0.9,
) -> list[Comparison]:
    """按场景比较中位数；只有两边都存在的场景才判定回归。"""
    if max_ratio <= 0:
        raise ValueError("max_ratio 必须为正数")
    if not 0 < improve_ratio < 1:
        raise ValueError("improve_ratio 必须在 (0, 1) 内")

    rows: list[Comparison] = []
    for key in sorted(set(current) | set(baseline)):
        cur = current.get(key)
        base = baseline.get(key)
        if cur is None:
            rows.append(Comparison(key, base.median_ms if base else None, None, None, "missing"))
            continue
        if base is None:
            rows.append(Comparison(key, None, cur.median_ms, None, "new"))
            continue
        ratio = cur.median_ms / base.median_ms
        if ratio > max_ratio:
            status = "regressed"
        elif ratio < improve_ratio:
            status = "improved"
        else:
            status = "ok"
        rows.append(Comparison(key, base.median_ms, cur.median_ms, ratio, status))
    return rows


def regressions(rows: list[Comparison]) -> list[Comparison]:
    return [row for row in rows if row.status == "regressed"]


def _percent(ratio: float | None) -> str:
    if ratio is None:
        return "—"
    return f"{(ratio - 1) * 100:+.1f}%"


def _ms(value: float | None) -> str:
    return "—" if value is None else f"{value:.4f}"


def render_markdown(rows: list[Comparison], *, max_ratio: float) -> str:
    lines = [
        "## 性能基准回归门禁",
        "",
        f"判定阈值：当前中位数 / 基线中位数 > **{max_ratio:.2f}** 记为回归；只比较两边都存在的场景。",
        "",
        "| 场景 | 基线中位 ms | 当前中位 ms | 变化 | 判定 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row.key}` | {_ms(row.baseline_ms)} | {_ms(row.current_ms)} | "
            f"{_percent(row.ratio)} | {_STATUS_LABELS[row.status]} |"
        )
    failed = regressions(rows)
    lines.extend(
        [
            "",
            f"共 {len(rows)} 个场景，回归 {len(failed)} 个。",
        ]
    )
    if failed:
        lines.append("")
        lines.append("超过阈值的场景：")
        for row in failed:
            lines.append(f"- `{row.key}`：{_percent(row.ratio)}")
    return "\n".join(lines) + "\n"


def _row_dict(row: Comparison) -> dict[str, Any]:
    return {
        "key": row.key,
        "baseline_ms": None if row.baseline_ms is None else round(row.baseline_ms, 6),
        "current_ms": None if row.current_ms is None else round(row.current_ms, 6),
        "ratio": None if row.ratio is None else round(row.ratio, 6),
        "status": row.status,
    }


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="比较两次性能基准 JSON，报告回归场景")
    parser.add_argument("--current", type=Path, required=True, help="本次基准 JSON")
    parser.add_argument("--baseline", type=Path, help="基线 JSON；不提供时只做格式校验")
    parser.add_argument("--write-baseline", type=Path, help="把本次结果写为基线文件")
    parser.add_argument("--max-ratio", type=float, default=1.5, help="回归阈值，默认 1.5（慢 50%%）")
    parser.add_argument("--warn-only", action="store_true", help="发现回归仍返回 0")
    parser.add_argument("--json", action="store_true", help="输出机器可读摘要")
    parser.add_argument("--report", type=Path, help="把 Markdown 报告写入文件")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = _read_json(args.current)
    current = load_samples(payload)

    rows: list[Comparison] = []
    if args.baseline is not None:
        baseline = load_samples(_read_json(args.baseline))
        rows = compare(current, baseline, max_ratio=args.max_ratio)

    if args.write_baseline is not None:
        args.write_baseline.parent.mkdir(parents=True, exist_ok=True)
        args.write_baseline.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    if rows:
        markdown = render_markdown(rows, max_ratio=args.max_ratio)
    elif args.write_baseline is not None:
        markdown = f"已写入基线：{len(current)} 个场景 → `{args.write_baseline}`\n"
    else:
        markdown = f"已读取 {len(current)} 个场景；未提供 --baseline，跳过比较。\n"

    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(markdown, encoding="utf-8")

    failed = regressions(rows)
    if args.json:
        summary = {
            "scenarios": len(rows) or len(current),
            "regressions": len(failed),
            "max_ratio": args.max_ratio,
            "rows": [_row_dict(row) for row in rows],
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(markdown, end="")

    if failed and not args.warn_only:
        print(
            f"性能门禁失败：{len(failed)} 个场景超过 {args.max_ratio:.2f} 倍（可用 --warn-only 只报告）",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
