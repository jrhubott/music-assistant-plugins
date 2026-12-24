"""The white of Party Auto: hits on the beat grid, rings, strobes and swells."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

from ..rgb import RGB, lerp, scale, smoothstep
from .limiter import MAX_FLASHES, WINDOW_US, FlashLimiter
from .looks import ring
from .scene import Scene
from .sections import BAR_BEATS, LOUD, Section, SectionTracker, has_encore

PHRASE_BARS: Final[int] = 8

# White hits hold long enough for a lamp to reach full power, then cut.
_HOLD_US: Final[int] = 100_000
_CUT_US: Final[float] = 40_000.0
# With dark gaps the room ducks right before a hit, so the white comes out of the dark.
_DUCK_US: Final[int] = 130_000
_DUCK_LEVEL: Final[float] = 0.3
# per white amount: bars between double taps, and the first bar of a phrase with a backbeat
_DOUBLE_TAP_BARS: Final[tuple[int, ...]] = (16, 8, 4, 2)
_PEAK_BACKBEAT_FROM: Final[tuple[int, ...]] = (6, 4, 0, 0)
_GROOVE_BACKBEAT_FROM: Final[tuple[int, ...]] = (8, 7, 6, 0)
_RING_EVERY_BARS: Final[int] = 4
_RING_BEATS: Final[float] = 0.8
_BUILD_ROLL_BEATS: Final[int] = 4
# Sections below this part of the song's loudest one get less white.
_SMALL_SECTION: Final[float] = 0.85
_SMALL_DROP: Final[float] = 0.5

SLAM_MAX_US: Final[int] = 300_000
# Three periods must outlast a second plus the timing error of a frame.
_STROBE_PERIOD_US: Final[int] = 360_000
_STROBE_ON_US: Final[int] = 120_000
# Without the limit the strobe splits the beat down to what lamps can still follow.
_FAST_STROBE_MIN_US: Final[int] = 110_000
_STROBE_GAP_LEVEL: Final[float] = 0.12
_ENCORE_BEAT: Final[int] = 16
_ENCORE_BEATS: Final[int] = 2
# White of a soft song's biggest drop: slowly up, then slowly back to the color.
_SWELL_LEVEL: Final[float] = 0.8
_SWELL_RISE_BEATS: Final[float] = 2.0
_SWELL_FALL_BEATS: Final[float] = 6.0

_ACCENT_MIN: Final[float] = 0.45
_ACCENT_RATIO: Final[float] = 1.5
_ACCENT_STEP: Final[float] = 0.15
_ACCENT_GAP_US: Final[int] = 700_000
_ACCENT_CLEAR_US: Final[int] = 340_000


class WhiteHits:
    """Decides where white goes, and lays it over the looks."""

    def __init__(
        self, scene: Scene, tracker: SectionTracker, limiters: Sequence[FlashLimiter]
    ) -> None:
        """
        Initialize the hits.

        :param scene: The room and the music.
        :param tracker: The place in the song.
        :param limiters: The flash limiter of each light.
        """
        self._scene = scene
        self._tracker = tracker
        self._limiters = limiters
        self._accent_average = 0.0
        self._accent_us: int | None = None
        self._accent_armed = True

    def hear(self, strength: float) -> None:
        """
        Fire a hit on a kick or snare that is much harder than the ones before.

        :param strength: The strength of the kick or snare now.
        """
        if strength < _ACCENT_MIN / 2:
            self._accent_armed = True
        if not self._accent_armed or strength < _ACCENT_MIN:
            return
        self._accent_armed = False
        average = self._accent_average
        self._accent_average += (strength - average) * _ACCENT_STEP if average else strength
        if average and strength >= average * _ACCENT_RATIO and self._has_room_for_accent():
            self._accent_us = self._scene.now_us

    def lay_over(self, colors: list[RGB]) -> list[RGB]:
        """
        Return a look with the white of this moment.

        :param colors: The colors of the look.
        """
        scene, grid = self._scene, self._scene.grid
        if not scene.show.white:
            return colors
        strobe = self.phrase_strobe()
        if strobe is not None:
            return self.strobe_colors(colors, lit=strobe)
        if not grid.has_beat:
            return colors
        elapsed = scene.now_us - grid.beat_us
        hits = self._beat_hits(grid.bar, grid.bar_beat)
        white = max((_punch(elapsed - hit * grid.interval_us) for hit in hits), default=0.0)
        if self._accent_us is not None:
            white = max(white, _punch(scene.now_us - self._accent_us))
        ducks = "dark_gaps" in scene.show.effects
        if white <= 0.0 and ducks and self._hits_ahead(_DUCK_US) > 0:
            colors = [scale(color, _DUCK_LEVEL) for color in colors]
        waves = [0.0] * scene.room.count
        if self._is_ring_beat(grid.bar, grid.bar_beat):
            front = elapsed / (grid.interval_us * _RING_BEATS)
            waves = [ring(place, front) for place in scene.room.radial]
        return [
            lerp(color, scene.settings.white, max(white, wave))
            for color, wave in zip(colors, waves, strict=True)
        ]

    def reserved(self) -> int:
        """Return how many flashes the colors must leave free, 0 while white plays."""
        if not self._scene.show.white or self._is_white_now():
            return 0
        return self._hits_ahead(WINDOW_US)

    def swell(self) -> float:
        """Return the white of the one swell a soft song can get, 0.0 outside it."""
        if not self._scene.show.swell or not self._tracker.drop.is_biggest:
            return 0.0
        beats = self._drop_beats()
        if beats < _SWELL_RISE_BEATS:
            part = beats / _SWELL_RISE_BEATS
        else:
            part = 1.0 - (beats - _SWELL_RISE_BEATS) / _SWELL_FALL_BEATS
        return _SWELL_LEVEL * smoothstep(max(0.0, min(1.0, part)))

    def drop_strobe(self) -> bool | None:
        """Return whether the strobe of the running drop is lit, or None when it is over."""
        beats = self._drop_beats()
        elapsed_us = self._scene.now_us - self._tracker.drop.at_us
        if beats < self._drop_strobe_beats():
            return self._strobe_lit(elapsed_us)
        encore = has_encore(self._scene, self._tracker.drop)
        if encore and 0 <= beats - _ENCORE_BEAT < _ENCORE_BEATS:
            return self._strobe_lit(elapsed_us - _ENCORE_BEAT * self._scene.grid.interval_us)
        return None

    def phrase_strobe(self) -> bool | None:
        """Return whether the strobe that closes a peak phrase is lit, or None outside it."""
        scene, grid = self._scene, self._scene.grid
        if (
            scene.show.strobes != "peaks"
            or self._tracker.section is not Section.PEAK
            or grid.bar_beat < 2
            or self._phrase_bar(grid.bar) != PHRASE_BARS - 1
            or self._tracker.holds_back(scene.now_us)
        ):
            return None
        return self._strobe_lit(
            scene.now_us - grid.beat_us + (grid.bar_beat - 2) * grid.interval_us
        )

    def strobe_colors(self, colors: list[RGB], *, lit: bool) -> list[RGB]:
        """
        Return the room in white, or nearly dark between two flashes.

        :param colors: The colors of the look.
        :param lit: Whether the strobe is lit.
        """
        if lit:
            return [self._scene.settings.white] * self._scene.room.count
        return [scale(color, _STROBE_GAP_LEVEL) for color in colors]

    def _beat_hits(self, bar: int, bar_beat: int) -> tuple[float, ...]:
        """Return where white hits land inside a beat, as parts of that beat."""
        section, show = self._tracker.section, self._scene.show
        if section is Section.BUILD:
            return self._build_hits(bar_beat)
        if section is Section.CALM and not show.restrained:
            return self._double_tap(bar, bar_beat, 2 * _DOUBLE_TAP_BARS[1])
        if section not in LOUD:
            return ()
        amount = self._amount()
        groove = section is Section.GROOVE
        # the beat after a double tap rests, a third hit in a row would be a strobe
        every_bars = _DOUBLE_TAP_BARS[amount] * (2 if groove else 1)
        if bar_beat < 2 and (hits := self._double_tap(bar, 0, every_bars)):
            return hits if bar_beat == 0 else ()
        first_bar = (_GROOVE_BACKBEAT_FROM if groove else _PEAK_BACKBEAT_FROM)[amount]
        backbeat = "backbeat" in show.effects and bar_beat in (1, 3)
        return (0.0,) if backbeat and self._phrase_bar(bar) >= first_bar else ()

    def _double_tap(self, bar: int, bar_beat: int, every_bars: int) -> tuple[float, ...]:
        """Return two hits half a beat apart on the first beat of every so many bars."""
        if "double_tap" not in self._scene.show.effects or bar_beat:
            return ()
        return () if (bar - self._tracker.bar_origin) % every_bars else (0.0, 0.5)

    def _build_hits(self, bar_beat: int) -> tuple[float, ...]:
        """Return the hits of a build: every bar, then every two beats, then every beat."""
        show, grid, drop = self._scene.show, self._scene.grid, self._tracker.coming
        if "white_build" not in show.effects or drop is None:
            return ()
        left = (drop.at_us - grid.beat_us) / grid.interval_us
        if left <= _BUILD_ROLL_BEATS + show.blackout_beats:
            return (0.0,)
        every = 2 if self._tracker.build_progress(grid.beat_us) >= 0.5 else 4
        return () if bar_beat % every else (0.0,)

    def _is_ring_beat(self, bar: int, bar_beat: int) -> bool:
        """Return whether a white ring bursts from the center of the room on this beat."""
        return (
            "white_ring" in self._scene.show.effects
            and self._tracker.section in LOUD
            and bar_beat == 0
            and (bar - self._tracker.bar_origin) % _RING_EVERY_BARS == _RING_EVERY_BARS // 2
            and not self._beat_hits(bar, bar_beat)
        )

    def _amount(self) -> int:
        """Return the white amount, one step lower in the smaller sections of the song."""
        show = self._scene.show
        level = self._tracker.song_level(self._scene.grid.beat_us)
        if level is None or not show.restrained or self._tracker.section is Section.DROP:
            return show.amount
        return max(0, show.amount - 1) if level < _SMALL_SECTION else show.amount

    def _is_white_now(self) -> bool:
        """Return whether a white hit or strobe plays, which goes before the colors."""
        scene, grid = self._scene, self._scene.grid
        if self._tracker.section is Section.DROP and (
            scene.now_us - self._tracker.drop.at_us < SLAM_MAX_US
            or self.drop_strobe() is not None
            or self.swell() > 0.0
        ):
            return True
        if self.phrase_strobe() is not None:
            return True
        if self._accent_us is not None and scene.now_us - self._accent_us < _HOLD_US:
            return True
        elapsed = scene.now_us - grid.beat_us
        if self._is_ring_beat(grid.bar, grid.bar_beat):
            return elapsed < grid.interval_us * _RING_BEATS
        return any(
            0 <= elapsed - hit * grid.interval_us < _HOLD_US
            for hit in self._beat_hits(grid.bar, grid.bar_beat)
        )

    def _hits_ahead(self, window_us: int) -> int:
        """Return how many white flashes are planned right after now."""
        scene, grid, drop = self._scene, self._scene.grid, self._tracker.coming
        now_us = scene.now_us
        if drop is not None and drop.at_us - now_us <= window_us:
            return MAX_FLASHES if scene.show.strobes != "off" else 1
        if not grid.has_beat or not scene.show.effects:
            return 0
        count = 0
        step = 0
        while (start := grid.beat_us + step * grid.interval_us) <= now_us + window_us:
            bars, bar_beat = divmod(grid.bar_beat + step, BAR_BEATS)
            hits = self._beat_hits(grid.bar + bars, bar_beat)
            count += sum(
                now_us < start + hit * grid.interval_us <= now_us + window_us for hit in hits
            )
            if now_us < start and self._is_ring_beat(grid.bar + bars, bar_beat):
                count += 1
            step += 1
        return min(count, MAX_FLASHES)

    def _has_room_for_accent(self) -> bool:
        """Return whether an extra hit fits in now."""
        scene = self._scene
        now_us = scene.now_us
        if (
            "kick_hits" not in scene.show.effects
            or self._tracker.section not in LOUD
            or (self._accent_us is not None and now_us - self._accent_us < _ACCENT_GAP_US)
            or self._hits_ahead(_ACCENT_CLEAR_US)
            or self._tracker.holds_back(now_us)
        ):
            return False
        if not scene.settings.show.flash_limit:
            return True
        reserved = self._hits_ahead(WINDOW_US)
        return all(limiter.spare(now_us) > reserved for limiter in self._limiters)

    def _phrase_bar(self, bar: int) -> int:
        """Return the place of a bar in its phrase."""
        return (bar - self._tracker.bar_origin) % PHRASE_BARS

    def _drop_beats(self) -> float:
        """Return the beats since the running drop landed."""
        elapsed_us = self._scene.now_us - self._tracker.drop.at_us
        return elapsed_us / self._scene.grid.interval_us

    def _drop_strobe_beats(self) -> int:
        """Return how many beats a drop strobes: none, or more the bigger the drop is."""
        show, drop = self._scene.show, self._tracker.drop
        if show.strobes == "off" or (show.strobes == "big_drops" and not drop.is_big):
            return 0
        return 2 if show.restrained and drop.impact < _SMALL_DROP else 4

    def _strobe_lit(self, elapsed_us: int) -> bool:
        """Return whether a strobe that started this long ago is lit."""
        if self._scene.settings.show.flash_limit:
            return elapsed_us % _STROBE_PERIOD_US < _STROBE_ON_US
        period = float(self._scene.grid.interval_us)
        while period / 2 >= _FAST_STROBE_MIN_US:
            period /= 2
        return elapsed_us % period < period / 2


def _punch(elapsed_us: float) -> float:
    """Return a white hit that holds full power, then cuts."""
    if elapsed_us < 0:
        return 0.0
    if elapsed_us < _HOLD_US:
        return 1.0
    level = math.exp(-(elapsed_us - _HOLD_US) / _CUT_US)
    return level if level > 0.02 else 0.0
