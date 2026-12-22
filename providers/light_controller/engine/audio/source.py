"""The interfaces between where music features come from and what uses them."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Protocol

from .events import FeatureEvent


class SourceUnavailableError(Exception):
    """The audio source can not report now."""


class FeatureSink(Protocol):
    """Receives what an audio source reports; called from the event loop and never blocks."""

    def on_started(self) -> None:
        """Handle the start of playback; also called for each track."""

    def on_event(self, event: FeatureEvent) -> None:
        """
        Handle a music feature.

        :param event: The feature, usually of a moment that is still to come.
        """

    def on_cleared(self, event_type: type[FeatureEvent] | None = None) -> None:
        """
        Handle earlier events becoming void.

        :param event_type: The type that is void, or None for a seek.
        """

    def on_ended(self) -> None:
        """Handle the end of playback; a next track may start right after."""


class AudioSource(ABC):
    """Where music features come from."""

    @abstractmethod
    def now_us(self) -> int:
        """Return the moment that is heard now, on the clock the events are stamped with."""

    @abstractmethod
    async def start(self, sink: FeatureSink) -> None:
        """
        Start reporting.

        :param sink: What to report to.
        :raises SourceUnavailableError: When the source can not report now.
        """

    @abstractmethod
    async def stop(self) -> None:
        """Stop reporting; safe to call repeatedly."""
