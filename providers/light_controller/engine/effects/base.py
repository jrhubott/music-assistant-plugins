"""The interface of an effect."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence

from ..audio.state import MusicState
from ..color import Color
from ..light import Light
from .report import ShowReport


class Effect(ABC):
    """Turns the music at one moment into a color for each light."""

    @abstractmethod
    def render(self, state: MusicState, lights: Sequence[Light]) -> Sequence[Color]:
        """
        Return one color per light, in the order of the lights.

        :param state: The music at the moment to show.
        :param lights: The lights of the zone, the same ones in every call. Another sequence means
            that they were moved: the show goes on, in the new layout.
        """

    def report(self, show: ShowReport) -> ShowReport:
        """
        Return what the effect tells about the last frame.

        :param show: What is known already, to add to.
        """
        return show

    def reset(self) -> None:  # noqa: B027 - only effects with a memory need it
        """Forget what earlier frames left behind, such as after a seek."""
