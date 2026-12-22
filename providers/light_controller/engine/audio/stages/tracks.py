"""Which track plays and which one follows."""

from __future__ import annotations

from ..events import TrackEvent
from ..stage import AnalysisStage
from ..state import TrackState


class Tracks(AnalysisStage[TrackEvent, TrackState]):
    """Holds the latest news about the tracks."""

    event_type = TrackEvent

    def __init__(self) -> None:
        """Initialize the stage."""
        self._state = TrackState()

    def consume(self, event: TrackEvent) -> None:
        """Take in which track plays and which one follows."""
        self._state = TrackState(
            track_id=event.track_id,
            upcoming=event.upcoming,
            info=event.info,
            next_info=event.next_info,
            start_us=event.start_us,
        )

    def snapshot(self, now_us: int) -> TrackState:
        """Return which track plays and which one follows."""
        return self._state

    def reset(self) -> None:
        """Forget the tracks."""
        self._state = TrackState()
