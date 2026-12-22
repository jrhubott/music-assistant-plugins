"""The Home Assistant that Music Assistant is connected to."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, Final, cast

if TYPE_CHECKING:
    from music_assistant.mass import MusicAssistant
    from music_assistant.providers.hass import HomeAssistantProvider

_COMMAND_TIMEOUT_S: Final[float] = 10.0


def connected_hass(mass: MusicAssistant) -> HomeAssistantProvider | None:
    """
    Return the Home Assistant plugin when it is connected; look it up again for every use.

    :param mass: The Music Assistant server.
    """
    hass = cast("HomeAssistantProvider | None", mass.get_provider("hass"))
    return hass if hass is not None and hass.hass.connected else None


async def send_command(hass: HomeAssistantProvider, command: str, **data: Any) -> Any:
    """
    Return what Home Assistant answers to a command.

    :param hass: The Home Assistant plugin.
    :param command: The type of the WebSocket command.
    :param data: Its other fields.
    """
    async with asyncio.timeout(_COMMAND_TIMEOUT_S):
        return await hass.hass.send_command(command, **data)
