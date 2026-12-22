"""Hits in the bass, the middle and the treble, and the sparks they set off."""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from typing import Final

# kick, snare and hi-hats
_BANDS: Final[tuple[slice, ...]] = (slice(0, 2), slice(3, 11), slice(11, 17))
_HATS: Final[int] = 2
_FAST_STEP: Final[float] = 0.7
_SLOW_STEP: Final[float] = 0.03
_SCALE: Final[float] = 5.0
_FADE_US: Final[float] = 140_000.0

_SPARK_THRESHOLD: Final[float] = 0.35
_SPARK_GAP_US: Final[int] = 90_000
_SPARK_FADE_US: Final[float] = 180_000.0


class BandHits:
    """
    Follows the hits of kick, snare and hi-hats.

    :ivar levels: What is left of the last hit of each, 0.0 to 1.0.
    """

    def __init__(self) -> None:
        """Initialize the hits."""
        self.reset()

    @property
    def has_hats(self) -> bool:
        """Return whether the hi-hats are loud enough for a spark."""
        return self.levels[_HATS] >= _SPARK_THRESHOLD

    def reset(self) -> None:
        """Forget all hits."""
        self.levels = [0.0] * len(_BANDS)
        self._fast = [0.0] * len(_BANDS)
        self._slow = [0.0] * len(_BANDS)

    def fade(self, elapsed_us: int) -> None:
        """
        Let the hits fade.

        :param elapsed_us: The time since the last frame.
        """
        left = math.exp(-elapsed_us / _FADE_US)
        self.levels = [level * left for level in self.levels]

    def update(self, spectrum: Sequence[float]) -> float:
        """
        Take in a new spectrum.

        :param spectrum: The smoothed bands.
        :return: The strength of a kick or snare in it.
        """
        strongest = 0.0
        for index, bins in enumerate(_BANDS):
            band = spectrum[bins]
            energy = sum(band) / len(band) if band else 0.0
            self._fast[index] += (energy - self._fast[index]) * _FAST_STEP
            self._slow[index] += (energy - self._slow[index]) * _SLOW_STEP
            hit = max(0.0, self._fast[index] - self._slow[index]) * _SCALE
            if index != _HATS:
                strongest = max(strongest, hit)
            self.levels[index] = max(self.levels[index], min(1.0, hit))
        return strongest


class Sparks:
    """
    Lights random lights for a moment.

    :ivar levels: What is left of the last spark of each light, 0.0 to 1.0.
    :ivar colors: The palette place of that spark.
    """

    def __init__(self, count: int, rng: random.Random) -> None:
        """
        Initialize the sparks.

        :param count: Number of lights.
        :param rng: Random source.
        """
        self._count = count
        self._rng = rng
        self.reset()

    def reset(self) -> None:
        """Put out all sparks."""
        self.levels = [0.0] * self._count
        self.colors = [0] * self._count
        self._last_us = -_SPARK_GAP_US

    def fade(self, elapsed_us: int) -> None:
        """
        Let the sparks fade.

        :param elapsed_us: The time since the last frame.
        """
        left = math.exp(-elapsed_us / _SPARK_FADE_US)
        self.levels = [level * left for level in self.levels]

    def light(self, now_us: int) -> None:
        """
        Light one random light, unless another spark was only just lit.

        :param now_us: The moment.
        """
        if now_us - self._last_us < _SPARK_GAP_US:
            return
        self._last_us = now_us
        index = self._rng.randrange(self._count)
        self.levels[index] = 1.0
        self.colors[index] = self._rng.randrange(1 << 16)
