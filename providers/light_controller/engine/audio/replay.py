"""An audio source that plays back recorded features, for tests and comparisons."""

from __future__ import annotations

from collections.abc import Iterable

from .events import FeatureEvent
from .source import AudioSource, FeatureSink


class ReplaySource(AudioSource):
    """Reports recorded events on a clock that only moves when told to."""

    def __init__(self, events: Iterable[FeatureEvent], *, lead_us: int = 1_000_000) -> None:
        """
        Initialize the source.

        :param events: The recorded events.
        :param lead_us: How far ahead of their moment events are reported.
        """
        self._events = sorted(events, key=lambda event: event.timestamp_us)
        self._lead_us = lead_us
        self._next = 0
        self._now_us = 0
        self._sink: FeatureSink | None = None

    def now_us(self) -> int:
        """Return the moment the replay is at."""
        return self._now_us

    async def start(self, sink: FeatureSink) -> None:
        """Start playback at the current moment."""
        self._sink = sink
        sink.on_started()
        self.advance_to(self._now_us)

    async def stop(self) -> None:
        """Stop reporting."""
        self._sink = None

    def advance_to(self, now_us: int) -> None:
        """
        Move the clock and report what comes within reach.

        :param now_us: The moment to move to, not before the current one.
        """
        self._now_us = now_us
        while (
            self._sink is not None
            and self._next < len(self._events)
            and self._events[self._next].timestamp_us <= now_us + self._lead_us
        ):
            self._sink.on_event(self._events[self._next])
            self._next += 1

    def end(self) -> None:
        """End playback."""
        if self._sink is not None:
            self._sink.on_ended()
