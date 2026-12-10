"""可追溯性检查：FEATURES.md 中的功能点是否都有测试引用。

用法：
    python tools/check_trace.py          # 只检查 [MVP]
    python tools/check_trace.py --all    # 检查全部功能点

测试通过 @pytest.mark.feature("F-XXX-000") 或在测试名/文档字符串中写出 ID 来引用功能点。
存在未覆盖的 [MVP] 功能点时，退出码为 1。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEADING = re.compile(r"^###\s+(F-[A-Z]+-\d{3})\s+(.*?)\s*\[(MVP|V2|后续)\]", re.M)
REF = re.compile(r"F-[A-Z]+-\d{3}")


def features() -> dict[str, tuple[str, str]]:
    text = (ROOT / "FEATURES.md").read_text(encoding="utf-8")
    return {m[1]: (m[2], m[3]) for m in HEADING.finditer(text)}


def referenced() -> set[str]:
    refs: set[str] = set()
    for f in (ROOT / "tests").rglob("test_*.py"):
        refs |= set(REF.findall(f.read_text(encoding="utf-8")))
    return refs


def main() -> int:
    check_all = "--all" in sys.argv
    feats = features()
    refs = referenced()

    unknown = sorted(refs - feats.keys())
    missing = sorted(
        fid for fid, (_, scope) in feats.items()
        if fid not in refs and (check_all or scope == "MVP")
    )

    mvp_total = sum(1 for _, s in feats.values() if s == "MVP")
    mvp_done = sum(1 for fid, (_, s) in feats.items() if s == "MVP" and fid in refs)
    print(f"功能点 {len(feats)} 个，其中 MVP {mvp_total} 个；已有测试覆盖的 MVP：{mvp_done}/{mvp_total}")

    if unknown:
        print("\n测试中引用了 FEATURES.md 里不存在的 ID：")
        for fid in unknown:
            print(f"  {fid}")
    if missing:
        print("\n尚无测试的功能点：")
        for fid in missing:
            title, scope = feats[fid]
            print(f"  {fid}  [{scope}] {title}")

    return 1 if (missing or unknown) else 0


if __name__ == "__main__":
    sys.exit(main())
