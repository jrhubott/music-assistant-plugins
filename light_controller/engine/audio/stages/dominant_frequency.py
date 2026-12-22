"""The strongest frequency, held steady while the readings are weak."""

from __future__ import annotations

import math

from ..events import DominantFrequencyEvent
from ..smoothing import Smoother, Stopwatch
from ..stage import AnalysisStage
from ..state import DominantFrequencyState

_GLIDE_S = 0.12


class DominantFrequency(AnalysisStage[DominantFrequencyEvent, DominantFrequencyState]):
    """Follows the strongest frequency on a scale with equal steps per octave."""

    event_type = DominantFrequencyEvent

    def __init__(
        self, *, low_hz: float = 60.0, high_hz: float = 4000.0, min_strength: float = 0.25
    ) -> None:
        """
        Initialize the stage.

        :param low_hz: The frequency at position 0.0; lower ones count as this one.
        :param high_hz: The frequency at position 1.0; higher ones count as this one.
        :param min_strength: Weaker readings leave the position where it was.
        """
        if not 0 < low_hz < high_hz:
            raise ValueError("low_hz must be above 0 and below high_hz")
        self._low_hz = low_hz
        self._octaves = math.log2(high_hz / low_hz)
        self._min_strength = min_strength
        self._watch = Stopwatch()
        self._position = Smoother(_GLIDE_S)
        self._hz = 0.0
        self._strength = 0.0
        self._clear = False

    def consume(self, event: DominantFrequencyEvent) -> None:
        """Take in a frequency reading."""
        elapsed_s = self._watch.lap(event.timestamp_us)
        self._strength = event.strength
        self._clear = event.hz > 0 and event.strength >= self._min_strength
        if self._clear:
            self._hz = event.hz
            position = math.log2(event.hz / self._low_hz) / self._octaves
            self._position.update(max(0.0, min(1.0, position)), elapsed_s)

    def snapshot(self, now_us: int) -> DominantFrequencyState:
        """Return the strongest frequency."""
        return DominantFrequencyState(
            hz=self._hz,
            position=self._position.value,
            strength=self._strength,
            clear=self._clear,
        )

    def reset(self) -> None:
        """Forget all readings."""
        self._watch.reset()
        self._position.reset()
        self._hz = 0.0
        self._strength = 0.0
        self._clear = False
