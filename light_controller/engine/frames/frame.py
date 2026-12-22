"""The colors of all lights at one moment."""

from __future__ import annotations

from dataclasses import dataclass

from ..color import Color


@dataclass(frozen=True, slots=True)
class Frame:
    """
    One color per light.

    :param timestamp_us: When the lights should show it, on the clock of the audio source.
    :param colors: The colors, in the order of the zone's lights.
    """

    timestamp_us: int
    colors: tuple[Color, ...]
