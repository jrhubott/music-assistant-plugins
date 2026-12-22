"""The color type shared by effects, frame stages and encoders."""

from __future__ import annotations

import colorsys
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Color:
    """An RGB color, each part 0.0 to 1.0."""

    red: float = 0.0
    green: float = 0.0
    blue: float = 0.0

    @classmethod
    def from_hsv(cls, hue: float, saturation: float, value: float) -> Color:
        """
        Return the color for a hue, saturation and value.

        :param hue: Position on the color wheel, 0.0 to 1.0.
        :param saturation: 0.0 (white) to 1.0.
        :param value: Brightness, 0.0 to 1.0.
        """
        return cls(*colorsys.hsv_to_rgb(hue % 1.0, saturation, value))

    @property
    def peak(self) -> float:
        """Return the brightest of the three parts."""
        return max(self.red, self.green, self.blue)

    @property
    def luminance(self) -> float:
        """Return how bright the color looks, 0.0 to 1.0."""
        return 0.2126 * self.red + 0.7152 * self.green + 0.0722 * self.blue

    def scaled(self, factor: float) -> Color:
        """
        Return the color at another brightness, with the same hue; parts stop at 1.0.

        :param factor: What to multiply each part by, 0.0 or more.
        """
        return Color(
            min(1.0, self.red * factor),
            min(1.0, self.green * factor),
            min(1.0, self.blue * factor),
        )

    def at_full(self) -> Color:
        """Return the color as bright as its hue allows; black stays black."""
        return self.scaled(1.0 / self.peak) if self.peak > 0 else self


BLACK = Color()
