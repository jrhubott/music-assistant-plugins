"""Fixtures on E1.31."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Final

from music_assistant_models.config_entries import ConfigEntry, ConfigValueOption
from music_assistant_models.enums import ConfigEntryType

from ..drivers.e131 import (
    DEFAULT_PRIORITY,
    MAX_PRIORITY,
    MAX_UNIVERSE,
    UNIVERSE_SIZE,
    E131Driver,
    Fixture,
)
from ..engine.light import row_positions
from ..engine.outputs.encoders import ByteEncoder, DimmerEncoder, RgbEncoder, RgbwEncoder
from .base import DriverContext, Output, OutputKind

if TYPE_CHECKING:
    from music_assistant.models.setup_flow import SetupSession

_LAYOUTS: Final[dict[str, ByteEncoder]] = {
    **{order: RgbEncoder(order) for order in ("rgb", "rbg", "grb", "gbr", "brg", "bgr")},
    "rgbw": RgbwEncoder(),
    "dimmer": DimmerEncoder(),
}
# Every light costs time in each frame.
_MAX_FIXTURES: Final[int] = 512
_MAX_VALUE: Final[int] = 255


class _FieldError(ValueError):
    """A value that makes no sense."""

    def __init__(self, field: str, message: str) -> None:
        """
        Initialize the error.

        :param field: The key of the form field.
        :param message: What is wrong with it.
        """
        super().__init__(message)
        self.field = field


@dataclass(frozen=True, slots=True)
class E131Settings:
    """
    A row of the same fixtures, or a strip of pixels.

    :param name: Display name.
    :param host: The device to send to, empty for multicast.
    :param universe: The universe of the first one.
    :param address: The DMX start address of the first one.
    :param count: How many there are; those that do not fit go on in the next universe.
    :param layout: The color channels, one of `_LAYOUTS`.
    :param first_channel: The channel of a fixture that its color starts at.
    :param spacing: Channels from one fixture to the next, 0 when they follow each other.
    :param fixed: Other channels and their values, such as "1=255, 6=32".
    :param priority: The priority among senders.
    """

    name: str
    host: str = ""
    universe: int = 1
    address: int = 1
    count: int = 1
    layout: str = "rgb"
    first_channel: int = 1
    spacing: int = 0
    fixed: str = ""
    priority: int = DEFAULT_PRIORITY

    @property
    def title(self) -> str:
        """Return the name."""
        return self.name

    def fixtures(self) -> list[Fixture]:
        """
        Return the fixtures, on a row from left to right.

        :raises ValueError: When the settings do not make sense.
        """
        if not 1 <= self.count <= _MAX_FIXTURES:
            raise _FieldError("count", f"The number of lights must be 1 to {_MAX_FIXTURES}")
        encoder = _LAYOUTS[self.layout]
        fixed = _parse_fixed(self.fixed)
        channels = max(self.first_channel + encoder.size - 1, *fixed, 0)
        if self.spacing and self.spacing < channels:
            raise _FieldError(
                "spacing", f"The lights use {channels} channels, so they must be that far apart"
            )
        universe, address = self.universe, self.address
        fixtures = []
        for index, position in enumerate(row_positions(self.count), 1):
            if index > 1 and address + channels - 1 > UNIVERSE_SIZE:
                universe, address = universe + 1, 1
            name = f"{self.name} {index}" if self.count > 1 else self.name
            fixtures.append(
                Fixture(name, universe, address, encoder, self.first_channel, fixed, position)
            )
            address += self.spacing or channels
        return fixtures


class E131Kind(OutputKind[E131Settings]):
    """DMX fixtures and LED controllers that listen to E1.31."""

    name: ClassVar[str] = "e131"

    def load(self, data: Mapping[str, Any]) -> E131Settings:
        """Return stored settings."""
        return E131Settings(**data)

    async def configure(
        self,
        session: SetupSession,
        current: E131Settings | None,
        others: Sequence[E131Settings],
        known: Sequence[E131Settings],
    ) -> E131Settings:
        """Ask for the fixtures until they fit with the others."""
        settings = current or E131Settings(name="")
        errors: dict[str, str] = {}
        while True:
            values = await session.form(_entries(settings), step_id="e131", errors=errors)
            settings = E131Settings(
                name=str(values["name"]).strip(),
                host=str(values["host"] or "").strip(),
                universe=_whole(values["universe"]),
                address=_whole(values["address"]),
                count=_whole(values["count"]),
                layout=str(values["layout"]),
                first_channel=_whole(values["first_channel"]),
                spacing=_whole(values["spacing"]),
                fixed=str(values["fixed"] or "").strip(),
                priority=_whole(values["priority"]),
            )
            try:
                _check(settings, others)
            except _FieldError as err:
                errors = {err.field: str(err)}
            except ValueError as err:
                # what is left is about where the lights are in the universe
                errors = {"address": str(err)}
            else:
                return settings

    def driver_key(self, output: Output[E131Settings]) -> object:
        """Return the receiver, because outputs can share a universe there."""
        return output.settings.host, output.settings.priority

    async def create_driver(
        self, settings: Sequence[E131Settings], context: DriverContext
    ) -> E131Driver:
        """Return a driver for all fixtures on one receiver."""
        return E131Driver(
            ", ".join(row.name for row in settings),
            [fixture for row in settings for fixture in row.fixtures()],
            source_id=context.zone_id,
            host=settings[0].host or None,
            priority=settings[0].priority,
        )


def _entries(settings: E131Settings) -> list[ConfigEntry]:
    """Return the form for a row of fixtures."""

    def number(key: str, value: int, *, advanced: bool = False) -> ConfigEntry:
        return ConfigEntry(key=key, type=ConfigEntryType.INTEGER, value=value, advanced=advanced)

    return [
        ConfigEntry(key="name", type=ConfigEntryType.STRING, value=settings.name or None),
        ConfigEntry(
            key="host", type=ConfigEntryType.STRING, required=False, value=settings.host or None
        ),
        number("universe", settings.universe),
        number("address", settings.address),
        number("count", settings.count),
        ConfigEntry(
            key="layout",
            type=ConfigEntryType.STRING,
            value=settings.layout,
            options=[ConfigValueOption(layout) for layout in _LAYOUTS],
        ),
        number("first_channel", settings.first_channel, advanced=True),
        number("spacing", settings.spacing, advanced=True),
        ConfigEntry(
            key="fixed",
            type=ConfigEntryType.STRING,
            required=False,
            value=settings.fixed or None,
            advanced=True,
        ),
        number("priority", settings.priority, advanced=True),
    ]


def _check(settings: E131Settings, others: Sequence[E131Settings]) -> None:
    """
    Refuse fixtures that can not work together with the others of the zone.

    :raises ValueError: With what is wrong.
    """
    if settings.layout not in _LAYOUTS:
        raise _FieldError("layout", "Unknown color channels")
    if not 1 <= settings.universe <= MAX_UNIVERSE:
        raise _FieldError("universe", f"The universe must be 1 to {MAX_UNIVERSE}")
    if not 0 <= settings.priority <= MAX_PRIORITY:
        raise _FieldError("priority", f"The priority must be 0 to {MAX_PRIORITY}")
    if settings.first_channel < 1:
        raise _FieldError("first_channel", "Channels start at 1")
    fixtures = settings.fixtures()
    same_host = [other for other in others if other.host == settings.host]
    for other in same_host:
        if other.priority != settings.priority and {f.universe for f in fixtures} & {
            f.universe for f in other.fixtures()
        }:
            raise _FieldError(
                "priority", f"'{other.name}' uses the same universe with another priority"
            )
    E131Driver.check(
        [*fixtures, *(f for o in same_host for f in o.fixtures())], priority=settings.priority
    )


def _parse_fixed(text: str) -> dict[int, int]:
    """Return the values of fixed channels in a text such as "1=255, 6=32"."""
    fixed: dict[int, int] = {}
    for part in filter(None, (part.strip() for part in text.split(","))):
        channel, _, value = part.partition("=")
        if not channel.strip().isdecimal() or not value.strip().isdecimal():
            raise _FieldError("fixed", f"'{part}' must look like 1=255")
        if int(channel) < 1 or int(value) > _MAX_VALUE:
            raise _FieldError("fixed", f"'{part}': channels start at 1, values go up to 255")
        fixed[int(channel)] = int(value)
    return fixed


def _whole(value: object) -> int:
    """Return a number of a form."""
    return int(str(value))
