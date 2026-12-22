"""The frame stages."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, replace

from ..color import Color
from .frame import Frame
from .stage import FrameStage


class Brightness(FrameStage):
    """Scales all lights by the brightness the user set."""

    def __init__(self, level: float = 1.0) -> None:
        """
        Initialize the stage.

        :param level: The brightness, 0.0 to 1.0; can be changed at any time.
        """
        self.level = level

    def process(self, frame: Frame) -> Frame:
        """Return the frame at the set brightness."""
        return replace(frame, colors=tuple(color.scaled(self.level) for color in frame.colors))


class GamutLimit(FrameStage):
    """Keeps colors below the level where some lamps start to show the wrong hue."""

    def __init__(self, ceiling: float = 0.85) -> None:
        """
        Initialize the stage.

        :param ceiling: The highest value of any color part; brighter colors keep their hue.
        """
        self._ceiling = ceiling

    def process(self, frame: Frame) -> Frame:
        """Return the frame with too bright colors scaled down."""
        return replace(frame, colors=tuple(self._limit(color) for color in frame.colors))

    def _limit(self, color: Color) -> Color:
        """Return the color, scaled down when it is above the ceiling."""
        return color.scaled(self._ceiling / color.peak) if color.peak > self._ceiling else color


@dataclass(slots=True)
class _FlashHistory:
    """What one light did: its last turning point and when its recent flashes started."""

    turning_point: float
    rising: bool = False
    flashes: deque[int] = field(default_factory=deque)


class FlashLimit(FrameStage):
    """
    Limits how often each light flashes; not a certified photosensitivity safeguard.

    A flash is a rise in brightness that follows a drop. A flash too many stays at the
    brightness the light dropped to. The history outlives a reset, so that a seek does not
    allow extra flashes.
    """

    def __init__(
        self, *, max_flashes: int = 3, window_us: int = 1_000_000, step: float = 0.1
    ) -> None:
        """
        Initialize the stage.

        :param max_flashes: Most flashes of one light within the window.
        :param window_us: Length of the window.
        :param step: The smallest change in brightness that counts.
        """
        self._max_flashes = max_flashes
        self._window_us = window_us
        self._step = step
        self._histories: list[_FlashHistory] = []

    def process(self, frame: Frame) -> Frame:
        """Return the frame with the flashes too many held down."""
        if len(self._histories) != len(frame.colors):
            self._histories = [_FlashHistory(color.luminance) for color in frame.colors]
        return replace(
            frame,
            colors=tuple(
                self._limit(color, history, frame.timestamp_us)
                for color, history in zip(frame.colors, self._histories, strict=True)
            ),
        )

    def _limit(self, color: Color, history: _FlashHistory, now_us: int) -> Color:
        """Return the color, held down when showing it would be a flash too many."""
        level = color.luminance
        if history.rising:
            history.turning_point = max(history.turning_point, level)
            if level <= history.turning_point - self._step:
                history.rising = False
                history.turning_point = level
            return color
        history.turning_point = min(history.turning_point, level)
        if level < history.turning_point + self._step:
            return color
        # a clock that went back says nothing about flashes, so those are kept out
        while history.flashes and not 0 <= now_us - history.flashes[0] < self._window_us:
            history.flashes.popleft()
        if len(history.flashes) >= self._max_flashes:
            return color.scaled(history.turning_point / level)
        history.flashes.append(now_us)
        history.rising = True
        history.turning_point = level
        return color
