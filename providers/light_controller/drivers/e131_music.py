"""The music as DMX values on E1.31, for lighting consoles and software such as QLC+."""

from __future__ import annotations

from typing import Final
from uuid import UUID

from ..engine.audio import MusicState
from ..engine.outputs import DriverCapabilities, MusicDriver
from ..engine.signals import SIGNALS
from .e131 import DEFAULT_PRIORITY, MAX_RATE_HZ, MAX_UNIVERSE, UNIVERSE_SIZE, E131Stream

# The last start address that leaves room for all signals.
MAX_ADDRESS: Final[int] = UNIVERSE_SIZE - len(SIGNALS) + 1


class E131MusicDriver(MusicDriver):
    """Sends `SIGNALS` on consecutive channels of one universe."""

    def __init__(  # noqa: PLR0913 - what the protocol lets a sender choose
        self,
        name: str,
        *,
        universe: int,
        source_id: UUID,
        address: int = 1,
        host: str | None = None,
        priority: int = DEFAULT_PRIORITY,
        latency_us: int = 0,
    ) -> None:
        """
        Initialize the driver.

        :param name: Display name, for logs.
        :param universe: The universe, 1 to 63999.
        :param source_id: Identifies this sender; no lights may be sent with the same one.
        :param address: The DMX address of the first signal.
        :param host: The device to send to; multicast without one.
        :param priority: 0 to 200; receivers follow the sender with the highest one.
        :param latency_us: How much earlier than heard the values must be sent.
        :raises ValueError: When a value is out of range.
        """
        if not 1 <= universe <= MAX_UNIVERSE:
            raise ValueError(f"The universe must be 1 to {MAX_UNIVERSE}")
        if not 1 <= address <= MAX_ADDRESS:
            raise ValueError(f"The address must be 1 to {MAX_ADDRESS}")
        super().__init__(DriverCapabilities(MAX_RATE_HZ, latency_us))
        self._name = name
        self._universe = universe
        self._first = address - 1
        self._stream = E131Stream(
            source_id, source_name="Light Controller music", host=host, priority=priority
        )

    @property
    def name(self) -> str:
        """Return the display name."""
        return self._name

    @property
    def is_ready(self) -> bool:
        """Return whether the stream is open."""
        return self._stream.is_open

    async def start(self) -> None:
        """Look the device up and start sending."""
        await self._stream.open()

    def publish(self, music: MusicState) -> None:
        """Send the signals."""
        if self.is_ready:
            self._stream.send(self._universe_of(bytes(signal.read(music) for signal in SIGNALS)))

    async def close(self) -> None:
        """Set everything to 0, tell receivers that the stream ends and stop sending."""
        await self._stream.close(self._universe_of(b""))

    def _universe_of(self, values: bytes) -> dict[int, bytes]:
        """Return the universe with the values at their address."""
        return {self._universe: (bytes(self._first) + values).ljust(UNIVERSE_SIZE, b"\0")}
