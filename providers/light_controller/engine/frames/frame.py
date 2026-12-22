"""What all outputs show at one moment."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final

from ..audio.state import MusicState
from ..color import Color

SILENCE: Final[MusicState] = MusicState(0)


@dataclass(frozen=True, slots=True)
class Frame:
    """
    One color per light, and the music they were made for.

    :param timestamp_us: When the lights should show it, on the clock of the audio source.
    :param colors: The colors, in the order of the zone's lights.
    :param music: The music, for outputs that share it. Only its parts: a frame can be shown late or
        skipped, so the events it `heard` and has `ahead` are not to be relied on.
    """

    timestamp_us: int
    colors: tuple[Color, ...]
    music: MusicState = field(default=SILENCE, compare=False)
