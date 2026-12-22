"""Finds the Hue lamps and the Ziggurat server of ZHA, through the Home Assistant plugin."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, cast
from urllib.parse import urlsplit

from ..drivers.hue_zigbee import ZigbeeDevice, ZigbeeNetwork

if TYPE_CHECKING:
    from music_assistant.mass import MusicAssistant
    from music_assistant.providers.hass import HomeAssistantProvider

_COMMAND_TIMEOUT_S: Final[float] = 10.0
_RESOLVE_TIMEOUT_S: Final[float] = 2.0
_HUE_MANUFACTURERS: Final[tuple[str, ...]] = ("signify", "philips")
# Only lamps with Hue's entertainment cluster on their light endpoint can be streamed to.
_LIGHT_ENDPOINT: Final[str] = "11"
_ENTERTAINMENT_CLUSTER: Final[str] = "0xfc01"


class ZhaUnavailableError(Exception):
    """The Home Assistant plugin is not connected, or ZHA does not run on Ziggurat."""


@dataclass(frozen=True, slots=True)
class ZhaLamp:
    """
    A Hue lamp that can be streamed to.

    :param ieee: Its IEEE address, in lower case.
    :param name: Its name in Home Assistant.
    :param area: The name of its area, empty without one.
    """

    ieee: str
    name: str
    area: str = ""


class ZhaNetwork:
    """
    ZHA in the Home Assistant that Music Assistant is connected to.

    The Home Assistant plugin is looked up every time, because a reconnect reloads it.
    """

    def __init__(self, mass: MusicAssistant) -> None:
        """
        Initialize the lookup.

        :param mass: The Music Assistant server.
        """
        self._mass = mass

    async def find(self) -> ZigbeeNetwork:
        """
        Return the network and its devices as they are now.

        :raises ZhaUnavailableError: When there is no network to stream over.
        """
        hass = self._hass()
        url = await _ziggurat_url(hass)
        if url is None:
            raise ZhaUnavailableError("ZHA in Home Assistant does not run on Ziggurat")
        devices = {}
        for device in await _command(hass, "zha/devices"):
            if (nwk := _parse_nwk(device.get("nwk"))) is not None:
                ieee = str(device.get("ieee", "")).lower()
                devices[ieee] = ZigbeeDevice(nwk, _name_of(device))
        return ZigbeeNetwork(await self._reachable(hass, url), devices)

    async def is_available(self) -> bool:
        """Return whether there is a network to stream over."""
        try:
            return await _ziggurat_url(self._hass()) is not None
        except Exception:  # noqa: BLE001 - no answer means that it is not
            return False

    async def lamps(self) -> list[ZhaLamp]:
        """
        Return the lamps that can be streamed to, by area and name.

        :raises ZhaUnavailableError: When the Home Assistant plugin is not connected.
        """
        hass = self._hass()
        devices = await _command(hass, "zha/devices")
        areas = await hass.get_area_registry()
        lamps = [
            ZhaLamp(
                str(device["ieee"]).lower(),
                _name_of(device),
                area["name"] if (area := areas.get(device.get("area_id") or "")) else "",
            )
            for device in devices
            if _can_stream(device)
        ]
        return sorted(lamps, key=lambda lamp: (lamp.area.casefold(), lamp.name.casefold()))

    def _hass(self) -> HomeAssistantProvider:
        """Return the Home Assistant plugin."""
        hass = cast("HomeAssistantProvider | None", self._mass.get_provider("hass"))
        if hass is None or not hass.hass.connected:
            raise ZhaUnavailableError("The Home Assistant plugin is not connected")
        return hass

    async def _reachable(self, hass: HomeAssistantProvider, url: str) -> str:
        """Return the address of Ziggurat, on Home Assistant's host when its own is unknown."""
        # ZHA names it by its app host name, which only other apps can look up; the app has the
        # same port on the host of Home Assistant
        parts = urlsplit(url)
        if self._mass.running_as_hass_addon or not parts.hostname:
            return url
        if await self._resolves(parts.hostname) or (host := await _host_of(hass)) is None:
            return url
        if ":" in host:
            host = f"[{host}]"
        return parts._replace(
            netloc=host if parts.port is None else f"{host}:{parts.port}"
        ).geturl()

    async def _resolves(self, host: str) -> bool:
        """Return whether a host name can be looked up."""
        try:
            async with asyncio.timeout(_RESOLVE_TIMEOUT_S):
                await self._mass.loop.getaddrinfo(host, None)
        except OSError, TimeoutError:
            return False
        return True


async def _command(hass: HomeAssistantProvider, command: str) -> Any:
    """Return what Home Assistant answers to a command."""
    async with asyncio.timeout(_COMMAND_TIMEOUT_S):
        return await hass.hass.send_command(command)


async def _ziggurat_url(hass: HomeAssistantProvider) -> str | None:
    """Return the address of ZHA's Ziggurat server, None for another radio."""
    # These settings also hold the network key: read only the device path, and never log them.
    settings = await _command(hass, "zha/network/settings")
    device = settings.get("device") if isinstance(settings, dict) else None
    path = device.get("path") if isinstance(device, dict) else None
    return path if isinstance(path, str) and path.startswith(("ws://", "wss://")) else None


async def _host_of(hass: HomeAssistantProvider) -> str | None:
    """Return the host of Home Assistant."""
    try:
        urls = await _command(hass, "network/url")
    except Exception:  # noqa: BLE001 - the address of the plugin does as well
        urls = None
    internal = urls.get("internal") if isinstance(urls, dict) else None
    for url in (internal, hass.url):
        if isinstance(url, str) and (host := urlsplit(url).hostname):
            return host
    return None


def _can_stream(device: Mapping[str, Any]) -> bool:
    """Return whether a ZHA device is a Hue lamp that can be streamed to."""
    manufacturer = str(device.get("manufacturer") or "").lower()
    if not any(name in manufacturer for name in _HUE_MANUFACTURERS):
        return False
    if _parse_nwk(device.get("nwk")) is None or not device.get("ieee"):
        return False
    endpoints = (device.get("signature") or {}).get("endpoints") or {}
    clusters = (endpoints.get(_LIGHT_ENDPOINT) or {}).get("input_clusters") or ()
    has_cluster = _ENTERTAINMENT_CLUSTER in {str(cluster).lower() for cluster in clusters}
    return has_cluster and any(
        str(entity.get("entity_id", "")).startswith("light.")
        for entity in device.get("entities") or ()
    )


def _name_of(device: Mapping[str, Any]) -> str:
    """Return the name of a ZHA device: the one the user gave it, or else ZHA's."""
    return str(device.get("user_given_name") or device.get("name") or device.get("ieee"))


def _parse_nwk(value: object) -> int | None:
    """Return a network address given as a number or as text such as "0x1A2B"."""
    if isinstance(value, int):
        return value
    try:
        return int(value, 16) if isinstance(value, str) else None
    except ValueError:
        return None
