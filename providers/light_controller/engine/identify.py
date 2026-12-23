"""Makes chosen lights flash, so that the user can tell which ones they are."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Final

from .color import Color

# Two flashes per second stay below the rate that is a risk to people who are sensitive to them.
_PERIOD_US: Final[int] = 500_000
FLASHES: Final[int] = 4
DURATION_US: Final[int] = _PERIOD_US * FLASHES
_ON: Final[Color] = Color(1.0, 1.0, 1.0)
_OFF: Final[Color] = Color()
# What the other lights of an output show when no music plays.
_RESTING: Final[Color] = Color(0.04, 0.03, 0.02)


class IdentifyError(Exception):
    """Lights can not flash now."""


class LightsBusyError(IdentifyError):
    """Another show has the lights."""


class LightsUnreachableError(IdentifyError):
    """The output of the lights does not answer."""


class Flash:
    """A few flashes of some lights; they start with the first frame."""

    def __init__(self, indexes: Collection[int]) -> None:
        """
        Initialize the flashes.

        :param indexes: The places of the lights in their zone.
        """
        self._indexes = frozenset(indexes)
        self._start_us: int | None = None

    def is_over(self, now_us: int) -> bool:
        """
        Return whether the last flash is over.

        :param now_us: The moment to show.
        """
        # a clock that went back, as after a seek, ends it as well
        return self._start_us is not None and not 0 <= now_us - self._start_us < DURATION_US

    def apply(self, now_us: int, colors: Sequence[Color]) -> tuple[Color, ...]:
        """
        Return the colors of a zone with the flashes on top.

        :param now_us: The moment to show.
        :param colors: What the zone shows otherwise.
        """
        if self._start_us is None:
            self._start_us = now_us
        is_on = (now_us - self._start_us) % _PERIOD_US < _PERIOD_US // 2
        flash = _ON if is_on else _OFF
        return tuple(
            flash if index in self._indexes else color for index, color in enumerate(colors)
        )


def resting(count: int) -> tuple[Color, ...]:
    """
    Return what lights show between flashes when no music plays.

    :param count: Number of lights.
    """
    return (_RESTING,) * count
