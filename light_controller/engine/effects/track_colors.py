"""The colors of the track that plays, and of the one that takes over."""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from ..audio.events import UpcomingTrack
from ..audio.state import MusicState
from ..color import Color
from .palettes import VividHues, party_palette
from .rgb import RGB

# A track can start past its own intro, which makes the overlap look longer than it is.
_MAX_OVERLAP_US: Final[int] = 12_000_000
# The queue can still name the track before for a moment after the lights changed over.
_SETTLE_US: Final[int] = 15_000_000


@dataclass(frozen=True, slots=True)
class Handoff:
    """
    The colors of the next track on their way in.

    :param palette: The colors.
    :param progress: How far the room has changed over, from 0.0.
    """

    palette: list[RGB]
    progress: float


@dataclass(slots=True)
class _NextTrack:
    """The track the lights are about to change over to."""

    track_id: str
    start_us: int
    overlap_us: int
    vivid: VividHues
    cover: Mapping[str, Color] | None = None


class TrackColors:
    """Keeps the colors in step with the tracks."""

    def __init__(self, rng: random.Random) -> None:
        """
        Initialize the colors.

        :param rng: Random source for the vivid colors.
        """
        self._rng = rng
        self.cover: Mapping[str, Color] = {}
        self.vivid = VividHues(rng)
        # the cover colors the source reported last
        self._reported: Mapping[str, Color] = {}
        self._track_id: str | None = None
        self._since_us = 0
        self._previous_id: str | None = None
        self._next: _NextTrack | None = None

    def update(self, state: MusicState) -> int | None:
        """
        Follow the tracks; call once per frame.

        :param state: The music.
        :return: When a track started that follows another one, None unless that just happened.
        """
        now_us = state.timestamp_us
        if state.palette.colors != self._reported:
            self.cover = self._reported = state.palette.colors
        started_us = None
        if state.track.track_id is not None:
            started_us = self._follow(state.track.track_id, now_us)
        self._plan(state.track.upcoming)
        if self._next is not None and now_us >= self._next.start_us:
            started_us = self._next.start_us
            self._change(self._next, started_us)
        return started_us

    def handoff(self, now_us: int, peak: float, *, vivid: bool) -> Handoff | None:
        """
        Return the next track's colors while both tracks are heard.

        :param now_us: The moment to show.
        :param peak: The brightest part of each color.
        :param vivid: Whether to use the vivid colors, whatever the cover.
        """
        track = self._next
        if track is None or track.overlap_us <= 0:
            return None
        progress = 1.0 - (track.start_us - now_us) / track.overlap_us
        if progress <= 0.0 or (track.cover is None and not vivid):
            return None
        cover = None if vivid else party_palette(track.cover or {}, peak)
        return Handoff(cover or track.vivid.shuffled(peak), progress)

    def on_schedule_dropped(self) -> None:
        """Draw new vivid colors, unless they change with the known tracks."""
        if self._track_id is None:
            self.vivid = VividHues(self._rng)

    def reset(self) -> None:
        """Forget the plan for the next track."""
        self.on_schedule_dropped()
        self._next = None
        self._previous_id = None

    def _follow(self, track_id: str, now_us: int) -> int | None:
        """Take in which track plays, and return its start when it follows another one."""
        if track_id == self._track_id:
            return None
        if self._next is not None and track_id == self._next.track_id:
            self._change(self._next, now_us)
            return now_us
        if track_id == self._previous_id and now_us - self._since_us < _SETTLE_US:
            return None
        follows = self._track_id is not None
        if follows:
            self.vivid = VividHues(self._rng)
        self._previous_id = None
        self._track_id = track_id
        return now_us if follows else None

    def _plan(self, upcoming: UpcomingTrack | None) -> None:
        """Prepare the change to the next track, or move a change that was prepared."""
        if upcoming is None or upcoming.track_id == self._track_id:
            self._next = None
            return
        overlap_us = min(upcoming.overlap_us, _MAX_OVERLAP_US)
        if self._next is None or self._next.track_id != upcoming.track_id:
            self._next = _NextTrack(
                upcoming.track_id, upcoming.start_us, overlap_us, VividHues(self._rng)
            )
        self._next.start_us = upcoming.start_us
        self._next.overlap_us = overlap_us
        if upcoming.colors is not None:
            self._next.cover = upcoming.colors

    def _change(self, track: _NextTrack, start_us: int) -> None:
        """Move on to the next track, with the colors prepared for it."""
        self._next = None
        self._previous_id, self._track_id = self._track_id, track.track_id
        self._since_us = start_us
        self.vivid = track.vivid
        if track.cover is not None:
            self.cover = track.cover
