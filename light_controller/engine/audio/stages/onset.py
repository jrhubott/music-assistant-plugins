"""Sudden hits, each fading out over a fixed time."""

from __future__ import annotations

from ..events import OnsetEvent
from ..stage import AnalysisStage
from ..state import OnsetState


class Onset(AnalysisStage[OnsetEvent, OnsetState]):
    """Holds the last hit while it fades."""

    event_type = OnsetEvent

    def __init__(self, *, fade_us: int = 250_000, min_strength: float = 0.25) -> None:
        """
        Initialize the stage.

        :param fade_us: How long a hit takes to fade out.
        :param min_strength: Weaker hits are ignored.
        """
        self._fade_us = fade_us
        self._min_strength = min_strength
        self._hit: OnsetEvent | None = None

    def consume(self, event: OnsetEvent) -> None:
        """Take in a hit, unless it is weaker than what is left of the previous one."""
        if event.strength >= max(self._min_strength, self._level(event.timestamp_us)):
            self._hit = event

    def snapshot(self, now_us: int) -> OnsetState:
        """Return what is left of the last hit."""
        return OnsetState(level=self._level(now_us))

    def reset(self) -> None:
        """Forget the last hit."""
        self._hit = None

    def _level(self, now_us: int) -> float:
        """Return what is left of the last hit."""
        if self._hit is None:
            return 0.0
        left = 1.0 - (now_us - self._hit.timestamp_us) / self._fade_us
        return self._hit.strength * max(0.0, min(1.0, left))
