"""How one color becomes what a light understands."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..color import Color


def _byte(level: float) -> int:
    """Return a level of 0.0 to 1.0 as 0 to 255."""
    return round(max(0.0, min(1.0, level)) * 255)


class ColorEncoder[EncodedT](ABC):
    """Converts a color to the format of one kind of light."""

    @abstractmethod
    def encode(self, color: Color) -> EncodedT:
        """
        Return the color in the format of the light.

        :param color: The color to show.
        """


class ByteEncoder(ColorEncoder[bytes]):
    """An encoder for lights that take one byte per control channel, such as DMX fixtures."""

    @property
    @abstractmethod
    def size(self) -> int:
        """Return the number of control channels of one light."""


class RgbEncoder(ByteEncoder):
    """Red, green and blue channels, in any order."""

    def __init__(self, order: str = "rgb") -> None:
        """
        Initialize the encoder.

        :param order: The order of the channels, such as "grb".
        """
        if sorted(order) != ["b", "g", "r"]:
            raise ValueError("order must hold r, g and b once each")
        self._order = tuple("rgb".index(part) for part in order)

    @property
    def size(self) -> int:
        """Return 3."""
        return 3

    def encode(self, color: Color) -> bytes:
        """Return the three channels."""
        parts = (color.red, color.green, color.blue)
        return bytes(_byte(parts[index]) for index in self._order)


class RgbwEncoder(ByteEncoder):
    """Red, green, blue and white channels; the white in a color moves to the white channel."""

    @property
    def size(self) -> int:
        """Return 4."""
        return 4

    def encode(self, color: Color) -> bytes:
        """Return the four channels."""
        white = min(color.red, color.green, color.blue)
        return bytes(
            _byte(level)
            for level in (color.red - white, color.green - white, color.blue - white, white)
        )


class DimmerEncoder(ByteEncoder):
    """A single brightness channel."""

    @property
    def size(self) -> int:
        """Return 1."""
        return 1

    def encode(self, color: Color) -> bytes:
        """Return the brightest part of the color, so that a pure blue still lights up fully."""
        return bytes((_byte(color.peak),))
