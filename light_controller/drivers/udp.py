"""Sending datagrams."""

from __future__ import annotations

import asyncio
import logging
import socket
from collections.abc import Sequence
from typing import Final

from ..engine.outputs import Transport

LOGGER = logging.getLogger(__name__)

# Enough for a home network with a few routers between the server and the lights.
_MULTICAST_TTL: Final[int] = 8

type Datagram = tuple[str, bytes]


class UdpTransport(Transport[Sequence[Datagram]]):
    """Sends datagrams from one socket, each to a host of its own."""

    def __init__(self, port: int, *, interface: str | None = None) -> None:
        """
        Initialize the transport.

        :param port: The port to send to.
        :param interface: Address of the network interface to send multicast from; the system
            chooses one without it.
        """
        self._port = port
        self._interface = interface
        self._endpoint: asyncio.DatagramTransport | None = None
        # The addresses of host names, because a lookup would block.
        self._addresses: dict[str, str] = {}

    @property
    def is_open(self) -> bool:
        """Return whether the socket is open."""
        return self._endpoint is not None and not self._endpoint.is_closing()

    async def resolve(self, host: str) -> None:
        """
        Look a host up before datagrams are sent to it.

        :param host: Host name or address.
        :raises OSError: When it is unknown.
        """
        loop = asyncio.get_running_loop()
        found = await loop.getaddrinfo(host, self._port, family=socket.AF_INET)
        self._addresses[host] = str(found[0][4][0])

    async def open(self) -> None:
        """Open the socket."""
        if self.is_open:
            return
        endpoint, _ = await asyncio.get_running_loop().create_datagram_endpoint(
            _Protocol, family=socket.AF_INET
        )
        try:
            sock = endpoint.get_extra_info("socket")
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, _MULTICAST_TTL)
            if self._interface is not None:
                sock.setsockopt(
                    socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(self._interface)
                )
        except OSError:
            endpoint.close()
            raise
        self._endpoint = endpoint

    def send(self, payload: Sequence[Datagram]) -> None:
        """Send datagrams."""
        if self._endpoint is not None:
            for host, data in payload:
                self._endpoint.sendto(data, (self._addresses.get(host, host), self._port))

    async def close(self) -> None:
        """Close the socket once everything is sent."""
        endpoint, self._endpoint = self._endpoint, None
        if endpoint is not None:
            endpoint.close()


class _Protocol(asyncio.DatagramProtocol):
    """Logs trouble once; a device that is switched off answers every datagram with an error."""

    def __init__(self) -> None:
        """Initialize the protocol."""
        self._failed = False

    def error_received(self, exc: Exception) -> None:
        """Take in that a datagram did not get through."""
        if not self._failed:
            LOGGER.warning("Sending light data failed: %s", exc)
        self._failed = True
