"""F-BUDGET-003 调度器优先级与同级 FIFO。"""

from __future__ import annotations

from platoon.clock import LogicalClock
from platoon.scheduler import Scheduler


def test_priority_events_run_highest_first_and_keep_fifo_for_ties() -> None:
    scheduler = Scheduler(LogicalClock())
    seen: list[str] = []
    scheduler.event_handler = lambda event: seen.append(str(event["id"]))
    scheduler.start()
    try:
        scheduler.post_event({"id": "low"}, priority=1)
        scheduler.post_event({"id": "high-first"}, priority=9)
        scheduler.post_event({"id": "high-second"}, priority=9)
        scheduler.post_event({"id": "zero"}, priority=0)
        scheduler.call(lambda: None)
        assert seen == ["high-first", "high-second", "low", "zero"]
    finally:
        scheduler.stop()


def test_same_priority_events_prefer_earlier_deadline_then_fifo_and_missing_deadline_last() -> None:
    scheduler = Scheduler(LogicalClock())
    seen: list[str] = []
    scheduler.event_handler = lambda event: seen.append(str(event["id"]))
    scheduler.start()
    try:
        scheduler.post_event({"id": "no-deadline"}, priority=2)
        scheduler.post_event({"id": "late"}, priority=2, deadline=20.0)
        scheduler.post_event({"id": "early-first"}, priority=2, deadline=10.0)
        scheduler.post_event({"id": "early-second"}, priority=2, deadline=10.0)
        scheduler.post_event({"id": "urgent-no-deadline"}, priority=3)
        scheduler.call(lambda: None)
        assert seen == [
            "urgent-no-deadline",
            "early-first",
            "early-second",
            "late",
            "no-deadline",
        ]
    finally:
        scheduler.stop()
