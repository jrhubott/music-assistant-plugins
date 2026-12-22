"""The music as a fixed list of values from 0 to 255, for consoles and other DMX receivers."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Final

from .audio.song import BREAKDOWN, CALM, GROOVE, PEAK
from .audio.state import MusicState
from .color import Color

# How long a drop takes to fade from its channel.
_DROP_FADE_S: Final[float] = 1.0
# Far apart, so that a console can trigger on ranges.
_SECTIONS: Final[dict[str, int]] = {BREAKDOWN: 50, CALM: 100, GROOVE: 150, PEAK: 200}
_COLORS: Final[tuple[str, ...]] = ("primary", "accent")
_BANDS: Final[int] = 17


@dataclass(frozen=True, slots=True)
class Signal:
    """
    One value of the music.

    :param name: What it is, for people.
    :param read: Returns the value, 0 to 255.
    """

    name: str
    read: Callable[[MusicState], int]


def _level(level: float) -> int:
    """Return a level of 0.0 to 1.0 as 0 to 255."""
    return round(max(0.0, min(1.0, level)) * 255)


def _pulse(state: MusicState, *, downbeat: bool) -> int:
    """Return a pulse that starts on the beat and fades until the next one."""
    beat = state.beat
    if not beat.locked or (downbeat and not beat.is_downbeat):
        return 0
    return _level(1.0 - beat.beat_phase)


def _build(state: MusicState) -> int:
    """Return how far a build has come, full right before the drop."""
    song = state.song
    drop = song.map.next_drop(song.position_s) if song.map and song.building else None
    if drop is None:
        return 0
    return _level((song.position_s - drop.build_start_s) / (drop.at_s - drop.build_start_s))


def _drop(state: MusicState) -> int:
    """Return a pulse that starts on a drop."""
    song = state.song
    if not song.known or song.map is None:
        return 0
    since = [song.position_s - drop.at_s for drop in song.map.drops if drop.at_s <= song.position_s]
    return _level(1.0 - min(since) / _DROP_FADE_S) if since else 0


def _color(name: str, part: str, state: MusicState) -> int:
    """Return a part of a cover color."""
    return _level(getattr(state.palette.colors.get(name, Color()), part))


def _band(index: int, state: MusicState) -> int:
    """Return the level of a frequency band."""
    bands = state.spectrum.bands
    return _level(bands[index]) if index < len(bands) else 0


# Consoles are programmed for these places: never move or remove one, only add at the end.
SIGNALS: Final[tuple[Signal, ...]] = (
    Signal("Playing", lambda _: 255),
    Signal("Loudness", lambda state: _level(state.loudness.fast)),
    Signal("Energy", lambda state: _level(state.loudness.slow)),
    Signal("Trend", lambda state: round(127.5 + 127.5 * state.loudness.trend)),
    Signal("Bass", lambda state: _level(state.spectrum.bass)),
    Signal("Mid", lambda state: _level(state.spectrum.mid)),
    Signal("Treble", lambda state: _level(state.spectrum.treble)),
    Signal("Hit", lambda state: _level(state.onset.level)),
    Signal("Beat", partial(_pulse, downbeat=False)),
    Signal("Bar", partial(_pulse, downbeat=True)),
    Signal("Beat progress", lambda state: _level(state.beat.beat_phase)),
    Signal("Bar progress", lambda state: _level(state.beat.bar_phase)),
    Signal(
        "Beat number",
        lambda state: min(255, state.beat.beat_in_bar + 1) if state.beat.locked else 0,
    ),
    Signal("Tempo", lambda state: min(255, round(state.beat.bpm))),
    Signal("Dominant frequency", lambda state: _level(state.dominant_frequency.position)),
    Signal("Dominant frequency strength", lambda state: _level(state.dominant_frequency.strength)),
    Signal("Section", lambda state: _SECTIONS.get(state.song.section, 0)),
    Signal("Vocals", lambda state: 255 if state.song.vocals else 0),
    Signal("Build-up", _build),
    Signal("Drop", _drop),
    *(
        Signal(f"Cover {name} {part}", partial(_color, name, part))
        for name in _COLORS
        for part in ("red", "green", "blue")
    ),
    *(Signal(f"Band {index + 1}", partial(_band, index)) for index in range(_BANDS)),
)
