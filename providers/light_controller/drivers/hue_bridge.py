"""Lights in an entertainment area of a Hue bridge."""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final

from hue_entertainment import ColorMode, EntertainmentSession, HueEntertainmentAPI
from hue_entertainment.models import EntertainmentArea

from ..engine.light import Light
from .hue import DEFAULT_LATENCY_US, HueDriver
from .shared_line import SharedLine

LOGGER = logging.getLogger(__name__)

# The bridge needs a moment between the end of one stream and the start of the next.
_STALE_PAUSE_S: Final[float] = 1.0


@dataclass(frozen=True, slots=True)
class HueBridge:
    """
    A paired Hue bridge.

    :param host: Its address.
    :param app_key: The key that names this app to the bridge.
    :param client_key: The secret the stream is encrypted with.
    """

    host: str
    app_key: str = field(repr=False)
    client_key: str = field(repr=False)


class HueBridgeDriver(HueDriver[EntertainmentSession]):
    """Streams to an entertainment area. A bridge takes one stream at a time."""

    def __init__(
        self,
        bridge: HueBridge,
        area: EntertainmentArea,
        *,
        color_mode: ColorMode = ColorMode.RGB,
        latency_us: int = DEFAULT_LATENCY_US,
        key_prefix: str = "",
    ) -> None:
        """
        Initialize the driver.

        :param bridge: The bridge.
        :param area: The entertainment area, as the bridge describes it.
        :param color_mode: How colors are sent: raw for the widest range, or matched between
            models of lamps.
        :param latency_us: Time until the lights show a frame.
        :param key_prefix: What the keys of the lights start with.
        """
        super().__init__(
            area.name, [channel.channel_id for channel in area.channels], latency_us=latency_us
        )
        self._bridge = bridge
        self._area_id = area.id
        self._color_mode = color_mode
        self._lights = tuple(
            Light(channel.name, channel.position, key)
            for channel, key in zip(area.channels, _light_keys(area, key_prefix), strict=True)
        )
        self._starting: asyncio.Task[None] | None = None

    @property
    def lights(self) -> Sequence[Light]:
        """Return a light per channel of the area."""
        return self._lights

    async def is_free(self) -> bool:
        """Return whether the bridge has no stream, of this server or of another app."""
        if not SharedLine.to(self._device).is_free:
            return False
        api = HueEntertainmentAPI(self._bridge.host, self._bridge.app_key)
        try:
            # a bridge takes one stream, whatever its area
            areas = await api.get_entertainment_areas()
            statuses = [await api.get_entertainment_status(area.id) for area in areas]
            return all(status != "active" for status, _ in statuses)
        finally:
            await api.close()

    @property
    def _device(self) -> str:
        """Return what the line to the bridge is known by."""
        return f"hue bridge {self._bridge.host}"

    async def _make_session(self) -> tuple[EntertainmentSession, str]:
        """Return a session for the bridge."""
        bridge = self._bridge
        session = EntertainmentSession(
            bridge.host,
            bridge.app_key,
            bridge.client_key,
            idle_timeout=0,  # the zone decides when the stream ends
            color_mode=self._color_mode,
        )
        return session, self._device

    async def _start_session(self, session: EntertainmentSession) -> None:
        """Start the stream."""
        # A cancelled start would leave the bridge in entertainment mode, so it always finishes.
        self._starting = asyncio.create_task(self._activate(session))
        await asyncio.shield(self._starting)

    async def _stop_session(self, session: EntertainmentSession) -> None:
        """Stop the stream, once a start that still runs is over."""
        if self._starting is not None:
            await asyncio.wait({self._starting})
        await super()._stop_session(session)

    async def _activate(self, session: EntertainmentSession) -> None:
        """Clear what an earlier stream left behind, then start."""
        await self._clear_stale_stream()
        await session.start(self._area_id)

    async def _clear_stale_stream(self) -> None:
        """End entertainment mode when the area is still in it, or the bridge refuses a stream."""
        api = HueEntertainmentAPI(self._bridge.host, self._bridge.app_key)
        try:
            status, _ = await api.get_entertainment_status(self._area_id)
            if status == "active":
                LOGGER.info("Ending the stream that '%s' is still in", self._name)
                await api.stop_entertainment(self._area_id)
                await asyncio.sleep(_STALE_PAUSE_S)
        except Exception as err:  # noqa: BLE001 - only a precaution, the start tells what is wrong
            LOGGER.debug("Could not check the stream of '%s': %s", self._name, err)
        finally:
            await api.close()


def _light_keys(area: EntertainmentArea, prefix: str) -> list[str]:
    """Return a key per channel that outlives a new name and other lights that come and go."""
    # The bridge numbers the channels anew when an area changes, but a light keeps its service. The
    # parts of a gradient light share one, in a fixed order.
    seen: Counter[str] = Counter()
    keys = []
    for channel in area.channels:
        service = channel.service_id
        keys.append(f"{prefix}{area.id}/{service}/{seen[service]}" if service else "")
        seen[service] += 1
    return keys
