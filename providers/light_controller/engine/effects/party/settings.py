"""What the user can set for the party modes."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final

from ..rgb import RGB
from .show import ShowSettings

_WHITE: Final[RGB] = (0.85, 0.85, 0.85)
_FULL_WHITE: Final[RGB] = (1.0, 1.0, 1.0)


@dataclass(frozen=True, slots=True)
class LightRange:
    """
    Brightness of each kind of section, as a part of full color.

    :param gain: Scales the looks of grooves and peaks, up to full color.
    """

    breakdown: float
    calm: float
    groove: float
    peak: float
    build: float
    dip: float
    hold: float
    gain: float


LIGHT_RANGES: Final[dict[str, LightRange]] = {
    "moody": LightRange(
        breakdown=0.04, calm=0.6, groove=0.14, peak=0.3, build=0.25, dip=0.05, hold=0.75, gain=0.7
    ),
    "balanced": LightRange(
        breakdown=0.06, calm=1.0, groove=0.25, peak=0.5, build=0.4, dip=0.1, hold=0.9, gain=1.0
    ),
    "bright": LightRange(
        breakdown=0.1, calm=1.2, groove=0.4, peak=0.65, build=0.55, dip=0.2, hold=1.0, gain=1.25
    ),
}


@dataclass(frozen=True, slots=True)
class PartySettings:
    """
    The settings of the party modes; all but the ceiling and the flash limit are for Party Auto.

    :param light_range: How bright it runs, one of `LIGHT_RANGES`.
    :param full_white: Run white hits at full power.
    :param vivid_colors: Use vivid random colors instead of the cover colors.
    :param color_hop: Add the color hop look to grooves and peaks.
    :param show: Its style, intensity and effects.
    :param ceiling: The brightest part of every color; white hits may go above it.
    """

    light_range: str = "balanced"
    full_white: bool = False
    vivid_colors: bool = False
    color_hop: bool = False
    show: ShowSettings = field(default_factory=ShowSettings)
    ceiling: float = 0.85

    @property
    def levels(self) -> LightRange:
        """Return the brightness of the sections."""
        return LIGHT_RANGES[self.light_range]

    @property
    def white(self) -> RGB:
        """Return the color of the white hits."""
        return _FULL_WHITE if self.full_white else _WHITE
