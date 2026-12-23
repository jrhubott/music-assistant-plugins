"""The music as a device in Home Assistant."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from music_assistant_models.config_entries import ConfigEntry
from music_assistant_models.enums import ConfigEntryType

from ..adapters.mqtt import HassMqtt
from ..drivers.home_assistant import HomeAssistantDriver, remove_device
from .base import DriverContext, Output, OutputError, OutputKind

if TYPE_CHECKING:
    from music_assistant.mass import MusicAssistant
    from music_assistant.models.setup_flow import SetupSession


@dataclass(frozen=True, slots=True)
class HomeAssistantSettings:
    """
    The device.

    :param name: Its name in Home Assistant.
    """

    name: str

    @property
    def title(self) -> str:
        """Return the name."""
        return self.name


class HomeAssistantKind(OutputKind[HomeAssistantSettings]):
    """Home Assistant, when it has MQTT."""

    name: ClassVar[str] = "home_assistant"

    def load(self, data: Mapping[str, Any]) -> HomeAssistantSettings:
        """Return stored settings."""
        return HomeAssistantSettings(**data)

    async def is_available(self, mass: MusicAssistant) -> bool:
        """Return whether Home Assistant can take the device."""
        return await HassMqtt(mass).is_available()

    async def configure(
        self,
        session: SetupSession,
        current: HomeAssistantSettings | None,
        others: Sequence[HomeAssistantSettings],
        known: Sequence[HomeAssistantSettings],
        zone_name: str,
    ) -> HomeAssistantSettings:
        """Ask for the name of the device."""
        if others:
            raise OutputError("home_assistant_in_use")
        values = await session.form(
            [
                ConfigEntry(
                    key="name",
                    type=ConfigEntryType.STRING,
                    value=current.name if current else None,
                    translation_key="device_name",
                )
            ],
            step_id="home_assistant",
        )
        return HomeAssistantSettings(str(values["name"]).strip())

    async def create_driver(
        self, outputs: Sequence[Output[HomeAssistantSettings]], context: DriverContext
    ) -> HomeAssistantDriver:
        """Return a driver."""
        [device] = [output.settings for output in outputs]
        return HomeAssistantDriver(device.name, _device_id(context), HassMqtt(context.mass).publish)

    async def removed(self, settings: HomeAssistantSettings, context: DriverContext) -> None:
        """Take the device out of Home Assistant."""
        await remove_device(_device_id(context), HassMqtt(context.mass).publish)


def _device_id(context: DriverContext) -> str:
    """Return what identifies the device of a zone."""
    return f"light_controller_{context.zone_id.hex}"
