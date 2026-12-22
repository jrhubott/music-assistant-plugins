"""The looks: ways to spread a palette over the room. They keep no state of their own."""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from typing import ClassVar, Final

from ..rgb import RGB, fade, lerp, pick, scale, smoothstep
from .scene import Scene

# Lights stay faintly lit, so that a dark room never goes fully black during a look.
FLOOR: Final[float] = 0.06
# Swaps of the whole room stay at or below three per second.
_MIN_SWAP_US: Final[int] = 334_000
# The second tone when a song has a single color.
_SINGLE_COLOR_SHADE: Final[float] = 0.25
_SOFT_WHITE: Final[RGB] = (0.85, 0.85, 0.85)

_HOP_BEATS: Final[int] = 8
_HOP_FADE_PART: Final[float] = 0.7
_HOP_PULSE: Final[float] = 0.3
_SWEEP_S: Final[float] = 6.0


class Look(ABC):
    """One way to light the room."""

    # Outputs publish it, so keep it the same.
    name: ClassVar[str]

    @abstractmethod
    def render(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """
        Return the color of each light.

        :param scene: The room and the music.
        :param palette: The colors to use, at least one.
        """


class Chase(Look):
    """Bounces a lit head across the room."""

    name: ClassVar[str] = "chase"

    def render(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Step twice per beat, or once when the beats are fast."""
        return self.run(scene, palette, 2 if scene.grid.interval_us >= 400_000 else 1)

    def run(self, scene: Scene, palette: list[RGB], steps: int) -> list[RGB]:
        """
        Return the color of each light at a given speed.

        :param scene: The room and the music.
        :param palette: The colors to use.
        :param steps: Steps per beat.
        """
        grid, count = scene.grid, scene.room.count
        color = pick(palette, grid.bar)
        if count == 1:
            return [scale(color, FLOOR + (1.0 - FLOOR) * scene.hit(220_000.0))]
        step = grid.beat_index * steps + int(scene.phase * steps)
        elapsed = (scene.phase * grid.interval_us) % (grid.interval_us / steps)
        pulse = 0.7 + 0.3 * math.exp(-elapsed / 120_000.0)
        period = 2 * (count - 1)
        position = step % period
        head = position if position < count else period - position
        return [
            scale(color, max(FLOOR, pulse * math.exp(-abs(rank - head) / 0.7)))
            for rank in scene.room.ranks
        ]


class Shockwave(Look):
    """Sends a ring of light from the center outward on each beat."""

    name: ClassVar[str] = "shockwave"

    def render(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Return the ring over a dim second color."""
        grid = scene.grid
        color = pick(palette, grid.beat_index)
        base = scale(pick(palette, grid.beat_index + 1), 0.1)
        if not grid.has_beat:
            return [base] * scene.room.count
        travel_us = max(150_000.0, min(450_000.0, grid.interval_us * 0.6))
        front = (scene.now_us - grid.beat_us) / travel_us
        return [lerp(base, color, ring(place, front)) for place in scene.room.radial]


class ColorSlam(Look):
    """Holds one bold color per bar, punching on the beats."""

    name: ClassVar[str] = "color_slam"

    def render(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Return the color of the bar for all lights."""
        punch = 0.45 if scene.grid.bar_beat == 0 else 0.25
        level = 0.55 + punch * scene.hit(220_000.0)
        return [scale(pick(palette, scene.grid.bar), level)] * scene.room.count


class TwoTone(Look):
    """Swaps two contrasting colors between alternating lights."""

    name: ClassVar[str] = "two_tone"

    def render(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Return the two colors of the bar."""
        first = pick(palette, scene.grid.bar)
        second = pick(palette, scene.grid.bar + max(1, len(palette) // 2))
        if len(palette) == 1:
            second = scale(first, _SINGLE_COLOR_SHADE)
        swap = _swaps(scene)
        level = 0.7 + 0.3 * scene.hit(180_000.0)
        return [
            scale(first if (rank + swap) % 2 == 0 else second, level) for rank in scene.room.ranks
        ]


class RhythmSection(Look):
    """Gives kick, snare and hi-hats their own group of lights."""

    name: ClassVar[str] = "rhythm_section"

    def render(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Return each group at the level of its instrument."""
        levels = scene.bands.levels
        if scene.room.count == 1:
            band = 1 if levels[1] > levels[0] else 0
            return [scale(pick(palette, band), max(FLOOR, levels[band]))]
        groups = min(3, scene.room.count)
        return [
            scale(pick(palette, rank % groups), max(FLOOR, levels[rank % groups]))
            for rank in scene.room.ranks
        ]


class Confetti(Look):
    """Sparkles random lights on hi-hats over a dim base color."""

    name: ClassVar[str] = "confetti"

    def render(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Return the sparks over the color of the bar."""
        base = scale(pick(palette, scene.grid.bar), 0.18)
        sparks = scene.sparks
        return [
            lerp(base, pick(palette, color), level)
            for level, color in zip(sparks.levels, sparks.colors, strict=True)
        ]


class WarmUp(Look):
    """Drifts soft colors slowly, with no flashing."""

    name: ClassVar[str] = "warm_up"

    def render(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Return the colors at this point of the drift."""
        seconds = scene.now_us / 1_000_000.0
        breath = 0.48 + 0.07 * math.sin(seconds * math.tau / 8.0)
        colors = []
        for rank in scene.room.ranks:
            position = seconds / 12.0 + rank / scene.room.count
            low = math.floor(position)
            color = lerp(pick(palette, low), pick(palette, low + 1), position - low)
            colors.append(scale(lerp(color, _SOFT_WHITE, 0.25), breath))
        return colors


class ColorHop(Look):
    """Gives each light its own color, fading to the next one every few beats, with a pulse."""

    name: ClassVar[str] = "color_hop"

    def render(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Return the colors at this point of the hop."""
        step, beats = divmod(max(scene.grid.beat_index, 0), _HOP_BEATS)
        progress = (beats + scene.phase) / _HOP_BEATS
        faded = max(0.0, progress - (1.0 - _HOP_FADE_PART)) / _HOP_FADE_PART
        blend = smoothstep(min(1.0, faded))
        level = 1.0 - _HOP_PULSE + _HOP_PULSE * scene.hit(120_000.0)
        return [
            scale(fade(pick(palette, step + rank), pick(palette, step + rank + 1), blend), level)
            for rank in scene.room.ranks
        ]


class HardCut(Look):
    """Snaps the whole room between one color and near darkness, without fades."""

    name: ClassVar[str] = "hard_cut"

    def render(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Return the color of the bar, lit for the first half of a beat."""
        beat = max(scene.grid.beat_index, 0)
        lit = beat % _beats_per_swap(scene) == 0 and scene.phase < 0.5
        color = pick(palette, scene.grid.bar)
        return [color if lit else scale(color, FLOOR)] * scene.room.count


class WhiteSwap(Look):
    """Swaps white and a deep color between alternating lights."""

    name: ClassVar[str] = "white_swap"

    def render(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Return white and the color of the bar."""
        swap = _swaps(scene)
        color = scale(pick(palette, scene.grid.bar), 0.5)
        white = scene.settings.white
        return [white if (rank + swap) % 2 == 0 else color for rank in scene.room.ranks]


class Breakdown(Look):
    """Keeps the room dark, with one slow accent of color moving through it."""

    name: ClassVar[str] = "breakdown"

    def render(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Return the accent; songs held to a few colors use their lead color."""
        color = pick(palette, 0 if scene.show.colors else scene.grid.bar)
        floor = scene.settings.levels.breakdown
        seconds = scene.now_us / 1_000_000.0
        sweep = 0.5 + 0.5 * math.sin(seconds * math.tau / _SWEEP_S)
        if scene.room.count == 1:
            return [scale(color, floor + (0.5 - floor) * sweep)]
        head = sweep * (scene.room.count - 1)
        return [
            scale(color, max(floor, 0.55 * math.exp(-(((rank - head) / 1.2) ** 2))))
            for rank in scene.room.ranks
        ]


def ring(place: float, front: float) -> float:
    """
    Return the brightness of a ring of light at a place.

    :param place: Distance of the light from the center, 0.0 to 1.0.
    :param front: Distance the ring has come.
    """
    return math.exp(-(((place - front) / 0.3) ** 2))


def _beats_per_swap(scene: Scene) -> int:
    """Return the beats between two swaps, more than one when the beats are fast."""
    return math.ceil(_MIN_SWAP_US / scene.grid.interval_us)


def _swaps(scene: Scene) -> int:
    """Return how many swaps there were."""
    return max(scene.grid.beat_index, 0) // _beats_per_swap(scene)
