"""Palettes made from cover colors, and vivid random ones for covers without color."""

from __future__ import annotations

import colorsys
import itertools
import random
from collections.abc import Mapping, Sequence
from typing import Final

from ..color import Color
from .rgb import RGB, distance, scale

_COVER_NAMES: Final[tuple[str, ...]] = (
    "primary",
    "accent",
    "on_dark",
    "on_light",
    "background_dark",
    "background_light",
)
# Darker cover colors would look like a light that is off.
_MIN_PEAK: Final[float] = 0.05
# Colors with less saturation count as white, grey or black.
_MIN_SATURATION: Final[float] = 0.25
# Hues further apart than this part of the color wheel are different colors.
_DISTINCT_HUE: Final[float] = 0.08

# Neighbors in a palette closer than this are one color; a little further apart, one is dimmed.
_SAME_COLOR: Final[float] = 0.25
_SIMILAR_COLOR: Final[float] = 0.4
_SIMILAR_DIM: Final[float] = 0.45

# Hue shift and saturation of each shade made from a cover with a single color.
_SHADES: Final[tuple[tuple[float, float], ...]] = (
    (-0.06, 1.00),
    (0.00, 1.00),
    (0.00, 0.70),
    (0.06, 0.85),
    (0.00, 0.45),
)
_SHADE_MIN: Final[float] = 0.6
# For covers without color: warm, neutral and cool white, and a soft grey.
_NEUTRAL: Final[tuple[RGB, ...]] = (
    (1.0, 0.93, 0.86),
    (1.0, 1.0, 1.0),
    (0.86, 0.93, 1.0),
    (0.90, 0.90, 0.92),
)

_PARTY_MIN_SATURATION: Final[float] = 0.9
# Turn a cover with a single color into a party palette that stays close to it.
_PARTY_HUE_SHIFTS: Final[tuple[float, ...]] = (0.0, 0.08, -0.08)
_VIVID_HUES: Final[tuple[float, ...]] = (
    0.0,
    0.07,
    0.15,
    0.25,
    0.33,
    0.42,
    0.5,
    0.56,
    0.62,
    0.7,
    0.76,
    0.88,
)


class VividHues:
    """Vivid colors in a random order, turned around the color wheel by a random amount."""

    def __init__(self, rng: random.Random) -> None:
        """
        Draw the turn; the order is drawn as far as it is used.

        :param rng: Random source.
        """
        self._rng = rng
        self._shift = rng.random()
        self._order: list[int] = []

    def wheel(self, peak: float) -> list[RGB]:
        """
        Return the colors in the order of the color wheel.

        :param peak: Their brightest part.
        """
        return at_peak([self._color(index) for index in range(len(_VIVID_HUES))], peak)

    def shuffled(self, peak: float) -> list[RGB]:
        """
        Return the colors in their random order.

        :param peak: Their brightest part.
        """
        count = len(_VIVID_HUES)
        return at_peak([self._color(self.index_at(place)) for place in range(count)], peak)

    def index_at(self, place: int) -> int:
        """
        Return the place on the wheel of a color in the random order, which never ends.

        :param place: The place in the random order.
        """
        count = len(_VIVID_HUES)
        while len(self._order) <= place:
            choices = list(range(count))
            if self._order:
                previous = self._order[-1]
                # never the same color twice in a row, nor one right next to it
                choices = [
                    index
                    for index in choices
                    if min((index - previous) % count, (previous - index) % count) > 1
                ]
            self._order.append(self._rng.choice(choices))
        return self._order[place]

    def _color(self, index: int) -> RGB:
        """Return a color of the wheel."""
        return colorsys.hsv_to_rgb((_VIVID_HUES[index] + self._shift) % 1.0, 1.0, 1.0)


def cycling_palette(cover: Mapping[str, Color], peak: float) -> list[RGB]:
    """
    Return cover colors to cycle through, each as different as possible from the one before.

    :param cover: The cover colors by name.
    :param peak: The brightest part of each color.
    """
    colors = _with_hue(_cover_colors(cover))
    if _count_hues(colors) >= 2:
        return _contrasting(at_peak(_ordered(colors), peak))
    # shades differ only a little on purpose, so similar ones stay in
    return at_peak(_ordered(_shades(_most_saturated(colors)) if colors else _NEUTRAL), peak)


def party_palette(cover: Mapping[str, Color], peak: float) -> list[RGB] | None:
    """
    Return the cover colors at full saturation, the lead color first.

    :param cover: The cover colors by name.
    :param peak: The brightest part of each color.
    :return: At least two shades, or None for a cover without any color.
    """
    colors = _with_hue(_cover_colors(cover))
    if not colors:
        return None
    if _count_hues(colors) >= 2:
        return at_peak(_ordered([_vivid(color) for color in colors]), peak)
    hue = colorsys.rgb_to_hsv(*_most_saturated(colors))[0]
    return at_peak(
        [colorsys.hsv_to_rgb((hue + shift) % 1.0, 1.0, 1.0) for shift in _PARTY_HUE_SHIFTS], peak
    )


def at_peak(colors: Sequence[RGB], peak: float) -> list[RGB]:
    """
    Scale colors so that the brightest part of each is the same; black stays black.

    :param colors: The colors.
    :param peak: The brightest part.
    """
    return [
        scale(color, peak / max(color)) if max(color) >= 1e-6 else (0.0, 0.0, 0.0)
        for color in colors
    ]


def _cover_colors(cover: Mapping[str, Color]) -> list[RGB]:
    """Return the different cover colors that are bright enough to show."""
    named = (cover[name] for name in _COVER_NAMES if name in cover)
    colors = dict.fromkeys((color.red, color.green, color.blue) for color in named)
    return [color for color in colors if max(color) >= _MIN_PEAK]


def _with_hue(colors: Sequence[RGB]) -> list[RGB]:
    """Return the colors that are more than white, grey or black."""
    return [color for color in colors if colorsys.rgb_to_hsv(*color)[1] >= _MIN_SATURATION]


def _most_saturated(colors: Sequence[RGB]) -> RGB:
    """Return the color with the highest saturation."""
    return max(colors, key=lambda color: colorsys.rgb_to_hsv(*color)[1])


def _vivid(color: RGB) -> RGB:
    """Return a color at full brightness with a high saturation."""
    hue, saturation, _ = colorsys.rgb_to_hsv(*color)
    return colorsys.hsv_to_rgb(hue, max(saturation, _PARTY_MIN_SATURATION), 1.0)


def _count_hues(colors: Sequence[RGB]) -> int:
    """Return how many different hues colors have; shades of one color count once."""
    if not colors:
        return 0
    hues = sorted(colorsys.rgb_to_hsv(*color)[0] for color in colors)
    count = 1 + sum(after - before > _DISTINCT_HUE for before, after in itertools.pairwise(hues))
    wraps = hues[0] + 1.0 - hues[-1] <= _DISTINCT_HUE
    return count - 1 if count > 1 and wraps else count


def _shades(color: RGB) -> list[RGB]:
    """Return shades of a single color."""
    hue, saturation, value = colorsys.rgb_to_hsv(*color)
    saturation = max(saturation, _SHADE_MIN)
    value = max(value, _SHADE_MIN)
    return [
        colorsys.hsv_to_rgb((hue + shift) % 1.0, min(1.0, saturation * part), value)
        for shift, part in _SHADES
    ]


def _ordered(colors: Sequence[RGB]) -> list[RGB]:
    """Return the most vivid color first, then always the one that differs most from the last."""
    remaining = list(colors)
    ordered = [max(remaining, key=lambda color: max(color) - min(color))]
    remaining.remove(ordered[0])
    while remaining:
        ordered.append(max(remaining, key=lambda color: distance(color, ordered[-1])))
        remaining.remove(ordered[-1])
    return ordered


def _contrasting(colors: Sequence[RGB]) -> list[RGB]:
    """Drop colors that repeat the one before, and dim ones that are close to it."""
    distinct = [colors[0]]
    for color in colors[1:]:
        if distance(distinct[-1], color) >= _SAME_COLOR:
            distinct.append(color)
    result = [distinct[0]]
    dimmed = False
    for before, color in itertools.pairwise(distinct):
        # never two in a row, which would only make them similar again
        dimmed = not dimmed and distance(before, color) < _SIMILAR_COLOR
        result.append(scale(color, _SIMILAR_DIM) if dimmed else color)
    return result
