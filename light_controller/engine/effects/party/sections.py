"""Which part of the song plays, and when the next drop comes."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from ...audio.song import SongMap
from ...audio.state import MusicState
from .energy import AFTER_US, EnergyMeter, energies_ahead, find_step
from .scene import Scene

BAR_BEATS: Final[int] = 4

_BREAKDOWN_RATIO: Final[float] = 0.6
_CALM_RATIO: Final[float] = 0.75
_PEAK_RATIO: Final[float] = 1.2
_SECTION_HOLD_US: Final[int] = 4_000_000

# The new level must also clear what has been playing, so a short stop that returns is no drop.
_DROP_OVER_SHORT: Final[float] = 1.15
_DROP_OVER_LONG: Final[float] = 1.05
_DROP_HORIZON_US: Final[int] = 6_000_000
_SCAN_US: Final[int] = 250_000
_CONFIRM_FROM_US: Final[int] = 500_000
_CONFIRM_MIN_FRAMES: Final[int] = 5
_DROP_BEATS: Final[int] = 16
_BIG_DROP_BEATS: Final[int] = 24
_BIG_DROP: Final[float] = 0.75
_DIP_MAX_US: Final[int] = 600_000
_BLACKOUT_MAX_US: Final[int] = 1_600_000
# A jump in energy around a track change is the new song starting, not a drop.
_SETTLE_BEFORE_US: Final[int] = 1_000_000
_SETTLE_AFTER_US: Final[int] = 3_000_000

# A new song opens on its first loud bar, unless that is taken by a drop close behind it.
_OPENING_IMPACT: Final[float] = 0.4
_OPENING_CLEAR_BARS: Final[int] = 8
# Without a song map the loudness of the new song has to settle first.
_OPENING_SETTLE_US: Final[int] = 6_000_000
_OPENING_TIMEOUT_US: Final[int] = 90_000_000


class Section(StrEnum):
    """A part of the song, or of the way into a drop."""

    BREAKDOWN = "breakdown"
    CALM = "calm"
    GROOVE = "groove"
    PEAK = "peak"
    BUILD = "build"
    DIP = "dip"
    DROP = "drop"


LOUD: Final[frozenset[Section]] = frozenset({Section.GROOVE, Section.PEAK, Section.DROP})


@dataclass(frozen=True, slots=True)
class Drop:
    """
    A drop that comes or runs.

    :param at_us: When it lands.
    :param build_start_us: When the build that leads into it starts.
    :param impact: Its size against the biggest one of the song, 0.0 to 1.0.
    :param is_biggest: Whether the song map says that it is the biggest one.
    :param minimum: The energy the music after it must hold, for a drop found by ear.
    """

    at_us: int
    build_start_us: int
    impact: float = 1.0
    is_biggest: bool = False
    minimum: float = 0.0

    @property
    def is_big(self) -> bool:
        """Return whether it is one of the big ones."""
        return self.impact >= _BIG_DROP


class SectionTracker:
    """
    Follows the song, by its map when there is one and by its energy otherwise.

    :ivar section: The section now.
    :ivar coming: The drop the room builds up to, None when there is none.
    :ivar drop: The last drop that landed.
    :ivar bar_origin: The bar from which phrases are counted.
    :ivar look_offset: Goes up with each new part, so that it opens with another look.
    """

    def __init__(self, scene: Scene) -> None:
        """
        Initialize the tracker.

        :param scene: The room and the music.
        """
        self._scene = scene
        self._energy = EnergyMeter()
        self._song: SongMap | None = None
        self._song_start_us = 0
        # start of a song that has not had its opening hit yet
        self._opening_us: int | None = None
        self.section = Section.CALM
        self.reset()

    def reset(self) -> None:
        """Forget the music."""
        self._energy.reset()
        self._steady = Section.CALM
        self._steady_since_us: int | None = None
        self._next_scan_us = 0
        self.section = Section.CALM
        self.drop_schedule()

    def drop_schedule(self) -> None:
        """Forget the song and any drop, keeping the mood across a track."""
        if self.section in (Section.BUILD, Section.DIP, Section.DROP):
            self._steady = Section.PEAK
            self._steady_since_us = None
        self.section = self._steady
        self.coming: Drop | None = None
        self.drop = Drop(at_us=0, build_start_us=0)
        self._drop_until_us = 0
        self.bar_origin = 0
        self.look_offset = 0
        self._song = None
        self._song_start_us = 0
        self._scene.set_song_style(None)

    def open_song(self, start_us: int) -> None:
        """
        Plan a hit on the first loud bar of a song that follows another one.

        :param start_us: When the song starts.
        """
        self._opening_us = start_us

    def update(self, state: MusicState) -> None:
        """
        Move to the current moment.

        :param state: The music.
        """
        self._energy.update(state)
        song = self._map
        if song is not None:
            self._plan_mapped_drop(song)
        elif self._scene.now_us >= self._next_scan_us:
            self._next_scan_us = self._scene.now_us + _SCAN_US
            self._scan(state)
        self._plan_opening()
        self.section = self._find_section(song)

    def song_level(self, at_us: int) -> float | None:
        """
        Return how loud a section is against the loudest one, None without a map.

        :param at_us: A moment in the section.
        """
        if self._song is None:
            return None
        return self._song.section_at(self._position(at_us)).level

    def holds_back(self, at_us: int) -> bool:
        """
        Return whether vocals keep the strobes and the hardest looks away.

        :param at_us: The moment.
        """
        return (
            self._scene.show.restrained
            and self._song is not None
            and self._song.has_vocals_at(self._position(at_us))
        )

    def build_progress(self, at_us: int) -> float:
        """
        Return how far the build has come toward its drop, 0.0 to 1.0.

        :param at_us: The moment.
        """
        drop = self.coming
        if drop is None or drop.at_us <= drop.build_start_us:
            return 1.0
        done = (at_us - drop.build_start_us) / (drop.at_us - drop.build_start_us)
        return max(0.0, min(1.0, done))

    @property
    def _map(self) -> SongMap | None:
        """Return the map of the song, None when the show does not follow it."""
        return self._song if self._scene.show.use_song_map else None

    def follow_song(self, state: MusicState) -> None:
        """
        Take in the map of the song once it is known; call before `update`.

        :param state: The music.
        """
        song, start_us = state.song.map, state.song.start_us
        if song is None or (song is self._song and start_us == self._song_start_us):
            return
        self._song = song
        self._song_start_us = start_us
        self._scene.set_song_style(song.style)
        if self._scene.show.use_song_map:
            self.coming = None

    def _find_section(self, song: SongMap | None) -> Section:
        """Return the section now, landing the coming drop when it is time."""
        now_us = self._scene.now_us
        if self.coming is not None:
            if now_us < self.coming.at_us:
                near = self.coming.at_us - now_us <= self._dip_us()
                return Section.DIP if near else Section.BUILD
            self._land(self.coming)
            return Section.DROP
        if now_us < self._drop_until_us:
            return Section.DROP
        if song is None:
            return self._heard_section()
        section = Section(song.section_at(self._position(now_us)).kind)
        if section is not self._steady:
            self._steady = section
            self._start_phrase()
        return section

    def _land(self, drop: Drop) -> None:
        """Start a drop."""
        self._opening_us = None
        self.coming = None
        self.drop = drop
        beats = _BIG_DROP_BEATS if has_encore(self._scene, drop) else _DROP_BEATS
        self._drop_until_us = self._scene.now_us + beats * self._scene.grid.interval_us
        self._start_phrase()

    def _start_phrase(self) -> None:
        """Count phrases from this bar on, and open the new part with another look."""
        self.bar_origin = max(self._scene.grid.bar, 0)
        self.look_offset += 1

    def _heard_section(self) -> Section:
        """Return the section by its energy, holding each for a minimum time."""
        now_us = self._scene.now_us
        if self._steady_since_us is None:
            self._steady_since_us = now_us
        ratio = self._energy.ratio
        if self._energy.is_silent:
            section = Section.CALM
        elif ratio < _BREAKDOWN_RATIO:
            section = Section.BREAKDOWN
        elif ratio < _CALM_RATIO:
            section = Section.CALM
        elif ratio > _PEAK_RATIO:
            section = Section.PEAK
        else:
            section = Section.GROOVE
        if section is not self._steady and now_us - self._steady_since_us >= _SECTION_HOLD_US:
            self._steady = section
            self._steady_since_us = now_us
        return self._steady

    def _plan_mapped_drop(self, song: SongMap) -> None:
        """Start the build of the next drop on the map once its time has come."""
        if self.coming is not None:
            return
        drop = song.next_drop(self._position(self._scene.now_us))
        if drop is None:
            return
        build_us = self._moment(drop.build_start_s)
        if self._scene.now_us >= build_us:
            self.coming = Drop(
                at_us=self._moment(drop.at_s),
                build_start_us=build_us,
                impact=drop.impact,
                is_biggest=drop == song.biggest_drop,
            )

    def _scan(self, state: MusicState) -> None:
        """Plan a drop when the music ahead holds a sudden step up in energy."""
        now_us = self._scene.now_us
        if self.coming is not None:
            self._confirm(self.coming, energies_ahead(state))
            return
        if now_us < self._drop_until_us or self._energy.is_silent:
            return
        minimum = max(self._energy.short * _DROP_OVER_SHORT, self._energy.long * _DROP_OVER_LONG)
        step_us = find_step(energies_ahead(state), minimum, now_us + _DROP_HORIZON_US)
        if step_us is None or _is_opening(step_us, state.beat.first_us):
            return
        self.coming = Drop(
            at_us=self._nearest_beat(step_us), build_start_us=now_us, minimum=minimum
        )

    def _confirm(self, drop: Drop, frames: list[tuple[int, float]]) -> None:
        """Cancel a drop once the music ahead shows that the jump does not last."""
        first_us, last_us = drop.at_us + _CONFIRM_FROM_US, drop.at_us + AFTER_US
        after = [energy for at_us, energy in frames if first_us <= at_us < last_us]
        if len(after) >= _CONFIRM_MIN_FRAMES and sum(after) / len(after) < drop.minimum:
            self.coming = None

    def _plan_opening(self) -> None:
        """Plan the hit that opens a new song, one bar ahead of its first loud bar."""
        scene, grid = self._scene, self._scene.grid
        if self._opening_us is None or self.coming is not None or not grid.has_beat:
            return
        waited_us = scene.now_us - self._opening_us
        if not scene.show.handoff or scene.show.soft or waited_us > _OPENING_TIMEOUT_US:
            self._opening_us = None
            return
        next_bar_us = grid.beat_us + (BAR_BEATS - grid.bar_beat) * grid.interval_us
        if grid.beat_us < self._opening_us or next_bar_us - scene.now_us < self._dip_us():
            return
        at_us: int | None = None
        if self._map is not None:
            at_us = self._mapped_opening(self._map, next_bar_us)
        elif waited_us > _OPENING_SETTLE_US and self.section in (Section.GROOVE, Section.PEAK):
            at_us = next_bar_us
        if at_us is not None:
            self.coming = Drop(at_us=at_us, build_start_us=scene.now_us, impact=_OPENING_IMPACT)

    def _mapped_opening(self, song: SongMap, next_bar_us: int) -> int | None:
        """Return the first loud bar on the map, once it is a bar away and no drop is near."""
        now_us = self._scene.now_us
        loud_s = song.next_loud(self._position(next_bar_us))
        if loud_s is None:
            return None
        bar_us = BAR_BEATS * self._scene.grid.interval_us
        at_us = max(next_bar_us, self._moment(loud_s))
        drop = song.next_drop(self._position(now_us))
        if drop is not None and self._moment(drop.at_s) < at_us + _OPENING_CLEAR_BARS * bar_us:
            return None
        return at_us if at_us - now_us <= bar_us else None

    def _dip_us(self) -> int:
        """Return how long the room goes dark before a drop."""
        interval_us = self._scene.grid.interval_us
        if beats := self._scene.show.blackout_beats:
            return min(beats * interval_us, _BLACKOUT_MAX_US)
        return min(interval_us, _DIP_MAX_US)

    def _nearest_beat(self, at_us: int) -> int:
        """Return the beat nearest to a moment, or the moment itself when that beat is past."""
        grid = self._scene.grid
        if not grid.has_beat:
            return at_us
        beats = round((at_us - grid.beat_us) / grid.interval_us)
        beat_us = grid.beat_us + beats * grid.interval_us
        return beat_us if beat_us > self._scene.now_us else at_us

    def _position(self, at_us: int) -> float:
        """Return the place in the song at a moment, in seconds."""
        return (at_us - self._song_start_us) / 1_000_000.0

    def _moment(self, position_s: float) -> int:
        """Return when a place in the song is heard."""
        return self._song_start_us + int(position_s * 1_000_000)


def has_encore(scene: Scene, drop: Drop) -> bool:
    """
    Return whether a drop strobes again in its fifth bar.

    :param scene: The show that runs.
    :param drop: The drop.
    """
    return scene.show.strobes != "off" and (drop.is_big or not scene.show.restrained)


def _is_opening(at_us: int, track_start_us: int | None) -> bool:
    """Return whether a moment falls in the opening of the track."""
    if track_start_us is None:
        return False
    return track_start_us - _SETTLE_BEFORE_US <= at_us <= track_start_us + _SETTLE_AFTER_US
