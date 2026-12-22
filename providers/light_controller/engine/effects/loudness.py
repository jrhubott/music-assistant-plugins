"""An effect that breathes with the loudness."""

from __future__ import annotations

from collections.abc import Sequence

from ..audio.state import MusicState
from ..color import Color
from ..light import Light
from .base import Effect

_COLOR_NAMES = ("primary", "accent", "on_dark", "background_light")
# Darker cover colors have no hue to speak of once they are shown at full brightness.
_MIN_PEAK = 0.05
_DEFAULT_COLORS = (Color(1.0, 0.72, 0.42), Color(0.55, 0.7, 1.0))


class LoudnessEffect(Effect):
    """Shows the cover colors, as bright as the music is loud."""

    def __init__(self, *, floor: float = 0.1) -> None:
        """
        Initialize the effect.

        :param floor: Brightness during silence, 0.0 to 1.0.
        """
        self._floor = floor

    def render(self, state: MusicState, lights: Sequence[Light]) -> Sequence[Color]:
        """Return the cover colors, spread over the lights."""
        named = state.palette.colors
        colors = [
            named[name].at_full()
            for name in _COLOR_NAMES
            if name in named and named[name].peak >= _MIN_PEAK
        ] or _DEFAULT_COLORS
        brightness = self._floor + (1.0 - self._floor) * state.loudness.fast
        return [colors[index % len(colors)].scaled(brightness) for index in range(len(lights))]
