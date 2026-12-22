"""Holds features until they are heard and runs the analysis stages on them."""

from __future__ import annotations

import heapq
import itertools
from collections.abc import Callable, Sequence
from typing import Any

from .events import FeatureEvent
from .stage import AnalysisStage
from .state import MusicState

# Far more than a source sends ahead; only reached when nothing reads the pipeline.
_MAX_QUEUED = 20_000


class AudioPipeline:
    """Turns features that arrive ahead of the music into the state at a given moment."""

    def __init__(self, stages: Sequence[AnalysisStage[Any, Any]]) -> None:
        """
        Initialize the pipeline.

        :param stages: The stages to run; each provides another part of the state.
        """
        self._stages = tuple(stages)
        self._order = itertools.count()
        # The arrival number keeps events with the same timestamp in order.
        self._queue: list[tuple[int, int, FeatureEvent]] = []

    def push(self, event: FeatureEvent) -> None:
        """
        Take in an event, in any order.

        :param event: The event, usually of a moment that is still to come.
        """
        if event.on_arrival:
            self._consume(event)
            return
        heapq.heappush(self._queue, (event.timestamp_us, next(self._order), event))
        if len(self._queue) > _MAX_QUEUED:
            heapq.heappop(self._queue)

    def state_at(self, now_us: int) -> MusicState:
        """
        Return the music at a moment; moments must not go back, except after a clear.

        :param now_us: The moment, on the clock of the audio source.
        """
        heard: list[FeatureEvent] = []
        while self._queue and self._queue[0][0] <= now_us:
            event = heapq.heappop(self._queue)[2]
            self._consume(event)
            heard.append(event)
        return MusicState(
            now_us,
            (stage.snapshot(now_us) for stage in self._stages),
            heard=heard,
            ahead=lambda: [event for _, _, event in sorted(self._queue)],
        )

    def clear(self) -> None:
        """Forget what a seek makes untrue."""
        self._drop(lambda event_type: not event_type.survives_seek)

    def clear_type(self, event_type: type[FeatureEvent]) -> None:
        """
        Forget everything about one type of event.

        :param event_type: The type, such as `BeatEvent` when the schedule is replaced.
        """
        self._drop(lambda other: other is event_type)

    def _drop(self, matches: Callable[[type[FeatureEvent]], bool]) -> None:
        """Remove the queued events of matching types and reset their stages."""
        self._queue = [entry for entry in self._queue if not matches(type(entry[2]))]
        heapq.heapify(self._queue)
        for stage in self._stages:
            if matches(stage.event_type):
                stage.reset()

    def _consume(self, event: FeatureEvent) -> None:
        """Hand an event to the stages that follow its type."""
        for stage in self._stages:
            if stage.event_type is type(event):
                stage.consume(event)
