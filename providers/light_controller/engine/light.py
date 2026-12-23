"""A light as effects see it."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

# A place in the room (x, y, z), each -1.0 to 1.0.
type Position = tuple[float, float, float]


@dataclass(frozen=True, slots=True)
class Light:
    """
    One controllable point of light: a lamp, or a segment of one.

    :param name: Display name.
    :param position: Place in the room (x, y, z), each -1.0 to 1.0: left to right, back to
        front, floor to ceiling.
    :param key: Tells the light apart from all others of its zone, also after it was renamed or
        others came and went. Empty while that is not known.
    """

    name: str
    position: Position = (0.0, 0.0, 0.0)
    key: str = ""


def place_lights(lights: Iterable[Light], moved: Mapping[str, Position]) -> tuple[Light, ...]:
    """
    Return lights with those that the user moved in their new place.

    :param lights: The lights in the place their output gives them.
    :param moved: The places the user chose, by the key of the light.
    """
    return tuple(
        replace(light, position=moved[light.key]) if light.key and light.key in moved else light
        for light in lights
    )


def row_positions(count: int) -> list[Position]:
    """
    Return places on an evenly spaced row from left to right, for lights without known ones.

    :param count: Number of lights.
    """
    if count == 1:
        return [(0.0, 0.0, 0.0)]
    return [(2.0 * index / (count - 1) - 1.0, 0.0, 0.0) for index in range(count)]
