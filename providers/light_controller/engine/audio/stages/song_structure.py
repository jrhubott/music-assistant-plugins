"""The place in a song that was analyzed as a whole."""

from __future__ import annotations

from ..events import SongEvent
from ..stage import AnalysisStage
from ..state import SongState

# The sections end with the last bar; what rings out after it still belongs to the song.
_TAIL_S = 5.0


class SongStructure(AnalysisStage[SongEvent, SongState]):
    """Looks up the current moment in the map of the song."""

    event_type = SongEvent

    def __init__(self) -> None:
        """Initialize the stage."""
        self._playing: SongEvent | None = None

    def consume(self, event: SongEvent) -> None:
        """Take in the map of the song that plays."""
        self._playing = event

    def snapshot(self, now_us: int) -> SongState:
        """Return the place in the song."""
        if self._playing is None:
            return SongState()
        song = self._playing.song
        position_s = (now_us - self._playing.timestamp_us) / 1_000_000
        if not 0 <= position_s <= song.sections[-1].end_s + _TAIL_S:
            return SongState(map=song, start_us=self._playing.timestamp_us)
        section = song.section_at(position_s)
        drop = song.next_drop(position_s)
        return SongState(
            known=True,
            position_s=position_s,
            style=song.style,
            section=section.kind,
            level=section.level,
            vocals=song.has_vocals_at(position_s),
            drop_in_s=None if drop is None else drop.at_s - position_s,
            drop_impact=0.0 if drop is None else drop.impact,
            building=drop is not None and position_s >= drop.build_start_s,
            map=song,
            start_us=self._playing.timestamp_us,
        )

    def reset(self) -> None:
        """Forget the song."""
        self._playing = None
