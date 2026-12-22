"""How loud the music is now, how loud it was, and where it suddenly gets louder."""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from typing import Final

from ...audio.events import SpectrumEvent
from ...audio.state import MusicState

_COUNTED_BANDS: Final[int] = 11
_SHORT_S: Final[float] = 1.5
_LONG_S: Final[float] = 20.0
_SILENCE: Final[float] = 0.03

# A step up: the music just after a moment is this much louder than just before it.
_STEP: Final[float] = 1.25
_BEFORE_US: Final[int] = 500_000
AFTER_US: Final[int] = 1_000_000
_BEFORE_MIN_FRAMES: Final[int] = 3
_EDGE_FRAMES: Final[int] = 8


class EnergyMeter:
    """
    Follows the energy of the music.

    :ivar short: The average of the last moments.
    :ivar long: The average of the passage.
    """

    def __init__(self) -> None:
        """Initialize the meter."""
        self.reset()

    @property
    def is_silent(self) -> bool:
        """Return whether there is hardly any music."""
        return self.short < _SILENCE

    @property
    def ratio(self) -> float:
        """Return the energy now against that of the passage."""
        return self.short / self.long if self.long > 0.0 else 0.0

    def reset(self) -> None:
        """Forget the music."""
        self.short = 0.0
        self.long = 0.0
        self._since_us: int | None = None

    def update(self, state: MusicState) -> None:
        """
        Take in what was heard since the last frame.

        :param state: The music.
        """
        for event in state.heard(SpectrumEvent):
            energy = _energy(event)
            if self._since_us is None:
                self.short = self.long = energy
            else:
                seconds = max(0, event.timestamp_us - self._since_us) / 1_000_000.0
                self.short += (energy - self.short) * (1.0 - math.exp(-seconds / _SHORT_S))
                self.long += (energy - self.long) * (1.0 - math.exp(-seconds / _LONG_S))
            self._since_us = event.timestamp_us


def energies_ahead(state: MusicState) -> list[tuple[int, float]]:
    """
    Return the moments still to come with their energy, in order.

    :param state: The music.
    """
    return [(event.timestamp_us, _energy(event)) for event in state.ahead(SpectrumEvent)]


def find_step(frames: Sequence[tuple[int, float]], minimum: float, last_us: int) -> int | None:
    """
    Return the moment of the first sudden step up in energy, or None.

    :param frames: Moments with their energy, in order.
    :param minimum: The level the music after the step must reach.
    :param last_us: The latest moment a step may start.
    """
    totals = [0.0, *itertools.accumulate(energy for _, energy in frames)]
    start = end = 0
    best_ratio = 0.0
    best = last = -1
    for index, (timestamp_us, _) in enumerate(frames):
        edge_end = index + _EDGE_FRAMES
        if timestamp_us > last_us or edge_end > len(frames):
            break
        last = index
        while frames[start][0] < timestamp_us - _BEFORE_US:
            start += 1
        while end < len(frames) and frames[end][0] < timestamp_us + AFTER_US:
            end += 1
        end = max(end, edge_end)
        if index - start < _BEFORE_MIN_FRAMES:
            continue
        before = (totals[index] - totals[start]) / (index - start)
        edge = (totals[edge_end] - totals[index]) / _EDGE_FRAMES
        sustained = (totals[end] - totals[index]) / (end - index)
        ratio = edge / max(before, 1e-6)
        if min(edge, sustained) >= minimum and ratio >= _STEP:
            if ratio > best_ratio:
                best_ratio = ratio
                best = index
        elif best >= 0:
            return frames[best][0]
    # a ratio still climbing at the last known moment may not have reached the step yet
    return frames[best][0] if 0 <= best < last else None


def _energy(event: SpectrumEvent) -> float:
    """Return the energy in the bands below the hiss."""
    bands = event.bands[:_COUNTED_BANDS]
    return sum(math.sqrt(level) for level in bands) / len(bands) if bands else 0.0
