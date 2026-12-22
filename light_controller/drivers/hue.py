"""What the two ways to stream to Hue lights share."""

from __future__ import annotations

import logging
from abc import abstractmethod
from collections.abc import Sequence
from typing import Final, Protocol

from hue_entertainment import LightColorCommand

from ..engine.color import Color
from ..engine.outputs import DriverCapabilities, OutputDriver
from .shared_line import SharedLine

LOGGER = logging.getLogger(__name__)

# The sessions send at the rate the lights take, always the newest frame.
_MAX_RATE_HZ: Final[float] = 30.0
DEFAULT_LATENCY_US: Final[int] = 20_000
_UINT16_MAX: Final[int] = 65_535


class HueSession(Protocol):
    """A stream of the Hue library."""

    @property
    def is_streaming(self) -> bool:
        """Return whether frames reach the lights."""

    def send(self, commands: list[LightColorCommand]) -> None:
        """Send a frame without blocking."""

    async def aclose(self) -> None:
        """Stop streaming and restore the lights."""


class HueDriver[SessionT: HueSession](OutputDriver):
    """Streams to Hue lights over a line that takes one stream at a time."""

    def __init__(
        self, name: str, channels: Sequence[int], *, latency_us: int = DEFAULT_LATENCY_US
    ) -> None:
        """
        Initialize the driver.

        :param name: Display name.
        :param channels: The channel id of each light, in their order.
        :param latency_us: Time until the lights show a frame.
        """
        self._name = name
        self._channels = tuple(channels)
        self._capabilities = DriverCapabilities(_MAX_RATE_HZ, latency_us)
        self._line: SharedLine | None = None
        self._session: SessionT | None = None

    @property
    def name(self) -> str:
        """Return the display name."""
        return self._name

    @property
    def capabilities(self) -> DriverCapabilities:
        """Return the rate and latency."""
        return self._capabilities

    @property
    def is_ready(self) -> bool:
        """Return whether the stream is up."""
        return self._session is not None and self._session.is_streaming

    async def start(self) -> None:
        """Take the line and stream; waits without failing while a newer stream has the line."""
        if self.is_ready:
            return
        if self._session is None:
            session, device = await self._make_session()
            line = SharedLine.to(device)
            self._line = line
            if not await line.take(self):
                return
            self._session = session
        await self._start_session(self._session)

    def send(self, colors: Sequence[Color]) -> None:
        """Send a frame."""
        if self._session is not None and self._session.is_streaming:
            self._session.send(
                [
                    LightColorCommand(
                        channel,
                        int(color.red * _UINT16_MAX),
                        int(color.green * _UINT16_MAX),
                        int(color.blue * _UINT16_MAX),
                    )
                    for channel, color in zip(self._channels, colors, strict=True)
                ]
            )

    async def close(self) -> None:
        """Stop streaming and restore the lights."""
        line, self._line = self._line, None
        if line is not None:
            line.leave(self)
            self._end_session(line)
            await line.settled()

    def on_line_lost(self) -> None:
        """Stop streaming, because a newer stream took the line."""
        LOGGER.info("'%s' makes way for another stream", self._name)
        if self._line is not None:
            self._end_session(self._line)

    @abstractmethod
    async def _make_session(self) -> tuple[SessionT, str]:
        """
        Return a new session that is not started, and the device whose line it needs.

        :raises Exception: When the lights can not be streamed to now.
        """

    @abstractmethod
    async def _start_session(self, session: SessionT) -> None:
        """
        Start a session, or start it again after its stream was lost.

        :raises Exception: When it did not work and the lights can be given back.
        """

    async def _stop_session(self, session: SessionT) -> None:
        """Close a session."""
        await session.aclose()

    def _end_session(self, line: SharedLine) -> None:
        """Close the session in the background."""
        session, self._session = self._session, None
        if session is not None:
            line.close(self._close_quietly(session))

    async def _close_quietly(self, session: SessionT) -> None:
        """Close a session, logging any trouble."""
        try:
            await self._stop_session(session)
        except Exception:
            LOGGER.exception("The stream to '%s' did not close cleanly", self._name)
