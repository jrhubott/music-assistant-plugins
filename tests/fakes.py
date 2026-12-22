"""Stand-ins for lights and networks."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence

from light_controller.engine.color import Color
from light_controller.engine.light import Light
from light_controller.engine.outputs import (
    DriverCapabilities,
    RgbEncoder,
    Transport,
    TransportDriver,
)


async def until(condition: Callable[[], object]) -> None:
    """Wait until a condition holds."""
    async with asyncio.timeout(5):
        while not condition():  # noqa: ASYNC110 - polls plain attributes
            await asyncio.sleep(0.002)


class FakeTransport(Transport[bytes]):
    """Records payloads and fails on demand."""

    def __init__(self) -> None:
        self.sent: list[bytes] = []
        self.opened = 0
        self.closed = 0
        self.open_failures = 0
        self.fail_sends = False
        self._open = False

    @property
    def is_open(self) -> bool:
        return self._open

    async def open(self) -> None:
        if self._open:
            return
        if self.open_failures:
            self.open_failures -= 1
            raise OSError("unreachable")
        self.opened += 1
        self._open = True

    def send(self, payload: bytes) -> None:
        if self.fail_sends:
            raise OSError("broken")
        self.sent.append(payload)

    async def close(self) -> None:
        if self._open:
            self.closed += 1
        self._open = False


class FakeDriver(TransportDriver[bytes]):
    """A driver of RGB lights on a fake transport."""

    def __init__(
        self,
        name: str = "fake",
        lights: int = 1,
        *,
        latency_us: int = 0,
        max_rate_hz: float = 1000.0,
    ) -> None:
        self.transport = FakeTransport()
        super().__init__(self.transport)
        self._name = name
        self._lights = tuple(Light(f"{name} {index}") for index in range(lights))
        self._capabilities = DriverCapabilities(max_rate_hz=max_rate_hz, latency_us=latency_us)
        self._encoder = RgbEncoder()

    @property
    def name(self) -> str:
        return self._name

    @property
    def lights(self) -> Sequence[Light]:
        return self._lights

    @property
    def capabilities(self) -> DriverCapabilities:
        return self._capabilities

    def _pack(self, colors: Sequence[Color]) -> bytes:
        return b"".join(self._encoder.encode(color) for color in colors)
