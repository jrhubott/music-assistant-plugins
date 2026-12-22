"""The colors of the cover."""

from __future__ import annotations

from ..events import PaletteEvent
from ..stage import AnalysisStage
from ..state import PaletteState


class Palette(AnalysisStage[PaletteEvent, PaletteState]):
    """Holds the cover colors, and the ones that take over from them."""

    event_type = PaletteEvent

    def __init__(self) -> None:
        """Initialize the stage."""
        self._current = PaletteState()
        self._planned: list[PaletteEvent] = []

    def consume(self, event: PaletteEvent) -> None:
        """Plan new colors, in place of any planned for the same time or later."""
        self._planned = [
            planned for planned in self._planned if planned.timestamp_us < event.timestamp_us
        ]
        self._planned.append(event)

    def snapshot(self, now_us: int) -> PaletteState:
        """Return the colors."""
        while self._planned and self._planned[0].timestamp_us <= now_us:
            self._current = PaletteState(colors=dict(self._planned.pop(0).colors))
        return self._current

    def reset(self) -> None:
        """Forget all colors."""
        self._current = PaletteState()
        self._planned = []
