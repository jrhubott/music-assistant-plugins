"""Party Auto: picks looks by the section of the song and lays white hits over them."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from typing import Final

from ...audio.state import MusicState
from ...light import Light
from ..report import AutoReport, ShowReport
from ..rgb import RGB, distance, lerp, pick, scale
from .base import PartyEffect
from .looks import (
    FLOOR,
    Breakdown,
    Chase,
    ColorHop,
    ColorSlam,
    Confetti,
    HardCut,
    Look,
    RhythmSection,
    Shockwave,
    TwoTone,
    WarmUp,
    WhiteSwap,
)
from .scene import Scene
from .sections import Section, SectionTracker
from .settings import PartySettings
from .show import PARTY_WHITE_AMOUNTS
from .whites import PHRASE_BARS, SLAM_MAX_US, WhiteHits

_CHASE: Final = Chase()
_SHOCKWAVE: Final = Shockwave()
_COLOR_SLAM: Final = ColorSlam()
_TWO_TONE: Final = TwoTone()
_RHYTHM_SECTION: Final = RhythmSection()
_CONFETTI: Final = Confetti()
_WARM_UP: Final = WarmUp()
_COLOR_HOP: Final = ColorHop()
_HARD_CUT: Final = HardCut()
_WHITE_SWAP: Final = WhiteSwap()
_BREAKDOWN: Final = Breakdown()
# These make their own dark, so their levels are left alone; vocals keep them away.
_HARDEST: Final[tuple[Look, ...]] = (_HARD_CUT, _WHITE_SWAP)

_LOOK_FADE_US: Final[int] = 500_000
_FULL_COLOR: Final[float] = 0.85
_DARK_PEAK: Final[float] = 0.2
_BLACKOUT_LEVEL: Final[float] = 0.01
_BLINDER_BARS: Final[int] = 16
_BLINDER_AMOUNT: Final[float] = 0.8
_BLINDER_FADE_US: Final[float] = 120_000.0

_ROLL_BEATS: Final[int] = 4
_ROLL_MIN_INTERVAL_US: Final[int] = 300_000
# The room holds the drop color this long, then eases into the shockwave.
_HOLD_BEATS: Final[float] = 8.0
_EASE_BEATS: Final[float] = 2.0
_SLAM_FADE_US: Final[float] = 180_000.0

# Part of a handoff that one light takes to change over.
_HANDOFF_SPREAD: Final[float] = 0.35


class PartyAutoEffect(PartyEffect):
    """A light show that follows the song."""

    def __init__(self, settings: PartySettings | None = None, *, seed: int | None = None) -> None:
        """
        Initialize the effect.

        :param settings: What the user set.
        :param seed: Makes the random choices repeatable.
        """
        super().__init__(settings, seed=seed)
        self._tracker: SectionTracker
        self._whites: WhiteHits
        self._forget_looks()

    def report(self, show: ShowReport) -> ShowReport:
        """Add what was decided for the song."""
        scene = self._scene
        if scene is None:
            return show
        if self._settings.show.style != "auto":
            chosen_by = "setting"
        else:
            chosen_by = "default" if scene.song_style is None else "song"
        running = scene.show
        auto = AutoReport(
            style=running.style,
            chosen_by=chosen_by,
            phase=self._tracker.section.value,
            effects=tuple(sorted(running.effects)),
            white_amount=PARTY_WHITE_AMOUNTS[running.amount] if running.white else "off",
            strobes=running.strobes,
            blackout_beats=running.blackout_beats,
            colors=running.colors,
        )
        return replace(show, look=self._look.name, auto=auto)

    def reset(self) -> None:
        """Forget the music before a seek."""
        super().reset()
        self._forget_looks()
        if self._scene is not None:
            self._tracker.reset()
            self._whites = WhiteHits(self._scene, self._tracker, self._limiters)

    def _forget_looks(self) -> None:
        """Start again from the calmest look."""
        self._look: Look = _WARM_UP
        self._previous_look: Look | None = None
        self._look_since_us = 0
        self._drop_color: RGB | None = None

    def _enter(self, lights: Sequence[Light]) -> Scene:
        """Get to know the lights."""
        scene = super()._enter(lights)
        self._tracker = SectionTracker(scene)
        self._whites = WhiteHits(scene, self._tracker, self._limiters)
        return scene

    def _drop_schedule(self, scene: Scene) -> None:
        """Get ready for another beat schedule."""
        super()._drop_schedule(scene)
        self._tracker.drop_schedule()
        self._drop_color = None

    def _on_track_started(self, start_us: int) -> None:
        """Open the song with a hit."""
        self._tracker.open_song(start_us)

    def _on_kick(self, strength: float) -> None:
        """Turn a hard kick or snare into a white hit."""
        self._whites.hear(strength)

    def _listen(self, scene: Scene, state: MusicState) -> None:
        """Take in the song, then its beats and hits."""
        self._tracker.follow_song(state)
        super()._listen(scene, state)

    def _reserved_flashes(self) -> int:
        """Return how many flashes the white hits ahead need."""
        return self._whites.reserved()

    def _paint(self, scene: Scene, state: MusicState) -> list[RGB]:
        """Return the show, blended into that of the next track while both are heard."""
        self._tracker.update(state)
        vivid = self._settings.vivid_colors
        colors = self._perform(scene, _few(self._palette(vivid=vivid), scene.show.colors))
        handoff = self._colors.handoff(scene.now_us, self._settings.ceiling, vivid=vivid)
        if handoff is None or not scene.show.handoff:
            return colors
        # a running drop holds a color of the old song, the new one picks its own
        drop_color, self._drop_color = self._drop_color, None
        incoming = self._perform(scene, _few(handoff.palette, scene.show.colors))
        self._drop_color = drop_color
        return _sweep(scene.room.ranks, colors, incoming, handoff.progress)

    def _perform(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Return what fits the section, in the given colors."""
        section = self._tracker.section
        if section is Section.BUILD:
            self._set_look(_CHASE, scene.now_us, fade=False)
            return self._whites.lay_over(self._build(scene, palette))
        if section is Section.DIP:
            self._set_look(_CHASE, scene.now_us, fade=False)
            level = _BLACKOUT_LEVEL if scene.show.blackout_beats else scene.settings.levels.dip
            return [scale(pick(palette, scene.grid.bar), level)] * scene.room.count
        if section is Section.DROP:
            self._set_look(_SHOCKWAVE, scene.now_us, fade=False)
            return self._drop(scene, palette)
        self._drop_color = None
        self._set_look(self._choose_look(scene), scene.now_us, fade=True)
        colors = self._look.render(scene, palette)
        elapsed_us = scene.now_us - self._look_since_us
        if self._previous_look is not None and elapsed_us < _LOOK_FADE_US:
            previous = self._previous_look.render(scene, palette)
            blend = elapsed_us / _LOOK_FADE_US
            colors = [lerp(old, new, blend) for old, new in zip(previous, colors, strict=True)]
        else:
            self._previous_look = None
        return self._whites.lay_over(self._set_levels(scene, colors))

    def _choose_look(self, scene: Scene) -> Look:
        """Return the look for a section, another one every few bars."""
        section, show = self._tracker.section, scene.show
        turn = max(scene.grid.bar - self._tracker.bar_origin, 0) // PHRASE_BARS
        turn += self._tracker.look_offset
        hop: tuple[Look, ...] = (_COLOR_HOP,) if self._settings.color_hop else ()
        if section is Section.PEAK:
            cut: tuple[Look, ...] = (_HARD_CUT,) if "hard_cut" in show.effects else ()
            swap: tuple[Look, ...] = (_WHITE_SWAP,) if "white_swap" in show.effects else ()
            looks = (*cut, _SHOCKWAVE, *swap, _CONFETTI, *hop)
            look = looks[turn % len(looks)]
            held_back = look in _HARDEST and self._tracker.holds_back(scene.grid.beat_us)
            return _SHOCKWAVE if held_back else look
        if section is Section.GROOVE:
            looks = (_COLOR_SLAM, _CHASE, _TWO_TONE, _RHYTHM_SECTION, *hop)
            return looks[turn % len(looks)]
        return _BREAKDOWN if section is Section.BREAKDOWN else _WARM_UP

    def _set_look(self, look: Look, now_us: int, *, fade: bool) -> None:
        """Switch to a look, blending over from the current one if asked."""
        if look is self._look:
            return
        self._previous_look = self._look if fade else None
        self._look = look
        self._look_since_us = now_us

    def _set_levels(self, scene: Scene, colors: list[RGB]) -> list[RGB]:
        """Return the look at the brightness of its section, with a blinder now and then."""
        section, grid, levels = self._tracker.section, scene.grid, scene.settings.levels
        if section is Section.BREAKDOWN:
            return colors
        if section is Section.CALM:
            return [scale(color, levels.calm) for color in colors]
        if self._look in _HARDEST:
            return colors
        dark_gaps = "dark_gaps" in scene.show.effects
        floor = min(_DARK_PEAK, levels.peak) if dark_gaps else levels.peak
        if section is Section.GROOVE:
            # every other phrase is a dark one
            phrase = max(grid.bar - self._tracker.bar_origin, 0) // PHRASE_BARS
            floor = levels.groove / 2 if phrase % 2 == 1 or dark_gaps else levels.groove
        lifted = [_lift(_gain(color, levels.gain), floor) for color in colors]
        show = scene.show
        has_blinder = show.white and not show.soft and "double_tap" not in show.effects
        if not has_blinder or grid.bar <= 0 or grid.bar % _BLINDER_BARS or grid.bar_beat:
            return lifted
        blinder = _BLINDER_AMOUNT * scene.hit(_BLINDER_FADE_US)
        return [lerp(color, scene.settings.white, blinder) for color in lifted]

    def _build(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Ramp a chase up toward the drop, rolling faster through the last bar."""
        progress = self._tracker.build_progress(scene.now_us)
        interval_us = scene.grid.interval_us
        low = scene.settings.levels.build
        if "white_build" in scene.show.effects:
            bleed = 0.8 * progress * progress
            palette = [lerp(color, scene.settings.white, bleed) for color in palette]
        drop = self._tracker.coming
        if drop is not None and drop.at_us - scene.now_us <= _ROLL_BEATS * interval_us:
            steps = 4 if interval_us >= _ROLL_MIN_INTERVAL_US else 2
            colors = _CHASE.run(scene, palette, steps)
        elif progress >= 0.5:
            colors = _CHASE.run(scene, palette, 2)
        else:
            colors = _CHASE.render(scene, palette)
        level = low + (1.0 - low) * progress
        floor = max(FLOOR, low * progress)
        return [_lift(scale(color, level), floor) for color in colors]

    def _drop(self, scene: Scene, palette: list[RGB]) -> list[RGB]:
        """Flash white, hold the room in a contrasting color, then ease into the shockwave."""
        if self._drop_color is None:
            current = pick(palette, scene.grid.bar)
            self._drop_color = max(palette, key=lambda color: distance(color, current))
        show, levels, interval_us = scene.show, scene.settings.levels, scene.grid.interval_us
        elapsed_us = max(0, scene.now_us - self._tracker.drop.at_us)
        hold = max(0.0, min(1.0, (_HOLD_BEATS - elapsed_us / interval_us) / _EASE_BEATS))
        held = scale(self._drop_color, levels.hold * (0.88 + 0.12 * scene.hit(200_000.0)))
        floor = _DARK_PEAK if "dark_gaps" in show.effects else levels.peak
        colors = [
            lerp(_lift(color, floor), held, hold) for color in _SHOCKWAVE.render(scene, palette)
        ]
        slam_us = min(SLAM_MAX_US, interval_us // 2) if show.slam else 0
        strobe = self._whites.drop_strobe()
        if strobe is not None and elapsed_us >= slam_us:
            return self._whites.strobe_colors(colors, lit=strobe)
        flash = math.exp(-max(0, elapsed_us - slam_us) / _SLAM_FADE_US)
        if show.soft:
            flash = self._whites.swell()
        elif not show.white:
            flash = 0.0
        return self._whites.lay_over([lerp(color, scene.settings.white, flash) for color in colors])


def _few(palette: list[RGB], count: int | None) -> list[RGB]:
    """Cut a palette down to its lead color and the ones that contrast most with it."""
    if count is None or len(palette) <= count:
        return palette
    lead, *others = palette
    others.sort(key=lambda color: distance(color, lead), reverse=True)
    return [lead, *others[: count - 1]]


def _sweep(
    ranks: Sequence[int], colors: list[RGB], incoming: list[RGB], progress: float
) -> list[RGB]:
    """Change the room over to the incoming colors, one light after the other."""
    last = max(1, len(ranks) - 1)
    front = progress * (1.0 + _HANDOFF_SPREAD)
    return [
        lerp(old, new, max(0.0, min(1.0, (front - rank / last) / _HANDOFF_SPREAD)))
        for old, new, rank in zip(colors, incoming, ranks, strict=True)
    ]


def _gain(color: RGB, gain: float) -> RGB:
    """Scale a color's brightness without pushing it past full color."""
    top = max(color)
    return scale(color, min(gain, max(1.0, _FULL_COLOR / top))) if top > 0.0 else color


def _lift(color: RGB, floor: float) -> RGB:
    """Raise a color to at least a part of full color, keeping its hue."""
    top = max(color)
    target = floor * _FULL_COLOR
    return scale(color, target / top) if 0.0 < top < target else color
