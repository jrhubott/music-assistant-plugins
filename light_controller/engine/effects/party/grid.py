"""The beat grid of the party modes, from the schedule or else from the hits in the music."""

from __future__ import annotations

import math
from typing import Final

from ...audio.events import OnsetEvent
from ...audio.state import MusicState

_DEFAULT_INTERVAL_US: Final[int] = 500_000
_MIN_INTERVAL_US: Final[int] = 200_000
_MAX_INTERVAL_US: Final[int] = 2_000_000
# Hits closer together than this are one, when no schedule is available.
_MIN_HIT_GAP_US: Final[int] = 180_000
_MIN_HIT: Final[float] = 0.25


class BeatGrid:
    """
    Counts beats and bars of four.

    :ivar interval_us: Length of a beat, within the range the looks are made for.
    :ivar beat_us: When the current beat started, -1 before the first one.
    :ivar beat_index: Number of the current beat, -1 before the first one.
    :ivar bar_beat: Place of the beat in its bar, 0 to 3.
    :ivar bar: Number of the current bar, -1 before the first one.
    """

    def __init__(self) -> None:
        """Initialize the grid."""
        self._latest_hit_us: int | None = None
        self._used_hit_us: int | None = None
        self.clear()

    @property
    def has_beat(self) -> bool:
        """Return whether a beat was found yet."""
        return self.beat_us >= 0

    def clear(self) -> None:
        """Start counting anew."""
        self.interval_us = _DEFAULT_INTERVAL_US
        self.beat_us = -1
        self.beat_index = -1
        self.bar_beat = 3
        self.bar = -1

    def reset(self) -> None:
        """Forget all beats and hits."""
        self._latest_hit_us = None
        self._used_hit_us = None
        self.clear()

    def update(self, state: MusicState) -> bool:
        """
        Move to the current moment.

        :param state: The music.
        :return: Whether a new beat started.
        """
        for event in state.heard(OnsetEvent):
            if event.strength >= _MIN_HIT:
                self._latest_hit_us = event.timestamp_us
        beat = state.beat
        if beat.beat_us is None or beat.next_us is None:
            return self._follow_hits()
        self.interval_us = _in_range(beat.next_us - beat.beat_us)
        if beat.beat_us == self.beat_us:
            return False
        self._advance(beat.beat_us, is_downbeat=beat.is_downbeat)
        return True

    def hit(self, now_us: int, decay_us: float) -> float:
        """
        Return a level that is 1.0 on the beat and then falls.

        :param now_us: The moment.
        :param decay_us: How fast it falls.
        """
        if not self.has_beat:
            return 0.0
        return math.exp(-max(0, now_us - self.beat_us) / decay_us)

    def phase(self, now_us: int) -> float:
        """
        Return the place inside the current beat, from 0.0 to just below 1.0.

        :param now_us: The moment.
        """
        if not self.has_beat:
            return 0.0
        return max(0.0, min(0.999, (now_us - self.beat_us) / self.interval_us))

    def _follow_hits(self) -> bool:
        """Take the latest hit for a beat, unless it comes too soon after the last one."""
        hit_us = self._latest_hit_us
        if hit_us is None or hit_us == self._used_hit_us:
            return False
        self._used_hit_us = hit_us
        if self.has_beat:
            gap_us = hit_us - self.beat_us
            if gap_us < _MIN_HIT_GAP_US:
                return False
            if gap_us <= _MAX_INTERVAL_US:
                self.interval_us = _in_range(int(self.interval_us * 0.8 + gap_us * 0.2))
        self._advance(hit_us, is_downbeat=False)
        return True

    def _advance(self, beat_us: int, *, is_downbeat: bool) -> None:
        """Step to a new beat."""
        self.beat_us = beat_us
        self.beat_index += 1
        if is_downbeat or self.bar_beat >= 3:
            self.bar_beat = 0
            self.bar += 1
        else:
            self.bar_beat += 1


def _in_range(interval_us: int) -> int:
    """Keep a beat length inside the range the looks are made for."""
    return max(_MIN_INTERVAL_US, min(_MAX_INTERVAL_US, interval_us))
