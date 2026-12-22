"""A light as effects see it."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Light:
    """
    One controllable point of light: a lamp, or a segment of one.

    :param name: Display name.
    :param position: Place in the room (x, y, z), each -1.0 to 1.0: left to right, back to
        front, floor to ceiling.
    """

    name: str
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)


def row_positions(count: int) -> list[tuple[float, float, float]]:
    """
    Return places on an evenly spaced row from left to right, for lights without known ones.

    :param count: Number of lights.
    """
    if count == 1:
        return [(0.0, 0.0, 0.0)]
    return [(2.0 * index / (count - 1) - 1.0, 0.0, 0.0) for index in range(count)]
