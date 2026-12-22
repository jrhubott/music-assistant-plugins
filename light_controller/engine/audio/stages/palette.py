"""The colors of the cover."""

from __future__ import annotations

from ...color import Color
from ..events import PaletteEvent
from ..stage import AnalysisStage
from ..state import PaletteState


class Palette(AnalysisStage[PaletteEvent, PaletteState]):
    """Holds the latest cover colors."""

    event_type = PaletteEvent

    def __init__(self) -> None:
        """Initialize the stage."""
        self._colors: dict[str, Color] = {}

    def consume(self, event: PaletteEvent) -> None:
        """Merge an update into the colors."""
        merged = {**self._colors, **event.colors}
        self._colors = {name: color for name, color in merged.items() if color is not None}

    def snapshot(self, now_us: int) -> PaletteState:
        """Return the colors."""
        return PaletteState(colors=self._colors)

    def reset(self) -> None:
        """Forget the colors."""
        self._colors = {}
