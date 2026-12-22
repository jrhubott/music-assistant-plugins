"""The frequency bands as the effects of the Hue plugin are tuned for."""

from __future__ import annotations

from ..audio.events import SpectrumEvent
from ..audio.state import MusicState

# Weight of the newest frame.
_SMOOTHING = 0.4
# Fainter bands count as silence, so that they do not flicker in quiet passages.
_GATE = 0.05
_GAMMA = 0.5


class SmoothSpectrum:
    """Smooths the bands per frame and lifts the quiet ones."""

    def __init__(self) -> None:
        """Initialize the spectrum."""
        self.bands: list[float] = []
        self._smoothed: list[float] = []

    def update(self, state: MusicState) -> list[list[float]]:
        """
        Take in what was heard since the last frame.

        :param state: The music.
        :return: The bands after each new spectrum; usually one, or none.
        """
        updates = []
        for event in state.heard(SpectrumEvent):
            self._consume(event.bands)
            updates.append(self.bands)
        return updates

    def reset(self) -> None:
        """Forget the bands."""
        self.bands = []
        self._smoothed = []

    def _consume(self, levels: tuple[float, ...]) -> None:
        """Take in one spectrum."""
        smoothed = list(levels)
        if len(self._smoothed) == len(levels):
            smoothed = [
                before + (level - before) * _SMOOTHING
                for before, level in zip(self._smoothed, levels, strict=True)
            ]
        self._smoothed = smoothed
        self.bands = [0.0 if level < _GATE else min(1.0, level**_GAMMA) for level in smoothed]
