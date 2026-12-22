"""
Holds each light at a few flashes per second; not a certified photosensitivity safeguard.

Unlike the `FlashLimit` frame stage it can keep flashes free for white hits that are planned.
"""

from __future__ import annotations

from collections import deque
from typing import Final

from ..rgb import RGB, scale

MAX_FLASHES: Final[int] = 3
WINDOW_US: Final[int] = 1_000_000
_STEP: Final[float] = 0.1


class _FlashCounter:
    """Counts the flashes of one brightness measure of a light."""

    def __init__(self) -> None:
        """Initialize the counter."""
        self._rising = False
        self._peak = 0.0
        self._low = 1.0
        self._flashes: deque[int] = deque()

    def cap(self, now_us: int, value: float, reserved: int) -> float:
        """Return how bright the light may get, at most the value the look wants."""
        if self._rising and value > self._peak - _STEP:
            return value
        low = value if self._rising else min(self._low, value)
        if value < low + _STEP or self.spare(now_us) > reserved:
            return value
        return low + _STEP * 0.9

    def record(self, now_us: int, value: float) -> None:
        """Take in the brightness the light really shows."""
        if self._rising:
            self._peak = max(self._peak, value)
            if value <= self._peak - _STEP:
                self._rising = False
                self._low = value
            return
        self._low = min(self._low, value)
        if value >= self._low + _STEP:
            self._flashes.append(now_us)
            self._rising = True
            self._peak = value

    def spare(self, now_us: int) -> int:
        """Return how many flashes may still start now."""
        while self._flashes and now_us - self._flashes[0] >= WINDOW_US:
            self._flashes.popleft()
        return MAX_FLASHES - len(self._flashes)


class FlashLimiter:
    """Dims one light whenever it would start a flash too many."""

    def __init__(self) -> None:
        """Initialize the limiter."""
        # white as bright as a color is still a flash, so whiteness is counted as well
        self._level = _FlashCounter()
        self._light = _FlashCounter()

    def apply(self, now_us: int, color: RGB, reserved: int = 0) -> RGB:
        """
        Return a color, dimmed when it would be a flash too many.

        :param now_us: The moment.
        :param color: The color the look wants.
        :param reserved: Flashes to keep free for the white hits of the next second.
        """
        level = max(color)
        factor = 1.0
        if level > 0.0:
            light = level + 0.5 * min(color)
            factor = min(
                self._level.cap(now_us, level, reserved) / level,
                self._light.cap(now_us, light, reserved) / light,
            )
        shown = color if factor >= 1.0 else scale(color, factor)
        self._level.record(now_us, max(shown))
        self._light.record(now_us, max(shown) + 0.5 * min(shown))
        return shown

    def spare(self, now_us: int) -> int:
        """
        Return how many flashes the light may still start now.

        :param now_us: The moment.
        """
        return min(self._level.spare(now_us), self._light.spare(now_us))
