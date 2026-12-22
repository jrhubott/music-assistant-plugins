"""The interface of an output driver, the one thing a new protocol has to implement."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass

from ..color import Color
from ..light import Light
from .transport import Transport


@dataclass(frozen=True, slots=True)
class DriverCapabilities:
    """
    What a driver can do; the zone adapts to this instead of knowing the protocol.

    :param max_rate_hz: Most frames per second to send.
    :param latency_us: Time from sending a frame until the lights show it.
    """

    max_rate_hz: float = 30.0
    latency_us: int = 0

    def __post_init__(self) -> None:
        """Check the values."""
        if self.max_rate_hz <= 0 or self.latency_us < 0:
            raise ValueError("max_rate_hz must be above 0 and latency_us 0 or more")


class OutputDriver(ABC):
    """Shows frames on a set of lights over one protocol."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Return the display name, for logs."""

    @property
    @abstractmethod
    def lights(self) -> Sequence[Light]:
        """Return the lights; the same ones for as long as the driver exists."""

    @property
    @abstractmethod
    def capabilities(self) -> DriverCapabilities:
        """Return what the driver can do; may change while it runs."""

    @property
    @abstractmethod
    def is_ready(self) -> bool:
        """Return whether frames reach the lights now."""

    @abstractmethod
    async def start(self) -> None:
        """
        Take the lights over; does nothing when they are.

        May return before the driver is ready when it has to wait, such as for lights that are in
        use. Until it is ready, and whenever it stops being ready, this is called again.

        :raises Exception: When it did not work; the caller closes the driver and tries again.
        """

    @abstractmethod
    def send(self, colors: Sequence[Color]) -> None:
        """
        Show colors; never blocks, and does nothing when the driver is not ready.

        :param colors: One color per light, in the order of `lights`.
        """

    @abstractmethod
    async def close(self) -> None:
        """Give the lights back as they were, where the protocol can; safe to call repeatedly."""


class TransportDriver[PayloadT](OutputDriver):
    """A driver that packs each frame into one payload for a `Transport`."""

    def __init__(self, transport: Transport[PayloadT]) -> None:
        """
        Initialize the driver.

        :param transport: What carries the payloads.
        """
        self._transport = transport

    @property
    def is_ready(self) -> bool:
        """Return whether the transport is open."""
        return self._transport.is_open

    async def start(self) -> None:
        """Open the transport."""
        await self._transport.open()

    def send(self, colors: Sequence[Color]) -> None:
        """Pack the colors and hand them to the transport."""
        if self._transport.is_open:
            self._transport.send(self._pack(colors))

    async def close(self) -> None:
        """Close the transport."""
        await self._transport.close()

    @abstractmethod
    def _pack(self, colors: Sequence[Color]) -> PayloadT:
        """
        Return the payload that shows the colors.

        :param colors: One color per light, in the order of `lights`.
        """
