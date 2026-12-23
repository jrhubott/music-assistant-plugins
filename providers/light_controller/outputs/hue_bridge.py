"""Entertainment areas of a Hue bridge."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, ClassVar, Final

from hue_entertainment import ColorMode, HueEntertainmentAPI
from hue_entertainment.models import EntertainmentArea, LightChannel
from music_assistant_models.config_entries import ConfigEntry, ConfigValueOption
from music_assistant_models.enums import ConfigEntryType

from music_assistant.models.setup_flow import StepExpiredError

from ..drivers.hue_bridge import HueBridge, HueBridgeDriver
from .base import DriverContext, Output, OutputError, OutputKind

if TYPE_CHECKING:
    from zeroconf.asyncio import AsyncServiceInfo

    from music_assistant.models.setup_flow import SetupSession

LOGGER = logging.getLogger(__name__)

# How this app shows up on the bridge.
_DEVICE_TYPE: Final[str] = "music_assistant#light_controller"
# A little longer than the bridge accepts new apps after its button was pressed.
_PAIR_TIMEOUT_S: Final[float] = 35.0
_ANSWER_TIMEOUT_S: Final[float] = 10.0
_NEW_BRIDGE: Final[str] = "new"

# Id, name and place of a channel.
type Channel = tuple[int, str, float, float, float]


@dataclass(frozen=True, slots=True)
class HueBridgeSettings:
    """
    An entertainment area and how to reach it.

    :param host: Address of the bridge.
    :param app_key: The key that names this app to the bridge.
    :param client_key: The secret the stream is encrypted with.
    :param bridge_id: The id the bridge announces itself with, empty when unknown.
    :param area_id: Id of the area.
    :param area_name: Name of the area.
    :param channels: Its lights as last seen, for when the bridge does not answer.
    :param color_mode: How colors are sent, one of the library's `ColorMode`.
    :param services: The id of the light behind each channel, which tells them apart for good;
        empty for an area that was stored without them.
    """

    host: str
    app_key: str = field(repr=False)
    client_key: str = field(repr=False)
    bridge_id: str = ""
    area_id: str = ""
    area_name: str = ""
    channels: tuple[Channel, ...] = ()
    color_mode: str = ColorMode.RGB.value
    services: tuple[str, ...] = ()

    @property
    def title(self) -> str:
        """Return the name of the area."""
        return self.area_name

    @property
    def area(self) -> EntertainmentArea:
        """Return the area as last seen."""
        services = self.services or ("",) * len(self.channels)
        channels = [
            LightChannel(channel_id, service, name, (x, y, z))
            for (channel_id, name, x, y, z), service in zip(self.channels, services, strict=True)
        ]
        return EntertainmentArea(self.area_id, self.area_name, channels)

    def with_area(self, area: EntertainmentArea) -> HueBridgeSettings:
        """
        Return the settings for an area.

        :param area: An area of the same bridge.
        """
        channels = tuple((c.channel_id, c.name, *c.position) for c in area.channels)
        return replace(
            self,
            area_id=area.id,
            area_name=area.name,
            channels=channels,
            services=tuple(c.service_id for c in area.channels),
        )

    def is_same_bridge(self, other: HueBridgeSettings) -> bool:
        """
        Return whether other settings are for the same bridge.

        :param other: The other settings.
        """
        if self.bridge_id and other.bridge_id:
            return self.bridge_id == other.bridge_id
        return self.host == other.host


class HueBridgeKind(OutputKind[HueBridgeSettings]):
    """An entertainment area of a paired bridge."""

    name: ClassVar[str] = "hue_bridge"
    default_latency_ms: ClassVar[int] = 20
    positions_from: ClassVar[str] = "Hue"

    def load(self, data: Mapping[str, Any]) -> HueBridgeSettings:
        """Return stored settings."""
        channels = tuple(tuple(channel) for channel in data["channels"])
        services = tuple(data.get("services", ()))
        return HueBridgeSettings(**{**data, "channels": channels, "services": services})

    async def configure(
        self,
        session: SetupSession,
        current: HueBridgeSettings | None,
        others: Sequence[HueBridgeSettings],
        known: Sequence[HueBridgeSettings],
        zone_name: str,
    ) -> HueBridgeSettings:
        """Pair with a bridge, or take one that is paired already, and ask for the area."""
        bridge = current or await _choose_bridge(session, others, known)
        error = ""
        while True:
            if bridge is None or error:
                bridge = await _pair(session, bridge.host if bridge else "", error)
            if any(bridge.is_same_bridge(other) for other in others):
                raise OutputError("bridge_in_use")
            try:
                areas = await session.progress_until(
                    _fetch_areas(bridge),
                    step_id="hue_areas",
                    text="loading",
                    expires_in=_ANSWER_TIMEOUT_S,
                )
            except Exception as err:  # noqa: BLE001 - pairing again helps with all of them
                LOGGER.debug("Could not read the areas of the Hue bridge: %s", err)
                error = "bridge_unreachable"
                continue
            areas = [area for area in areas if area.channels]
            if not areas:
                raise OutputError("no_hue_areas")
            return await _choose_area(session, bridge, areas)

    async def create_driver(
        self, outputs: Sequence[Output[HueBridgeSettings]], context: DriverContext
    ) -> HueBridgeDriver:
        """Return a driver for the area as last seen."""
        [output] = outputs
        bridge = output.settings
        return HueBridgeDriver(
            HueBridge(bridge.host, bridge.app_key, bridge.client_key),
            bridge.area,
            color_mode=ColorMode(bridge.color_mode),
            key_prefix=output.key_prefix,
        )

    async def refreshed(
        self, settings: HueBridgeSettings, context: DriverContext
    ) -> HueBridgeSettings:
        """Return the settings with the area as it is now."""
        async with asyncio.timeout(_ANSWER_TIMEOUT_S):
            areas = await _fetch_areas(settings)
        for area in areas:
            if area.id == settings.area_id and area.channels:
                return settings.with_area(area)
        raise LookupError(f"The area '{settings.area_name}' is gone")

    def rediscovered(
        self, settings: HueBridgeSettings, service: AsyncServiceInfo
    ) -> HueBridgeSettings:
        """Follow the bridge to its new address."""
        bridge_id = (service.properties.get(b"bridgeid") or b"").decode(errors="ignore")
        addresses = service.parsed_addresses()
        if not addresses or not bridge_id or bridge_id.lower() != settings.bridge_id:
            return settings
        # only a move: the bridge is still fine when its present address is announced as well
        return settings if settings.host in addresses else replace(settings, host=addresses[0])


async def _choose_bridge(
    session: SetupSession, others: Sequence[HueBridgeSettings], known: Sequence[HueBridgeSettings]
) -> HueBridgeSettings | None:
    """Offer the bridges that are paired already; None asks for a new one."""
    bridges: list[HueBridgeSettings] = []
    for bridge in known:
        # a zone can only use one area of a bridge
        if not any(bridge.is_same_bridge(other) for other in (*bridges, *others)):
            bridges.append(bridge)
    if not bridges:
        return None
    values = await session.form(
        [
            ConfigEntry(
                key="bridge",
                type=ConfigEntryType.STRING,
                value="0",
                options=[
                    *(
                        ConfigValueOption(str(index), title=bridge.host)
                        for index, bridge in enumerate(bridges)
                    ),
                    ConfigValueOption(_NEW_BRIDGE),
                ],
                expanded_options=True,
            )
        ],
        step_id="hue_bridge",
    )
    choice = str(values["bridge"])
    return bridges[int(choice)] if choice.isdigit() and int(choice) < len(bridges) else None


async def _pair(session: SetupSession, host: str, error: str) -> HueBridgeSettings:
    """Pair with a bridge."""
    while True:
        values = await session.form(
            [ConfigEntry(key="bridge_host", type=ConfigEntryType.STRING, value=host or None)],
            step_id="hue_pair",
            errors={"base": error} if error else None,
        )
        host = str(values["bridge_host"]).strip()
        api = HueEntertainmentAPI(host)
        try:
            keys = await session.progress_until(
                api.pair(device_type=_DEVICE_TYPE),
                step_id="hue_pairing",
                text="press_button",
                expires_in=_PAIR_TIMEOUT_S,
            )
        except StepExpiredError, TimeoutError:
            error = "button_not_pressed"
        except Exception as err:  # noqa: BLE001 - shown in the form
            error = str(err) or "bridge_unreachable"
        else:
            bridge_id = await _fetch_bridge_id(session, host)
            return HueBridgeSettings(host, keys["username"], keys["clientkey"], bridge_id)
        finally:
            await api.close()


async def _choose_area(
    session: SetupSession, bridge: HueBridgeSettings, areas: Sequence[EntertainmentArea]
) -> HueBridgeSettings:
    """Ask for an area and how to send colors to it."""
    by_id = {area.id: area for area in areas}
    values = await session.form(
        [
            ConfigEntry(
                key="area",
                type=ConfigEntryType.STRING,
                value=bridge.area_id if bridge.area_id in by_id else areas[0].id,
                options=[ConfigValueOption(area.id, title=area.name) for area in areas],
                validate=lambda value: value in by_id,
            ),
            ConfigEntry(
                key="color_mode",
                type=ConfigEntryType.STRING,
                value=bridge.color_mode,
                options=[ConfigValueOption(mode.value) for mode in ColorMode],
                validate=lambda value: value in {mode.value for mode in ColorMode},
                advanced=True,
            ),
        ],
        step_id="hue_area",
    )
    return replace(
        bridge.with_area(by_id[str(values["area"])]), color_mode=str(values["color_mode"])
    )


async def _fetch_areas(bridge: HueBridgeSettings) -> list[EntertainmentArea]:
    """Return the areas of a bridge."""
    api = HueEntertainmentAPI(bridge.host, bridge.app_key)
    try:
        return await api.get_entertainment_areas()
    finally:
        await api.close()


async def _fetch_bridge_id(session: SetupSession, host: str) -> str:
    """Return the id that a bridge announces itself with, empty when it does not tell."""
    # the library's get_bridge_id returns another id, which is not in the announcements
    url = f"{HueEntertainmentAPI(host).base_url}/api/config"
    try:
        async with (
            asyncio.timeout(_ANSWER_TIMEOUT_S),
            session.mass.http_session_no_ssl.get(url) as response,
        ):
            return str((await response.json())["bridgeid"]).lower()
    except Exception as err:  # noqa: BLE001 - only needed to follow it to a new address
        LOGGER.debug("Could not read the id of the Hue bridge: %s", err)
        return ""
