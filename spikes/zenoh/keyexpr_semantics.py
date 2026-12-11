#!/usr/bin/env python3
"""W-72 spike: Zenoh key-expression semantics vs DESIGN section 9.

DESIGN (docs/coordinator/02-design.md section 9) declares:

    key expressions are ``/``-separated; ``*`` matches exactly one chunk;
    ``**`` matches zero or more chunks.  Semantics match Zenoh so that the
    in-process bus can later be replaced by Zenoh.

This script checks that claim three ways for each case:

1. ``design``   - expectation derived literally from the sentence above.
2. ``includes`` - ``zenoh.KeyExpr(pattern).includes(zenoh.KeyExpr(key))``.
3. ``delivery`` - a real subscriber on ``pattern`` receives a real ``put`` on
   ``key`` in the same session.

Exit code is 0 when the script ran to completion, even if the observations
disagree with DESIGN.  Disagreements are the finding; they are printed under
"DIFFERENCES FROM DESIGN" and must be resolved by the coordinator, not by this
spike silently picking a behaviour.

The script also probes a few syntax edges (``$*`` escaping, ``**`` placement,
invalid chunk layout) because W-52 will validate keys coming from agent names.
"""

from __future__ import annotations

import sys
import threading
import time

import zenoh

CASES: list[tuple[str, str, bool, str]] = [
    # (subscriber pattern, concrete key, DESIGN expectation, note)
    ("demo/*", "demo/a", True, "* matches exactly one chunk"),
    ("demo/*", "demo/a/b", False, "* must not cross /"),
    ("demo/*", "demo", False, "* must not match zero chunks"),
    ("demo/*/x", "demo/a/x", True, "middle * matches one chunk"),
    ("demo/*/x", "demo/x", False, "middle * cannot vanish"),
    ("*", "a", True, "bare * matches one chunk"),
    ("*", "a/b", False, "bare * is one chunk"),
    ("demo/**", "demo/a", True, "** matches one or more chunks"),
    ("demo/**", "demo/a/b/c", True, "** crosses many chunks"),
    ("demo/**", "demo", True, "DESIGN: ** matches zero chunks too"),
    ("a/**/b", "a/b", True, "DESIGN: ** in the middle can match zero chunks"),
    ("a/**/b", "a/x/b", True, "** in the middle matches one chunk"),
    ("a/**/b", "a/x/y/b", True, "** in the middle matches many chunks"),
    ("a/**/b", "a/x/c", False, "trailing chunk must still match"),
    ("a/**", "a", True, "DESIGN: trailing ** matches zero chunks"),
    ("**", "a", True, "bare ** matches one chunk"),
    ("**", "a/b", True, "bare ** matches many chunks"),
    ("demo/**/x", "demo/x", True, "** in the middle matches zero chunks"),
]


def local_session() -> zenoh.Session:
    """A peer session that needs no network: no listen, no connect, no scouting."""
    config = zenoh.Config()
    config.insert_json5("mode", '"peer"')
    config.insert_json5("listen/endpoints", "[]")
    config.insert_json5("connect/endpoints", "[]")
    config.insert_json5("scouting/multicast/enabled", "false")
    config.insert_json5("scouting/gossip/enabled", "false")
    return zenoh.open(config)


def includes(pattern: str, key: str) -> tuple[bool | None, str]:
    try:
        return zenoh.KeyExpr(pattern).includes(zenoh.KeyExpr(key)), ""
    except Exception as exc:  # spike reports the raw error
        return None, f"{type(exc).__name__}: {exc}"


def delivered(
    session: zenoh.Session, pattern: str, key: str, timeout_s: float = 1.0
) -> tuple[bool | None, str]:
    received = threading.Event()
    sampled: list[str] = []

    def on_sample(sample: zenoh.Sample) -> None:
        sampled.append(str(sample.key_expr))
        received.set()

    try:
        subscriber = session.declare_subscriber(pattern, on_sample)
    except Exception as exc:  # invalid expressions are a finding
        return None, f"declare failed: {type(exc).__name__}: {exc}"
    try:
        # Declarations are asynchronous in Zenoh; give the local dispatcher a
        # moment before publishing, otherwise every case would look like "no".
        time.sleep(0.05)
        try:
            session.put(key, b"w72")
        except Exception as exc:
            return False, f"put failed: {type(exc).__name__}: {exc}"
        if received.wait(timeout_s):
            return True, f"sample key_expr={sampled[0]}"
        return False, "timeout"
    finally:
        subscriber.undeclare()


def syntax_probe(expressions: list[str]) -> list[tuple[str, bool, str]]:
    rows: list[tuple[str, bool, str]] = []
    for expression in expressions:
        try:
            zenoh.KeyExpr(expression)
            rows.append((expression, True, ""))
        except Exception as exc:
            rows.append((expression, False, f"{type(exc).__name__}: {exc}"))
    return rows


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)
    from importlib.metadata import version

    print("== environment ==")
    print(f"python      : {sys.version.splitlines()[0]}")
    print(f"eclipse-zenoh: {version('eclipse-zenoh')}")

    session = local_session()
    rows: list[tuple[str, str, bool, bool | None, bool | None, str, str]] = []
    try:
        for pattern, key, design, note in CASES:
            inc, inc_error = includes(pattern, key)
            did, delivery_detail = delivered(session, pattern, key)
            rows.append((pattern, key, design, inc, did, note, inc_error or delivery_detail))
    finally:
        session.close()

    print()
    print("== key-expression cases ==")
    print("| subscriber | published | DESIGN | includes | delivery | note |")
    print("| --- | --- | --- | --- | --- | --- |")
    disagreements = 0
    for pattern, key, design, inc, did, note, detail in rows:
        inc_text = "ERR" if inc is None else str(inc).lower()
        did_text = "ERR" if did is None else str(did).lower()
        if inc != design or did != design:
            disagreements += 1
            note = f"{note}; includes={inc_text} delivery={did_text}"
        print(f"| `{pattern}` | `{key}` | {str(design).lower()} | {inc_text} | {did_text} | {note} |")
        if (inc is not None and inc != did) or (inc is None and did is not None):
            print(f"  ! includes/delivery disagree ({inc_text} vs {did_text}): {detail}")

    print()
    print("== syntax probe ==")
    probe = syntax_probe(
        [
            "demo/**/x",
            "demo/x**",
            "demo/**x",
            "demo//x",
            "demo/",
            "demo/$*/x",
            "demo/a*b",
        ]
    )
    print("| expression | valid | detail |")
    print("| --- | --- | --- |")
    for expression, valid, detail in probe:
        print(f"| `{expression}` | {str(valid).lower()} | {detail} |")

    # Literal '*' escaping: probe it instead of assuming older docs apply.  A
    # concrete published key may not contain '*' at all, so this only matters
    # if the product ever puts user-controlled names into keys.
    print()
    print("== literal '*' escaping in 1.10.2 ==")
    for expression in ["demo/$*/x", "demo/a$*b", "demo/a$*", "demo/$*a"]:
        valid, detail = syntax_probe([expression])[0][1:]
        print(f"`{expression}` valid={str(valid).lower()} {detail}")

    print()
    if disagreements:
        print(f"DIFFERENCES FROM DESIGN: {disagreements} of {len(rows)} cases disagree.")
        print("These are open semantic questions for the coordinator; see docs/research/zenoh-spike.md.")
    else:
        print(f"All {len(rows)} cases match DESIGN.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
