"""Publishes on MQTT through Home Assistant, so that no broker has to be set up here."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .hass import connected_hass, send_command

if TYPE_CHECKING:
    from music_assistant.mass import MusicAssistant


class MqttUnavailableError(Exception):
    """The Home Assistant plugin is not connected."""


class HassMqtt:
    """The MQTT integration of the Home Assistant that Music Assistant is connected to."""

    def __init__(self, mass: MusicAssistant) -> None:
        """
        Initialize the publisher.

        :param mass: The Music Assistant server.
        """
        self._mass = mass

    async def is_available(self) -> bool:
        """Return whether Home Assistant is connected and has MQTT running."""
        hass = connected_hass(self._mass)
        if hass is None:
            return False
        try:
            entries = await send_command(hass, "config_entries/get", domain="mqtt")
        except Exception:  # noqa: BLE001 - no answer means that it is not
            return False
        return any(entry.get("state") == "loaded" for entry in entries)

    async def publish(self, topic: str, payload: str) -> None:
        """
        Publish a message that the broker keeps, so that it survives a restart of Home Assistant.

        :param topic: The topic.
        :param payload: The message; an empty one removes what the broker kept.
        :raises Exception: When it did not get through.
        """
        hass = connected_hass(self._mass)
        if hass is None:
            raise MqttUnavailableError("The Home Assistant plugin is not connected")
        await send_command(
            hass,
            "call_service",
            domain="mqtt",
            service="publish",
            service_data={"topic": topic, "payload": payload, "retain": True},
        )
