"""The music as DMX values on E1.31."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar
from uuid import uuid5

from music_assistant_models.config_entries import ConfigEntry
from music_assistant_models.enums import ConfigEntryType

from ..drivers.e131 import DEFAULT_PRIORITY, MAX_PRIORITY, MAX_UNIVERSE
from ..drivers.e131_music import MAX_ADDRESS, E131MusicDriver
from .base import DriverContext, Output, OutputKind
from .forms import FieldError, check_range, number, whole

if TYPE_CHECKING:
    from music_assistant.models.setup_flow import SetupSession


@dataclass(frozen=True, slots=True)
class E131MusicSettings:
    """
    Where the values go.

    :param name: Display name.
    :param host: The device to send to, empty for multicast.
    :param universe: The universe, away from that of most lights by default.
    :param address: The DMX address of the first value.
    :param priority: The priority among senders.
    """

    name: str
    host: str = ""
    universe: int = 100
    address: int = 1
    priority: int = DEFAULT_PRIORITY

    @property
    def title(self) -> str:
        """Return the name."""
        return self.name


class E131MusicKind(OutputKind[E131MusicSettings]):
    """Consoles and software that take E1.31 as input."""

    name: ClassVar[str] = "e131_music"

    def load(self, data: Mapping[str, Any]) -> E131MusicSettings:
        """Return stored settings."""
        return E131MusicSettings(**data)

    async def configure(
        self,
        session: SetupSession,
        current: E131MusicSettings | None,
        others: Sequence[E131MusicSettings],
        known: Sequence[E131MusicSettings],
        zone_name: str,
    ) -> E131MusicSettings:
        """Ask where the values go until that makes sense."""
        settings = current or E131MusicSettings(name="")
        errors: dict[str, str] = {}
        while True:
            values = await session.form(_entries(settings), step_id="e131_music", errors=errors)
            settings = E131MusicSettings(
                name=str(values["name"]).strip(),
                host=str(values["host"] or "").strip(),
                universe=whole(values["universe"]),
                address=whole(values["address"]),
                priority=whole(values["priority"]),
            )
            try:
                _check(settings, others)
            except FieldError as err:
                errors = {err.field: str(err)}
            else:
                return settings

    async def create_driver(
        self, outputs: Sequence[Output[E131MusicSettings]], context: DriverContext
    ) -> E131MusicDriver:
        """Return a driver."""
        [music] = [output.settings for output in outputs]
        return E131MusicDriver(
            music.name,
            universe=music.universe,
            # another sender than the lights of the zone, which count their own packets
            source_id=uuid5(context.zone_id, "music"),
            address=music.address,
            host=music.host or None,
            priority=music.priority,
        )


def _entries(settings: E131MusicSettings) -> list[ConfigEntry]:
    """Return the form."""
    return [
        ConfigEntry(
            key="name",
            type=ConfigEntryType.STRING,
            value=settings.name or None,
            translation_key="music_name",
        ),
        ConfigEntry(
            key="host", type=ConfigEntryType.STRING, required=False, value=settings.host or None
        ),
        number("universe", settings.universe, translation_key="music_universe"),
        number("address", settings.address, translation_key="music_address"),
        number("priority", settings.priority, advanced=True),
    ]


def _check(settings: E131MusicSettings, others: Sequence[E131MusicSettings]) -> None:
    """
    Refuse values that can not be sent.

    :raises FieldError: With what is wrong.
    """
    check_range("universe", settings.universe, 1, MAX_UNIVERSE)
    check_range("address", settings.address, 1, MAX_ADDRESS)
    check_range("priority", settings.priority, 0, MAX_PRIORITY)
    for other in others:
        if (other.host, other.universe) == (settings.host, settings.universe):
            raise FieldError("universe", f"'{other.name}' already uses this universe")
