"""The interface of a kind of output, which connects a protocol to the setup screens."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

if TYPE_CHECKING:
    from zeroconf.asyncio import AsyncServiceInfo

    from music_assistant.mass import MusicAssistant
    from music_assistant.models.setup_flow import SetupSession

    from ..engine.outputs import Driver


class OutputError(Exception):
    """An output can not be set up now; the message is a key of the `errors` in strings.json."""


class OutputSettings(Protocol):
    """What the user set for an output: a dataclass that can be stored as JSON."""

    __dataclass_fields__: ClassVar[dict[str, Any]]

    @property
    def title(self) -> str:
        """Return the name that the setup screens show for the output."""


@dataclass(frozen=True, slots=True)
class DriverContext:
    """
    What drivers can use of the zone they are for.

    :param mass: The Music Assistant server.
    :param zone_id: Identifies the zone, the same after a restart.
    :param zone_name: The name the user gave it.
    """

    mass: MusicAssistant
    zone_id: UUID
    zone_name: str

    @classmethod
    def of(cls, mass: MusicAssistant, instance_id: str, zone_name: str) -> DriverContext:
        """
        Return the context of a plugin instance.

        :param mass: The Music Assistant server.
        :param instance_id: The instance that runs the zone.
        :param zone_name: The name of the zone.
        """
        return cls(mass, uuid5(NAMESPACE_URL, f"light-controller:{instance_id}"), zone_name)


@dataclass(frozen=True, slots=True)
class Output[SettingsT: OutputSettings]:
    """
    An output of a zone.

    :param output_id: Identifies it within the zone, also after its settings change.
    :param kind: What sort of output it is.
    :param settings: What the user set for it.
    """

    output_id: str
    kind: OutputKind[SettingsT]
    settings: SettingsT

    @property
    def key_prefix(self) -> str:
        """Return what the keys of its lights start with."""
        return f"{self.output_id}/"


class OutputKind[SettingsT: OutputSettings](ABC):
    """One way to reach lights or other systems. To add a protocol, implement this and list it in `OUTPUT_KINDS`."""

    # Its name in stored settings and in strings.json.
    name: ClassVar[str]
    # The delay of its lights unless the user sets another.
    default_latency_ms: ClassVar[int] = 0
    # The app that knows where the lights really are, as the editor names it; empty when they are
    # only put on a row until the user places them.
    positions_from: ClassVar[str] = ""

    @abstractmethod
    def load(self, data: Mapping[str, Any]) -> SettingsT:
        """
        Return stored settings.

        :param data: The fields of the settings, as they come from JSON.
        """

    async def is_available(self, mass: MusicAssistant) -> bool:
        """
        Return whether an output of this kind can be added now.

        :param mass: The Music Assistant server.
        """
        return True

    @abstractmethod
    async def configure(
        self,
        session: SetupSession,
        current: SettingsT | None,
        others: Sequence[SettingsT],
        known: Sequence[SettingsT],
        zone_name: str,
    ) -> SettingsT:
        """
        Ask the user for the settings of an output.

        :param session: The setup session to show forms in.
        :param current: The settings to change, None for a new output.
        :param others: The other outputs of this kind in the zone.
        :param known: All outputs of this kind that are stored, in any zone.
        :param zone_name: The name of the zone, for suggestions.
        :raises OutputError: When there is nothing to set up.
        """

    def driver_key(self, output: Output[SettingsT]) -> object:
        """
        Return what outputs that must share one driver have in common.

        :param output: An output of this kind.
        """
        return output.output_id

    @abstractmethod
    async def create_driver(
        self, outputs: Sequence[Output[SettingsT]], context: DriverContext
    ) -> Driver:
        """
        Return a new driver, without contacting anything.

        Each of its lights needs a `Light.key` that starts with the `key_prefix` of its output, so
        that the user can place it.

        :param outputs: The outputs that share the driver, usually one.
        :param context: The zone it is for.
        """

    async def refreshed(self, settings: SettingsT, context: DriverContext) -> SettingsT:
        """
        Return the settings with what the device tells now, such as its lights and their places.

        :param settings: The settings of an output.
        :param context: The zone it is for.
        :raises Exception: When the device does not tell; the settings still hold.
        """
        return settings

    def leaves_behind(self, before: SettingsT, after: SettingsT) -> bool:
        """
        Return whether a change of settings asks for `removed` with the old ones.

        :param before: The settings until now.
        :param after: The new settings.
        """
        return False

    async def removed(  # noqa: B027 - most outputs leave nothing behind
        self, settings: SettingsT, context: DriverContext
    ) -> None:
        """
        Clean up after the user took an output away; its driver is closed by then.

        :param settings: The settings it had.
        :param context: The zone it was for.
        """

    def rediscovered(self, settings: SettingsT, service: AsyncServiceInfo) -> SettingsT:
        """
        Return the settings after a device announced itself, changed when it moved.

        :param settings: The settings of an output.
        :param service: What was announced on the network.
        """
        return settings
