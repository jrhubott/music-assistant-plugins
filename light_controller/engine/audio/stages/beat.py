"""The position in the beat schedule, which arrives ahead of the music."""

from __future__ import annotations

from bisect import bisect_right

from ..events import BeatEvent
from ..stage import AnalysisStage
from ..state import BeatState

_DEFAULT_BEATS_PER_BAR = 4
# A longer gap between two beats is a break in the schedule, not a slow tempo.
_MAX_INTERVAL_US = 3_000_000
# How much of the past to keep, enough to find the start of the current bar.
_KEEP_US = 30_000_000


class BeatClock(AnalysisStage[BeatEvent, BeatState]):
    """Finds the current beat and bar in the schedule."""

    event_type = BeatEvent

    def __init__(self) -> None:
        """Initialize the stage."""
        self._times: list[int] = []
        self._downbeats: list[int] = []

    def consume(self, event: BeatEvent) -> None:
        """Add a beat to the schedule; a beat that is already in it is not added twice."""
        self._add(self._times, event.timestamp_us)
        if event.is_downbeat:
            self._add(self._downbeats, event.timestamp_us)

    def snapshot(self, now_us: int) -> BeatState:
        """Return the position in the schedule."""
        self._forget_before(now_us - _KEEP_US)
        following = bisect_right(self._times, now_us)
        if following in (0, len(self._times)):
            return BeatState()
        beat_us, next_us = self._times[following - 1], self._times[following]
        interval_us = next_us - beat_us
        if interval_us > _MAX_INTERVAL_US:
            return BeatState()
        beat_phase = (now_us - beat_us) / interval_us
        beat_in_bar, beats_per_bar = self._bar_position(following - 1)
        return BeatState(
            locked=True,
            bpm=60_000_000 / interval_us,
            beat_phase=beat_phase,
            bar_phase=(beat_in_bar + beat_phase) / beats_per_bar,
            beat_in_bar=beat_in_bar,
        )

    def reset(self) -> None:
        """Drop the schedule."""
        self._times.clear()
        self._downbeats.clear()

    def _bar_position(self, beat_index: int) -> tuple[int, int]:
        """Return the beats since the bar started and the beats in the bar."""
        following = bisect_right(self._downbeats, self._times[beat_index])
        if following == 0:
            return beat_index % _DEFAULT_BEATS_PER_BAR, _DEFAULT_BEATS_PER_BAR
        bar_index = bisect_right(self._times, self._downbeats[following - 1]) - 1
        beat_in_bar = beat_index - bar_index
        if following < len(self._downbeats):
            next_bar_index = bisect_right(self._times, self._downbeats[following]) - 1
            return beat_in_bar, next_bar_index - bar_index
        return beat_in_bar % _DEFAULT_BEATS_PER_BAR, _DEFAULT_BEATS_PER_BAR

    def _forget_before(self, limit_us: int) -> None:
        """Drop the beats before a moment."""
        for times in (self._times, self._downbeats):
            if times and times[0] < limit_us:
                del times[: bisect_right(times, limit_us)]

    @staticmethod
    def _add(times: list[int], timestamp_us: int) -> None:
        """Add a moment to a sorted list, once."""
        index = bisect_right(times, timestamp_us)
        if index == 0 or times[index - 1] != timestamp_us:
            times.insert(index, timestamp_us)
