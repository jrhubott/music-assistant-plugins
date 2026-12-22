"""Creates drivers from settings, by the kind of output."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .driver import OutputDriver

type DriverFactory = Callable[[Mapping[str, Any]], OutputDriver]


class DriverRegistry:
    """Knows how to create each kind of driver."""

    def __init__(self) -> None:
        """Initialize an empty registry."""
        self._factories: dict[str, DriverFactory] = {}

    @property
    def kinds(self) -> tuple[str, ...]:
        """Return the kinds that can be created."""
        return tuple(self._factories)

    def register(self, kind: str, factory: DriverFactory) -> None:
        """
        Add a kind of driver.

        :param kind: Its name in the settings.
        :param factory: Creates the driver from its settings.
        :raises ValueError: When the kind exists already.
        """
        if kind in self._factories:
            raise ValueError(f"Output kind {kind!r} is already registered")
        self._factories[kind] = factory

    def create(self, kind: str, settings: Mapping[str, Any]) -> OutputDriver:
        """
        Return a new driver.

        :param kind: The kind of driver.
        :param settings: The settings of the output.
        :raises ValueError: When the kind is unknown.
        """
        if kind not in self._factories:
            raise ValueError(f"Unknown output kind {kind!r}")
        return self._factories[kind](settings)
