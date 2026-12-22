"""What the parts of a party mode share while they make a frame."""

from __future__ import annotations

import random

from ..room import Room
from .grid import BeatGrid
from .hits import BandHits, Sparks
from .settings import PartySettings
from .show import resolve_show


class Scene:
    """
    The room, the settings and the music of the current frame.

    :ivar now_us: The moment to show.
    :ivar show: The effects that run for the current song.
    :ivar song_style: The style its analysis suggests, None while that is not known.
    """

    def __init__(self, room: Room, settings: PartySettings, rng: random.Random) -> None:
        """
        Initialize the scene.

        :param room: The lights.
        :param settings: What the user set.
        :param rng: Random source for the sparks.
        """
        self.room = room
        self.settings = settings
        self.now_us = 0
        self.grid = BeatGrid()
        self.bands = BandHits()
        self.sparks = Sparks(room.count, rng)
        self.set_song_style(None)

    @property
    def phase(self) -> float:
        """Return the place inside the current beat, from 0.0 to just below 1.0."""
        return self.grid.phase(self.now_us)

    def set_song_style(self, style: str | None) -> None:
        """
        Choose the effects for a song.

        :param style: The style its analysis suggests, None while that is not known.
        """
        self.song_style = style
        self.show = resolve_show(self.settings.show, style)

    def hit(self, decay_us: float) -> float:
        """
        Return a level that is 1.0 on the beat and then falls.

        :param decay_us: How fast it falls.
        """
        return self.grid.hit(self.now_us, decay_us)

    def reset(self) -> None:
        """Forget the music."""
        self.grid.reset()
        self.bands.reset()
        self.sparks.reset()
