"""测试时间缩放自身的检查。"""

from __future__ import annotations

import pytest

from tests.e2e.harness.timing import ENV, scaled, time_scale


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, 1.0),
        ("", 1.0),
        ("   ", 1.0),
        ("2.5", 2.5),
        ("0.5", 0.5),
    ],
)
def test_time_scale_reads_a_positive_factor(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, raw)
    assert time_scale() == expected


@pytest.mark.parametrize("raw", ["0", "-1", "nan", "inf", "-inf", "abc"])
def test_time_scale_rejects_invalid_values(monkeypatch, raw):
    monkeypatch.setenv(ENV, raw)
    with pytest.raises(ValueError, match=ENV):
        time_scale()


@pytest.mark.parametrize(
    ("base", "factor", "expected"), [(10.0, 1.0, 10.0), (0.5, 4.0, 2.0), (0.0, 3.0, 0.0)]
)
def test_scaled_applies_the_factor(monkeypatch, base, factor, expected):
    monkeypatch.setenv(ENV, str(factor))
    assert scaled(base) == pytest.approx(expected)


def test_scaled_rejects_negative_seconds(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    with pytest.raises(ValueError, match="不能为负"):
        scaled(-1)
