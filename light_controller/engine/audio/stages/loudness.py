"""Loudness, as a fast level, a slow level and the trend between them."""

from __future__ import annotations

from ..events import LoudnessEvent
from ..smoothing import Smoother, Stopwatch
from ..stage import AnalysisStage
from ..state import LoudnessState

_FAST_RISE_S = 0.02
_FAST_FALL_S = 0.15
_RECENT_S = 1.5
_SLOW_S = 8.0
# The difference between the recent and the slow level that counts as a full build.
_FULL_TREND = 0.25


class Loudness(AnalysisStage[LoudnessEvent, LoudnessState]):
    """Follows how loud the music is."""

    event_type = LoudnessEvent

    def __init__(self) -> None:
        """Initialize the stage."""
        self._watch = Stopwatch()
        self._fast = Smoother(_FAST_RISE_S, _FAST_FALL_S)
        self._recent = Smoother(_RECENT_S)
        self._slow = Smoother(_SLOW_S)

    def consume(self, event: LoudnessEvent) -> None:
        """Take in a loudness reading."""
        elapsed_s = self._watch.lap(event.timestamp_us)
        for smoother in (self._fast, self._recent, self._slow):
            smoother.update(event.level, elapsed_s)

    def snapshot(self, now_us: int) -> LoudnessState:
        """Return the loudness."""
        trend = (self._recent.value - self._slow.value) / _FULL_TREND
        return LoudnessState(
            fast=self._fast.value, slow=self._slow.value, trend=max(-1.0, min(1.0, trend))
        )

    def reset(self) -> None:
        """Forget all readings."""
        self._watch.reset()
        for smoother in (self._fast, self._recent, self._slow):
            smoother.reset()
