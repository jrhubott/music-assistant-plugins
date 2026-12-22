"""The interface of an analysis stage."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

from .events import FeatureEvent
from .state import StatePart


class AnalysisStage[EventT: FeatureEvent, PartT: StatePart](ABC):
    """Follows one kind of event and provides one part of the `MusicState`."""

    event_type: ClassVar[type[FeatureEvent]]

    @abstractmethod
    def consume(self, event: EventT) -> None:
        """
        Take in an event: once it is heard, or on arrival when its type says so.

        :param event: An event of the stage's `event_type`.
        """

    @abstractmethod
    def snapshot(self, now_us: int) -> PartT:
        """
        Return the stage's part of the state.

        :param now_us: The moment to describe; never earlier than in the previous call, except
            after a reset.
        """

    @abstractmethod
    def reset(self) -> None:
        """Forget everything the stage took in."""
