"""Where the lights are, as effects need it."""

from __future__ import annotations

import math
from collections.abc import Sequence
from itertools import pairwise

from ..light import Light

# Lights spread less than this along an axis count as being in one place.
_MIN_SPREAD = 0.3
_SAME_PLACE = 1e-3


class Room:
    """
    The layout of a fixed set of lights.

    :ivar count: Number of lights.
    :ivar ranks: The place of each light along the widest axis, from 0.
    :ivar radial: The distance of each light from the center, 0.0 to 1.0.
    :ivar gradient: The place of each light along the axis that spreads them best, 0.0 to 1.0.
    :ivar bottom_up: The indexes of the lights from low to high; in their own order when they
        hang at about the same height.
    """

    def __init__(self, lights: Sequence[Light]) -> None:
        """
        Work out the layout.

        :param lights: The lights, at least one.
        """
        positions = [light.position for light in lights]
        self.count = len(positions)
        self.ranks = _ranks(positions)
        self.radial = _radial(positions, self.ranks)
        across, across_gap = _along(positions, 0)
        height, height_gap = _along(positions, 2)
        use_across = across is not None and (height is None or across_gap >= height_gap)
        self.gradient = (across if use_across else height) or [0.0] * self.count
        order = range(self.count)
        self.bottom_up = sorted(order, key=height.__getitem__) if height else list(order)


def _ranks(positions: list[tuple[float, float, float]]) -> list[int]:
    """Return the place of each light along the widest axis."""
    spreads = [max(values) - min(values) for values in zip(*positions, strict=True)]
    axis = max(range(3), key=lambda index: spreads[index])
    order = list(range(len(positions)))
    if spreads[axis] > _SAME_PLACE:
        order.sort(key=lambda index: positions[index][axis])
    ranks = [0] * len(positions)
    for rank, index in enumerate(order):
        ranks[index] = rank
    return ranks


def _radial(positions: list[tuple[float, float, float]], ranks: list[int]) -> list[float]:
    """Return the distance of each light from the center."""
    count = len(positions)
    center = [sum(values) / count for values in zip(*positions, strict=True)]
    distances = [math.dist(position, center) for position in positions]
    furthest = max(distances)
    if furthest > _SAME_PLACE:
        return [distance / furthest for distance in distances]
    if count == 1:
        return [0.0]
    return [abs(2.0 * rank / (count - 1) - 1.0) for rank in ranks]


def _along(
    positions: list[tuple[float, float, float]], axis: int
) -> tuple[list[float] | None, float]:
    """Return the places along an axis, None when too close, and the smallest gap in between."""
    values = [position[axis] for position in positions]
    low = min(values)
    spread = max(values) - low
    if spread < _MIN_SPREAD:
        return None, 0.0
    ordered = sorted(values)
    gap = min(after - before for before, after in pairwise(ordered))
    return [(value - low) / spread for value in values], gap
