"""What all party modes share, and the modes that show a single look."""

from __future__ import annotations

import random
from abc import abstractmethod
from collections.abc import Sequence
from dataclasses import replace

from ...audio.state import MusicState
from ...color import Color
from ...light import Light
from ..base import Effect
from ..palettes import party_palette
from ..report import ShowReport
from ..rgb import RGB, to_color
from ..room import Room
from ..spectrum import SmoothSpectrum
from ..track_colors import TrackColors
from .limiter import FlashLimiter
from .looks import Look
from .scene import Scene
from .settings import PartySettings


class PartyEffect(Effect):
    """Follows beats, hits and tracks, and holds every light at the flash limit."""

    def __init__(self, settings: PartySettings | None = None, *, seed: int | None = None) -> None:
        """
        Initialize the effect.

        :param settings: What the user set.
        :param seed: Makes the random choices repeatable.
        """
        self._settings = settings or PartySettings()
        self._colors = TrackColors(random.Random(seed))  # noqa: S311
        self._spark_rng = random.Random(seed)  # noqa: S311
        self._spectrum = SmoothSpectrum()
        self._limiters: list[FlashLimiter] = []
        self._scene: Scene | None = None
        self._lights: Sequence[Light] = ()
        self._rendered_us: int | None = None
        self._schedule: int | None = None

    def render(self, state: MusicState, lights: Sequence[Light]) -> Sequence[Color]:
        """Return the colors of the mode at this moment."""
        if not lights:
            return []
        scene = self._scene or self._enter(lights)
        if lights is not self._lights:
            scene.room = Room(lights)
            self._lights = lights
        scene.now_us = state.timestamp_us
        if self._schedule not in (None, state.beat.schedule):
            self._colors.on_schedule_dropped()
            self._drop_schedule(scene)
        self._schedule = state.beat.schedule
        started_us = self._colors.update(state)
        if started_us is not None:
            self._on_track_started(started_us)
        self._listen(scene, state)
        colors = self._paint(scene, state)
        if self._settings.show.flash_limit:
            reserved = self._reserved_flashes()
            colors = [
                limiter.apply(scene.now_us, color, reserved)
                for limiter, color in zip(self._limiters, colors, strict=True)
            ]
        return [to_color(color) for color in colors]

    def reset(self) -> None:
        """Forget the music before a seek."""
        self._colors.reset()
        self._spectrum.reset()
        self._limiters[:] = [FlashLimiter() for _ in self._limiters]
        self._rendered_us = None
        self._schedule = None
        if self._scene is not None:
            self._scene.reset()

    @abstractmethod
    def _paint(self, scene: Scene, state: MusicState) -> list[RGB]:
        """Return the color of each light, before the flash limit."""

    def _enter(self, lights: Sequence[Light]) -> Scene:
        """Get to know the lights."""
        self._scene = Scene(Room(lights), self._settings, self._spark_rng)
        self._lights = lights
        self._limiters.extend(FlashLimiter() for _ in lights)
        return self._scene

    def _drop_schedule(self, scene: Scene) -> None:
        """Get ready for another beat schedule."""
        scene.grid.clear()

    def _on_track_started(self, start_us: int) -> None:
        """Take in that a track started which follows another one."""

    def _on_kick(self, strength: float) -> None:
        """Take in the strength of the kick or snare in a new spectrum."""

    def _reserved_flashes(self) -> int:
        """Return how many flashes to keep free for what is planned."""
        return 0

    def _listen(self, scene: Scene, state: MusicState) -> None:
        """Take in the beats and hits since the last frame."""
        if scene.grid.update(state):
            scene.sparks.light(scene.grid.beat_us)
        if self._rendered_us is not None:
            elapsed_us = max(0, scene.now_us - self._rendered_us)
            scene.bands.fade(elapsed_us)
            scene.sparks.fade(elapsed_us)
        self._rendered_us = scene.now_us
        if self._spectrum.update(state):
            self._on_kick(scene.bands.update(self._spectrum.bands))
            if scene.bands.has_hats:
                scene.sparks.light(scene.now_us)

    def _palette(self, *, vivid: bool = False) -> list[RGB]:
        """Return the colors of the track; vivid ones when its cover has no color."""
        peak = self._settings.ceiling
        cover = None if vivid else party_palette(self._colors.cover, peak)
        return cover or self._colors.vivid.shuffled(peak)


class LookEffect(PartyEffect):
    """Shows one look all the time."""

    def __init__(
        self, look: Look, settings: PartySettings | None = None, *, seed: int | None = None
    ) -> None:
        """
        Initialize the effect.

        :param look: The look.
        :param settings: What the user set.
        :param seed: Makes the random choices repeatable.
        """
        super().__init__(settings, seed=seed)
        self._look = look

    def report(self, show: ShowReport) -> ShowReport:
        """Add the look."""
        return replace(show, look=self._look.name)

    def _paint(self, scene: Scene, state: MusicState) -> list[RGB]:
        """Return the look in the colors of the track."""
        return self._look.render(scene, self._palette())
