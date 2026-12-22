"""The frequency bands, smoothed and grouped into bass, mid and treble."""

from __future__ import annotations

import math
from collections.abc import Sequence

from ..events import SpectrumEvent
from ..smoothing import Smoother, Stopwatch
from ..stage import AnalysisStage
from ..state import SpectrumState

_RISE_S = 0.02
_FALL_S = 0.12
_BASS_BELOW_HZ = 300.0
_TREBLE_FROM_HZ = 4000.0


def mel_band_centers(count: int, low_hz: float, high_hz: float) -> tuple[float, ...]:
    """
    Return the center frequency of each band of a mel spectrum.

    :param count: Number of bands.
    :param low_hz: Lower edge of the first band.
    :param high_hz: Upper edge of the last band.
    """
    low, high = (2595.0 * math.log10(1.0 + hz / 700.0) for hz in (low_hz, high_hz))
    width = (high - low) / count
    return tuple(
        700.0 * (10.0 ** ((low + (index + 0.5) * width) / 2595.0) - 1.0) for index in range(count)
    )


class Spectrum(AnalysisStage[SpectrumEvent, SpectrumState]):
    """Follows the frequency bands."""

    event_type = SpectrumEvent

    def __init__(self, band_centers_hz: Sequence[float]) -> None:
        """
        Initialize the stage.

        :param band_centers_hz: The center frequency of each band the source sends.
        """
        self._watch = Stopwatch()
        self._bands = [Smoother(_RISE_S, _FALL_S) for _ in band_centers_hz]
        self._bass = [i for i, hz in enumerate(band_centers_hz) if hz < _BASS_BELOW_HZ]
        self._mid = [
            i for i, hz in enumerate(band_centers_hz) if _BASS_BELOW_HZ <= hz < _TREBLE_FROM_HZ
        ]
        self._treble = [i for i, hz in enumerate(band_centers_hz) if hz >= _TREBLE_FROM_HZ]

    def consume(self, event: SpectrumEvent) -> None:
        """
        Take in a spectrum.

        :raises ValueError: When it has another number of bands than the stage was made for.
        """
        elapsed_s = self._watch.lap(event.timestamp_us)
        for smoother, level in zip(self._bands, event.bands, strict=True):
            smoother.update(level, elapsed_s)

    def snapshot(self, now_us: int) -> SpectrumState:
        """Return the bands."""
        return SpectrumState(
            bands=tuple(smoother.value for smoother in self._bands),
            bass=self._average(self._bass),
            mid=self._average(self._mid),
            treble=self._average(self._treble),
        )

    def reset(self) -> None:
        """Forget all spectra."""
        self._watch.reset()
        for smoother in self._bands:
            smoother.reset()

    def _average(self, indexes: list[int]) -> float:
        """Return the average level of some bands, 0.0 for none."""
        if not indexes:
            return 0.0
        return sum(self._bands[index].value for index in indexes) / len(indexes)
