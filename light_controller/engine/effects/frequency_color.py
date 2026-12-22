"""An effect that colors the lights by the strongest frequency."""

from __future__ import annotations

from collections.abc import Sequence

from ..audio.state import MusicState
from ..color import Color
from ..light import Light
from .base import Effect

# Red for the lowest frequencies up to violet for the highest.
_HIGHEST_HUE = 0.78


class FrequencyColorEffect(Effect):
    """Shows low notes red and high notes violet, as bright as the music is loud."""

    def __init__(self, *, floor: float = 0.1, spread: float = 0.12) -> None:
        """
        Initialize the effect.

        :param floor: Brightness during silence, 0.0 to 1.0.
        :param spread: How far the hue shifts from the left to the right of the room.
        """
        self._floor = floor
        self._spread = spread

    def render(self, state: MusicState, lights: Sequence[Light]) -> Sequence[Color]:
        """Return the color of the strongest frequency, shifted a little along the room."""
        hue = state.dominant_frequency.position * _HIGHEST_HUE
        brightness = self._floor + (1.0 - self._floor) * state.loudness.fast
        return [
            Color.from_hsv(hue + light.position[0] * self._spread / 2, 1.0, brightness)
            for light in lights
        ]
