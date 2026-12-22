"""Color arithmetic for effects, on plain tuples because looks mix values above and below 1.0."""

from __future__ import annotations

import math
from collections.abc import Sequence

from ..color import Color

type RGB = tuple[float, float, float]


def to_color(color: RGB) -> Color:
    """Return a color of the engine, with each part held between 0.0 and 1.0."""
    return Color(*(max(0.0, min(1.0, part)) for part in color))


def scale(color: RGB, level: float) -> RGB:
    """Scale a color's brightness."""
    return (color[0] * level, color[1] * level, color[2] * level)


def lerp(first: RGB, second: RGB, amount: float) -> RGB:
    """Blend two colors, from the first (0.0) to the second (1.0)."""
    return (
        first[0] + (second[0] - first[0]) * amount,
        first[1] + (second[1] - first[1]) * amount,
        first[2] + (second[2] - first[2]) * amount,
    )


def fade(first: RGB, second: RGB, amount: float) -> RGB:
    """Blend two colors, holding the brightness steady so the midpoint does not dim."""
    blended = lerp(first, second, amount)
    top = max(blended)
    if top <= 0.0:
        return blended
    return scale(blended, (max(first) + (max(second) - max(first)) * amount) / top)


def pick(palette: Sequence[RGB], index: int) -> RGB:
    """Return the palette color at an index, wrapping around."""
    return palette[index % len(palette)]


def smoothstep(progress: float) -> float:
    """Return an eased progress that starts and ends slowly."""
    return progress * progress * (3.0 - 2.0 * progress)


def distance(first: RGB, second: RGB) -> float:
    """Return how different two colors are."""
    return math.dist(first, second)
