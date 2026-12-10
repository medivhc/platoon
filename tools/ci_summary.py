"""把 pytest 的 junit 报告汇总成 Markdown，写进 CI 摘要：已通过 / 未实现 / 失败。

用法：python tools/ci_summary.py report.xml
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from collections import Counter


def main(path: str) -> None:
    root = ET.parse(path).getroot()
    counts: Counter[str] = Counter()
    by_feature: dict[str, Counter[str]] = {}
    for case in root.iter("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            status = "失败"
        elif case.find("skipped") is not None:
            skipped = case.find("skipped")
            kind = skipped.get("type", "") if skipped is not None else ""
            status = "未实现" if "xfail" in kind else "跳过"
        else:
            status = "通过"
        counts[status] += 1
        name = case.get("name", "")
        if name.startswith("test_F_"):
            feature = "-".join(name.split("_")[1:3])  # F-TASK
            by_feature.setdefault(feature, Counter())[status] += 1

    print("## MVP 实现进度\n")
    print(" · ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    print("\n| 模块 | 通过 | 未实现 | 失败 |\n| --- | --- | --- | --- |")
    for feature, c in sorted(by_feature.items()):
        print(f"| {feature} | {c['通过']} | {c['未实现']} | {c['失败']} |")


if __name__ == "__main__":
    main(sys.argv[1])
