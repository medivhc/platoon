"""基准入口：``python -m tests.bench``。

示例::

    python -m tests.bench --suite all --repeat 30
    python -m tests.bench --suite spec --roles 1 8 50 --json
    python -m tests.bench --suite e2e --throughput-tasks 200 --output /tmp/bench.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .support import (
    BenchmarkResult,
    ensure_src_on_path,
    environment,
    format_environment,
    format_json,
    format_markdown,
)

ensure_src_on_path()

from . import bench_decision, bench_e2e, bench_pipeline, bench_spec  # noqa: E402

_SUITES = ("spec", "decision", "pipeline", "e2e")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Platoon spec / 决策 / pipeline 性能基准")
    parser.add_argument(
        "--suite",
        action="append",
        choices=(*_SUITES, "all"),
        help="要运行的套件，可重复；默认 all",
    )
    parser.add_argument("--repeat", type=int, default=30, help="每个场景的样本数，默认 30")
    parser.add_argument("--roles", type=int, nargs="+", default=[1, 8, 50], help="spec 基准的角色数")
    parser.add_argument(
        "--launch-roles",
        type=int,
        nargs="+",
        default=[1, 8],
        help="端到端启动基准的角色数",
    )
    parser.add_argument(
        "--snapshot-sizes",
        type=int,
        nargs="+",
        default=[10, 100, 1000],
        help="快照发布基准的任务数",
    )
    parser.add_argument("--throughput-tasks", type=int, default=500, help="每轮吞吐任务数")
    parser.add_argument("--throughput-rounds", type=int, default=5, help="吞吐测量轮数")
    parser.add_argument("--json", action="store_true", help="输出 JSON 而不是 Markdown")
    parser.add_argument("--output", type=Path, help="把结果写入文件")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    selected = set(args.suite or ["all"])
    if "all" in selected:
        selected = set(_SUITES)

    results: list[BenchmarkResult] = []
    if "spec" in selected:
        results.extend(bench_spec.run(roles=tuple(args.roles), repeat=args.repeat))
    if "decision" in selected:
        results.extend(bench_decision.run(repeat=args.repeat))
    if "pipeline" in selected:
        results.extend(
            bench_pipeline.run(
                repeat=args.repeat,
                snapshot_sizes=tuple(args.snapshot_sizes),
            )
        )
    if "e2e" in selected:
        results.extend(
            bench_e2e.run(
                repeat=args.repeat,
                launch_roles=tuple(args.launch_roles),
                throughput_tasks=args.throughput_tasks,
                throughput_rounds=args.throughput_rounds,
            )
        )

    env = environment()
    output = format_json(results, env) if args.json else format_markdown(results, env)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output, encoding="utf-8")
        print(f"已写入 {args.output}", file=sys.stderr)
    else:
        print(format_environment(env), file=sys.stderr)
        print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
