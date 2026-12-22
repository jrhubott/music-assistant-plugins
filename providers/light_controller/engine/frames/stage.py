"""The interface of a frame stage."""

from __future__ import annotations

from abc import ABC, abstractmethod

from .frame import Frame


class FrameStage(ABC):
    """Adjusts every frame between the effect and the outputs."""

    @abstractmethod
    def process(self, frame: Frame) -> Frame:
        """
        Return the adjusted frame, with the same timestamp and number of colors.

        :param frame: The frame to adjust.
        """

    def reset(self) -> None:  # noqa: B027 - only stages with a memory need it
        """Forget earlier frames, such as after a seek."""
