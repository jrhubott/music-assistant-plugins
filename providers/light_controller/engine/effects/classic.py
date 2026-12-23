"""The calmer modes of the Hue plugin: cover colors or vivid ones that move with the beat."""

from __future__ import annotations

import random
from abc import abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from ..audio.events import OnsetEvent
from ..audio.state import BeatState, MusicState
from ..color import Color
from ..light import Light
from .base import Effect
from .palettes import cycling_palette
from .rgb import RGB, lerp, pick, scale, smoothstep, to_color
from .room import Room
from .spectrum import SmoothSpectrum
from .track_colors import TrackColors

DEFAULT_CEILING: Final[float] = 0.85

# The beat pulse lasts this part of a beat before and after it.
_PULSE_PART: Final[float] = 0.08

_ONSET_FADE_US: Final[int] = 250_000
_ONSET_BOOST: Final[float] = 0.3
_ONSET_MIN: Final[float] = 0.25

# Each light follows some of the lowest bands; the highest ones only hiss.
_FOLLOWED_BANDS: Final[int] = 11
_BAND_RISE: Final[float] = 0.75
_BAND_FALL: Final[float] = 0.10
_BASELINE_STEP: Final[float] = 0.013
_MIN_LEVEL: Final[float] = 0.3

_BASS_BANDS: Final[int] = 2
_BASS_BASELINE_STEP: Final[float] = 0.005
_BASS_SCALE: Final[float] = 10.0
_SATURATION_MIN: Final[float] = 0.5
_SATURATION_MAX: Final[float] = 0.85
_SATURATION_RISE: Final[float] = 0.8
_SATURATION_FALL: Final[float] = 0.08

# Without beats, the part of the way to the next color covered per frame.
_HOP_EASE: Final[float] = 0.1


@dataclass(frozen=True, slots=True)
class Motion:
    """
    How a classic mode moves.

    :param palette_step: Palette places per beat.
    :param level_low: Brightness of a light whose bands are steady.
    :param level_high: Brightness on a hit in its bands.
    :param hit_scale: How strongly hits in the bands count.
    :param pulse: Brightness on a beat, 1.0 for no pulse.
    :param bar_pulse: The same for the first beat of a bar.
    :param fade_part: The part of a step spent fading to the next color.
    :param spread: Palette places between the first and the last light.
    :param drift: Palette places per second, whatever the beat.
    :param onset_boost: How much a sudden hit brightens all lights, 0.0 to 1.0.
    """

    palette_step: float
    level_low: float
    level_high: float
    hit_scale: float = 8.0
    pulse: float = 1.0
    bar_pulse: float = 1.0
    fade_part: float = 0.0
    spread: float = 1.0
    drift: float = 0.0
    onset_boost: float = 1.0

    @property
    def headroom(self) -> float:
        """Return the brightest pulse, for which the colors must leave room."""
        return max(1.0, self.pulse, self.bar_pulse)


SMOOTH: Final[Motion] = Motion(palette_step=0.125, level_low=0.60, level_high=0.85, drift=0.1)
AMBIENT: Final[Motion] = Motion(
    palette_step=0.125,
    level_low=0.80,
    level_high=0.80,
    hit_scale=0.0,
    fade_part=0.1,
    spread=0.7,
    onset_boost=0.0,
)
FLASHING: Final[Motion] = Motion(
    palette_step=0.25,
    level_low=0.45,
    level_high=0.80,
    hit_scale=2.0,
    pulse=1.8,
    bar_pulse=2.2,
    spread=0.7,
    drift=0.05,
)
ENERGETIC: Final[Motion] = Motion(
    palette_step=0.5,
    level_low=0.30,
    level_high=1.00,
    pulse=1.2,
    bar_pulse=1.2,
    fade_part=0.2,
    drift=0.15,
)
VIVID_HOP: Final[Motion] = Motion(
    palette_step=1.0,
    level_low=0.55,
    level_high=1.00,
    hit_scale=4.0,
    pulse=1.2,
    bar_pulse=1.45,
    fade_part=0.7,
)


class _BandHits:
    """Brightness of each light, from the hits in its own frequency bands."""

    def __init__(self, room: Room, motion: Motion) -> None:
        """Initialize the levels of the lights in a room."""
        self._room = room
        self._motion = motion
        self._fast = [0.0] * room.count
        self._baseline = [0.0] * room.count

    def move_to(self, room: Room) -> None:
        """Go on with the same lights in another layout."""
        self._room = room

    def levels(self, bands: Sequence[float]) -> list[float]:
        """Return the brightness of each light; the bands count once per call."""
        count = self._room.count
        if not bands:
            return [1.0] * count
        followed = bands if count == 1 else bands[:_FOLLOWED_BANDS]
        levels = [0.0] * count
        for place, index in enumerate(self._room.bottom_up):
            first = place * len(followed) // count
            last = max(first + 1, (place + 1) * len(followed) // count)
            own = followed[first:last]
            levels[index] = max(_MIN_LEVEL, self._level(index, sum(own) / len(own)))
        return levels

    def _level(self, index: int, energy: float) -> float:
        """Follow the energy of a light's bands and return its brightness."""
        motion = self._motion
        if motion.hit_scale <= 0.0:
            return motion.level_low
        step = _BAND_RISE if energy > self._fast[index] else _BAND_FALL
        self._fast[index] = step * energy + (1.0 - step) * self._fast[index]
        self._baseline[index] = (
            _BASELINE_STEP * energy + (1.0 - _BASELINE_STEP) * self._baseline[index]
        )
        hit = min(1.0, max(0.0, self._fast[index] - self._baseline[index]) * motion.hit_scale)
        return motion.level_low + (motion.level_high - motion.level_low) * hit


class _OnsetBoost:
    """Extra brightness right after a sudden hit, and a count of the hits."""

    def __init__(self) -> None:
        """Initialize the boost."""
        self.count = 0
        self._strength = 0.0
        self._since_us: int | None = None

    def update(self, state: MusicState) -> float:
        """Take in new hits and return what is left of the last strong one."""
        for event in state.heard(OnsetEvent):
            if event.strength < _ONSET_MIN:
                continue
            self.count += 1
            boost = event.strength * _ONSET_BOOST
            if self._since_us is None or boost >= self._strength:
                self._strength = boost
                self._since_us = event.timestamp_us
        if self._since_us is None:
            return 0.0
        elapsed = state.timestamp_us - self._since_us
        if elapsed >= _ONSET_FADE_US:
            self._since_us = None
            self._strength = 0.0
            return 0.0
        return self._strength * (1.0 - elapsed / _ONSET_FADE_US)

    def reset(self) -> None:
        """Forget all hits."""
        self.count = 0
        self._strength = 0.0
        self._since_us = None


class ClassicEffect(Effect):
    """What the classic modes share: brightness from the bands, the beat and sudden hits."""

    def __init__(
        self, motion: Motion, *, ceiling: float = DEFAULT_CEILING, seed: int | None = None
    ) -> None:
        """
        Initialize the effect.

        :param motion: How the mode moves.
        :param ceiling: The brightest part of every color, because some lamps show the wrong hue
            above it.
        :param seed: Makes the random colors repeatable.
        """
        self._motion = motion
        self._peak = ceiling / motion.headroom
        self._colors = TrackColors(random.Random(seed))  # noqa: S311
        self._spectrum = SmoothSpectrum()
        self._onsets = _OnsetBoost()
        self._schedule: int | None = None
        self._room: Room | None = None
        self._lights: Sequence[Light] = ()
        self._bands: _BandHits | None = None

    def render(self, state: MusicState, lights: Sequence[Light]) -> Sequence[Color]:
        """Return the colors of the mode at this moment."""
        if not lights:
            return []
        if self._room is None or self._bands is None:
            self._room = Room(lights)
            self._bands = _BandHits(self._room, self._motion)
        elif lights is not self._lights:
            self._room = Room(lights)
            self._bands.move_to(self._room)
        self._lights = lights
        if self._schedule not in (None, state.beat.schedule):
            self._colors.on_schedule_dropped()
            self._on_schedule_dropped()
        self._schedule = state.beat.schedule
        self._colors.update(state)
        for bands in self._spectrum.update(state):
            self._on_spectrum(bands)
        levels = self._bands.levels(self._spectrum.bands)
        boost = self._onsets.update(state) * self._motion.onset_boost
        if boost > 0.0:
            levels = [min(1.0, level + boost) for level in levels]
        pulse = self._pulse(state)
        colors = self._paint(state, self._room)
        return [
            to_color(scale(color, level * pulse))
            for color, level in zip(colors, levels, strict=True)
        ]

    def reset(self) -> None:
        """Forget the music before a seek."""
        self._colors.reset()
        self._spectrum.reset()
        self._onsets.reset()
        self._schedule = None
        self._on_schedule_dropped()

    @abstractmethod
    def _paint(self, state: MusicState, room: Room) -> list[RGB]:
        """Return the color of each light, before its brightness is applied."""

    def _on_spectrum(self, bands: Sequence[float]) -> None:
        """Take in the smoothed bands of a new spectrum."""

    def _on_schedule_dropped(self) -> None:
        """Get ready for another beat schedule."""

    def _pulse(self, state: MusicState) -> float:
        """Return the brightness for the nearest beat."""
        beat = state.beat
        if beat.beat_us is None or beat.next_us is None:
            return 1.0
        width_us = max(1, int((beat.next_us - beat.beat_us) * _PULSE_PART))
        strongest = 0.0
        for beat_us, is_downbeat in (
            (beat.beat_us, beat.is_downbeat),
            (beat.next_us, beat.next_is_downbeat),
        ):
            peak = self._motion.bar_pulse if is_downbeat else self._motion.pulse
            nearness = 1.0 - abs(state.timestamp_us - beat_us) / width_us
            strongest = max(strongest, (peak - 1.0) * nearness)
        return 1.0 + strongest


class CoverEffect(ClassicEffect):
    """Moves the cover colors through the room; bass hits make them more saturated."""

    def __init__(
        self, motion: Motion = SMOOTH, *, ceiling: float = DEFAULT_CEILING, seed: int | None = None
    ) -> None:
        """
        Initialize the effect.

        :param motion: How the mode moves.
        :param ceiling: The brightest part of every color.
        :param seed: Makes the random colors repeatable.
        """
        super().__init__(motion, ceiling=ceiling, seed=seed)
        self._saturation = _SATURATION_MIN
        self._bass_baseline = 0.0

    def _paint(self, state: MusicState, room: Room) -> list[RGB]:
        """Return the palette colors at each light's place."""
        palette = cycling_palette(self._colors.cover, self._peak)
        start = self._position(state.beat, state.timestamp_us, len(palette))
        start += self._motion.drift * (state.timestamp_us / 1_000_000.0)
        colors = []
        for place in room.gradient:
            position = (start + place * self._motion.spread) % len(palette)
            index = int(position)
            color = lerp(pick(palette, index), pick(palette, index + 1), position - index)
            grey = sum(color) / 3.0
            colors.append(lerp((grey, grey, grey), color, self._saturation))
        return colors

    def _on_spectrum(self, bands: Sequence[float]) -> None:
        """Follow the hits in the bass."""
        bass = bands[:_BASS_BANDS]
        energy = sum(bass) / len(bass)
        self._bass_baseline += (energy - self._bass_baseline) * _BASS_BASELINE_STEP
        hit = min(1.0, max(0.0, energy - self._bass_baseline) * _BASS_SCALE)
        target = _SATURATION_MIN + (_SATURATION_MAX - _SATURATION_MIN) * hit
        step = _SATURATION_RISE if target > self._saturation else _SATURATION_FALL
        self._saturation += (target - self._saturation) * step

    def _position(self, beat: BeatState, now_us: int, length: int) -> float:
        """Return the place in the palette: along the beats, or one step per hit without them."""
        step = self._motion.palette_step
        if beat.beat_us is None or beat.next_us is None:
            return self._onsets.count * step
        fade_part = self._motion.fade_part
        phase = (now_us - beat.beat_us) / (beat.next_us - beat.beat_us)
        faded = max(0.0, phase - (1.0 - fade_part)) / fade_part if fade_part else 0.0
        return (beat.index * step) % length + faded * step


class VividHopEffect(ClassicEffect):
    """Gives each light a vivid random color, and the next one every few beats."""

    def __init__(
        self,
        motion: Motion = VIVID_HOP,
        *,
        beats_per_color: int = 8,
        ceiling: float = DEFAULT_CEILING,
        seed: int | None = None,
    ) -> None:
        """
        Initialize the effect.

        :param motion: How the mode moves.
        :param beats_per_color: How many beats a color stays, its fade included.
        :param ceiling: The brightest part of every color.
        :param seed: Makes the random colors repeatable.
        """
        super().__init__(motion, ceiling=ceiling, seed=seed)
        self._beats_per_color = beats_per_color
        # place in the random colors while there are no beats
        self._position = 0.0

    def _paint(self, state: MusicState, room: Room) -> list[RGB]:
        """Return the random color of each light; neighbors are one step apart."""
        beat = state.beat
        reached = self._onsets.count * self._motion.palette_step / self._beats_per_color
        if beat.beat_us is None or beat.next_us is None:
            self._position += (reached - self._position) * _HOP_EASE
            position = self._position
        else:
            self._position = reached
            phase = (state.timestamp_us - beat.beat_us) / (beat.next_us - beat.beat_us)
            step, beats = divmod(beat.index, self._beats_per_color)
            position = step + self._fade((beats + phase) / self._beats_per_color)
        wheel = self._colors.vivid.wheel(self._peak)
        step = int(position)
        return [
            lerp(
                wheel[self._colors.vivid.index_at(step + light)],
                wheel[self._colors.vivid.index_at(step + light + 1)],
                position - step,
            )
            for light in range(room.count)
        ]

    def _on_schedule_dropped(self) -> None:
        """Go on from the hits so far, instead of racing to catch up with them."""
        self._position = self._onsets.count * self._motion.palette_step / self._beats_per_color

    def _fade(self, progress: float) -> float:
        """Return how far the next color has come in."""
        fade_part = self._motion.fade_part
        return smoothstep(max(0.0, progress - (1.0 - fade_part)) / fade_part)
