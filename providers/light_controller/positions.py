"""The places the user gave to lights, as they are stored."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Mapping
from typing import Any

from .engine.light import Position

LOGGER = logging.getLogger(__name__)


def read_position(value: Any) -> Position:
    """
    Return a place in the room.

    :param value: Three numbers from -1.0 to 1.0, as they come from JSON.
    :raises ValueError: When it is something else.
    """
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError("A position is a list of three numbers")
    for part in value:
        if isinstance(part, bool) or not isinstance(part, int | float) or not math.isfinite(part):
            raise ValueError("A position is a list of three numbers")
        if not -1.0 <= part <= 1.0:
            raise ValueError("The parts of a position go from -1 to 1")
    x, y, z = (round(float(part), 4) for part in value)
    return x, y, z


def dump_positions(positions: Mapping[str, Position]) -> str:
    """
    Return places as text.

    :param positions: The places by the key of the light.
    """
    return json.dumps(dict(sorted(positions.items())))


def load_positions(text: str) -> dict[str, Position]:
    """
    Return the places in a text of `dump_positions`, without any that make no sense.

    :param text: The text, empty for no places.
    """
    try:
        stored = json.loads(text or "{}")
    except ValueError:
        stored = None
    if not isinstance(stored, dict):
        LOGGER.warning("The stored positions of the lights can not be read")
        return {}
    positions = {}
    for key, value in stored.items():
        try:
            positions[key] = read_position(value)
        except ValueError:
            LOGGER.warning("Left out a stored position that makes no sense")
    return positions
