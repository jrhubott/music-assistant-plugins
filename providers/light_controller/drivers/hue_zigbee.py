"""Hue lamps on a Zigbee network that Ziggurat runs, without a Hue bridge."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass

from hue_entertainment import (
    LightsBusyError,
    ZigbeeEntertainmentSession,
    ZigbeeLight,
    ZigguratError,
)

from ..engine.light import Light, row_positions
from .hue import DEFAULT_LATENCY_US, HueDriver
from .shared_line import SharedLine

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ZigbeeDevice:
    """
    A device as the network knows it now.

    :param nwk: Its network address, which can change.
    :param name: Display name.
    """

    nwk: int
    name: str


@dataclass(frozen=True, slots=True)
class ZigbeeNetwork:
    """
    How to reach a Zigbee network.

    :param url: Websocket address of its Ziggurat server.
    :param devices: The devices on it by IEEE address, in lower case.
    """

    url: str
    devices: Mapping[str, ZigbeeDevice]


@dataclass(frozen=True, slots=True)
class HueLamp:
    """
    A lamp to stream to.

    :param ieee: Its IEEE address, in lower case.
    :param name: Display name.
    :param zones: Parts with a color of their own, more than 1 only for gradient lamps.
    """

    ieee: str
    name: str
    zones: int = 1


class LampsMissingError(Exception):
    """None of the lamps is on the network."""


class HueZigbeeDriver(HueDriver[ZigbeeEntertainmentSession]):
    """Streams to lamps over Zigbee. A network takes one stream at a time."""

    def __init__(  # noqa: PLR0913 - the network, and what to know about the lamps
        self,
        name: str,
        lamps: Sequence[HueLamp],
        find_network: Callable[[], Awaitable[ZigbeeNetwork]],
        *,
        positions: Sequence[tuple[float, float, float]] | None = None,
        latency_us: int = DEFAULT_LATENCY_US,
        key_prefix: str = "",
    ) -> None:
        """
        Initialize the driver.

        :param name: Display name.
        :param lamps: The lamps, at least one.
        :param find_network: Looks the network up; raises when there is none.
        :param positions: The place of each zone of each lamp in turn; a row without them.
        :param latency_us: Time until the lights show a frame.
        :param key_prefix: What the keys of the lights start with.
        """
        self._zones = [(lamp, zone) for lamp in lamps for zone in range(lamp.zones)]
        super().__init__(name, range(len(self._zones)), latency_us=latency_us)
        self._find_network = find_network
        self._lights = tuple(
            Light(
                lamp.name if lamp.zones == 1 else f"{lamp.name} {zone + 1}",
                position,
                f"{key_prefix}{lamp.ieee}/{zone}",
            )
            for (lamp, zone), position in zip(
                self._zones, positions or row_positions(len(self._zones)), strict=True
            )
        )
        # the session that streamed and has the state to give back to its lamps
        self._engaged: ZigbeeEntertainmentSession | None = None
        self._is_waiting = False

    @property
    def lights(self) -> Sequence[Light]:
        """Return a light per zone."""
        return self._lights

    async def is_free(self) -> bool:
        """Return whether this server has no stream; lamps that another app uses are never taken."""
        return SharedLine.to(_device(await self._find_network())).is_free

    async def _make_session(self) -> tuple[ZigbeeEntertainmentSession, str]:
        """Return a session for the lamps that are on the network."""
        network = await self._find_network()
        lights = [
            ZigbeeLight(channel, lamp.ieee, device.nwk, lamp.name, zone)
            for channel, (lamp, zone) in enumerate(self._zones)
            if (device := network.devices.get(lamp.ieee)) is not None
        ]
        if not lights:
            raise LampsMissingError("None of the lamps is on the Zigbee network")
        found = {light.ieee for light in lights}
        if missing := {lamp.name for lamp, _ in self._zones if lamp.ieee not in found}:
            LOGGER.warning(
                "Lamps of '%s' that are not on the network: %s",
                self._name,
                ", ".join(sorted(missing)),
            )
        session = ZigbeeEntertainmentSession(network.url, lights, idle_timeout=0)
        return session, _device(network)

    async def _start_session(self, session: ZigbeeEntertainmentSession) -> None:
        """Start the stream; waits without failing for lamps in use and for a lost network."""
        try:
            await session.start()
        except LightsBusyError as err:
            self._wait(str(err))
        except ZigguratError as err:
            if self._engaged is not session:
                raise
            # closing the session now would lose the state its lamps had before the stream
            self._wait(str(err))
        else:
            self._engaged = session
            self._is_waiting = False

    async def _stop_session(self, session: ZigbeeEntertainmentSession) -> None:
        """Stop the stream and restore the lamps."""
        if self._engaged is session:
            self._engaged = None
        self._is_waiting = False
        await super()._stop_session(session)

    def _wait(self, reason: str) -> None:
        """Log once why the stream is not up."""
        if not self._is_waiting:
            LOGGER.info("Waiting to stream to '%s': %s", self._name, reason)
        self._is_waiting = True


def _device(network: ZigbeeNetwork) -> str:
    """Return what the line to a network is known by."""
    return f"zigbee {network.url}"
