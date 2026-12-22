"""Smoothing that does not depend on how often values arrive."""

from __future__ import annotations

import math


class Smoother:
    """Follows a value with separate time constants for rising and falling."""

    def __init__(self, rise_s: float, fall_s: float | None = None) -> None:
        """
        Initialize the smoother; the first value is taken as it is.

        :param rise_s: Seconds to cover about 63% of a step up.
        :param fall_s: The same for a step down; `rise_s` when omitted.
        """
        self._rise_s = rise_s
        self._fall_s = rise_s if fall_s is None else fall_s
        self._value: float | None = None

    @property
    def value(self) -> float:
        """Return the smoothed value, 0.0 before the first update."""
        return self._value or 0.0

    def update(self, target: float, elapsed_s: float) -> float:
        """
        Move towards a new value and return the result.

        :param target: The new value.
        :param elapsed_s: Seconds since the previous update.
        """
        if self._value is None:
            self._value = target
        else:
            constant = self._rise_s if target > self._value else self._fall_s
            self._value += (target - self._value) * -math.expm1(-max(0.0, elapsed_s) / constant)
        return self._value

    def reset(self) -> None:
        """Forget the value."""
        self._value = None


class Stopwatch:
    """Measures the seconds between event timestamps."""

    def __init__(self) -> None:
        """Initialize the stopwatch."""
        self._last_us: int | None = None

    def lap(self, timestamp_us: int) -> float:
        """
        Return the seconds since the previous lap, 0.0 for the first.

        :param timestamp_us: The timestamp of this lap.
        """
        last, self._last_us = self._last_us, timestamp_us
        return 0.0 if last is None else max(0, timestamp_us - last) / 1_000_000

    def reset(self) -> None:
        """Forget the previous lap."""
        self._last_us = None
