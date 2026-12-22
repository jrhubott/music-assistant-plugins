"""Cover colors, as Sendspin and the server name them."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from ..engine.color import Color

_NAMES: Final[tuple[str, ...]] = (
    "background_dark",
    "background_light",
    "primary",
    "accent",
    "on_dark",
    "on_light",
)
_UINT8_MAX: Final[float] = 255.0


def colors_of(palette: object) -> Mapping[str, Color]:
    """
    Return the colors of a palette by name.

    :param palette: Holds each color as an attribute; those it does not have are None.
    """
    return {
        name: Color(*(part / _UINT8_MAX for part in rgb))
        for name in _NAMES
        if (rgb := getattr(palette, name)) is not None
    }
