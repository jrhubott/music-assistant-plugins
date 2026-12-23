"""
Lights on E1.31 (streaming ACN), which carries DMX over the network.

For lighting consoles, DMX nodes and LED controllers such as WLED. Only sending is supported.
"""

from __future__ import annotations

import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import ClassVar, Final
from uuid import UUID
from weakref import WeakSet

from ..engine.color import BLACK, Color
from ..engine.light import Light, Position
from ..engine.outputs import DriverCapabilities, OutputDriver
from ..engine.outputs.encoders import ByteEncoder, RgbEncoder
from .udp import UdpTransport

PORT: Final[int] = 5568
UNIVERSE_SIZE: Final[int] = 512
MAX_UNIVERSE: Final[int] = 63_999
MAX_PRIORITY: Final[int] = 200
DEFAULT_PRIORITY: Final[int] = 100

# DMX itself manages 44 full universes per second.
MAX_RATE_HZ: Final[float] = 40.0
# How often the end of a stream is sent, because datagrams can get lost.
_TERMINATIONS: Final[int] = 3

_ROOT: Final = struct.Struct("!HH12sHI16s")
_FRAMING: Final = struct.Struct("!HI64sBHBBH")
_DMP: Final = struct.Struct("!HBBHHHB")
_ACN_ID: Final[bytes] = b"ASC-E1.17"
_VECTOR_DATA: Final[int] = 0x00000004
_VECTOR_PACKET: Final[int] = 0x00000002
_VECTOR_SET_PROPERTY: Final[int] = 0x02
_ADDRESS_TYPE: Final[int] = 0xA1
_TERMINATED: Final[int] = 0x40
# The preamble, postamble and id come before the part whose length is given.
_UNCOUNTED: Final[int] = 16


@dataclass(frozen=True, slots=True)
class Fixture:
    """
    A light on a DMX universe.

    :param name: Display name.
    :param universe: The universe, 1 to 63999.
    :param address: Its DMX start address, 1 to 512.
    :param encoder: Turns a color into the values of its color channels.
    :param first_channel: The channel of the fixture that the color starts at, 1 for the first.
    :param fixed: Values, 0 to 255, for other channels of the fixture by number, such as a master
        dimmer or a shutter that must be open.
    :param position: Place in the room, as for `Light`.
    :param key: What tells it apart, as for `Light`.
    """

    name: str
    universe: int
    address: int
    encoder: ByteEncoder = field(default_factory=RgbEncoder)
    first_channel: int = 1
    fixed: Mapping[int, int] = field(default_factory=dict)
    position: Position = (0.0, 0.0, 0.0)
    key: str = ""

    def __post_init__(self) -> None:
        """Check that the fixture fits in its universe and does not contradict itself."""
        if not 1 <= self.universe <= MAX_UNIVERSE:
            raise ValueError(f"'{self.name}': the universe must be 1 to {MAX_UNIVERSE}")
        if min(self.address, self.first_channel, *self.fixed) < 1:
            raise ValueError(f"'{self.name}': addresses and channels start at 1")
        if self.slots[-1] >= UNIVERSE_SIZE:
            raise ValueError(f"'{self.name}': goes past the end of its universe")
        if len(set(self.slots)) < len(self.slots):
            raise ValueError(f"'{self.name}': a fixed channel is also a color channel")
        if not all(0 <= value <= 255 for value in self.fixed.values()):
            raise ValueError(f"'{self.name}': fixed values must be 0 to 255")

    @property
    def color_slot(self) -> int:
        """Return where in the universe the color starts, from 0."""
        return self.address + self.first_channel - 2

    @property
    def slots(self) -> list[int]:
        """Return the places in the universe that the fixture uses, from 0 and in order."""
        color = range(self.color_slot, self.color_slot + self.encoder.size)
        return sorted([*color, *(self.address + channel - 2 for channel in self.fixed)])


class E131Stream:
    """Sends whole universes to one receiver, or to everyone who listens to them."""

    def __init__(
        self,
        source_id: UUID,
        *,
        source_name: str = "Light Controller",
        host: str | None = None,
        interface: str | None = None,
        priority: int = DEFAULT_PRIORITY,
    ) -> None:
        """
        Initialize the stream.

        :param source_id: Identifies this sender; keep it the same across restarts. Two streams with
            the same id must not send the same universe.
        :param source_name: The name that consoles show for this sender.
        :param host: The device to send to; without one every universe goes to its multicast
            group.
        :param interface: Address of the network interface for multicast.
        :param priority: 0 to 200; receivers follow the sender with the highest one.
        :raises ValueError: When the priority is out of range.
        """
        if not 0 <= priority <= MAX_PRIORITY:
            raise ValueError(f"The priority must be 0 to {MAX_PRIORITY}")
        self._transport = UdpTransport(PORT, interface=interface)
        self._host = host
        self._source_id = source_id.bytes
        self._source_name = _utf8(source_name, 63)
        self._priority = priority
        # the next sequence number of each universe
        self._sequences: dict[int, int] = {}

    @property
    def is_open(self) -> bool:
        """Return whether universes can be sent."""
        return self._transport.is_open

    async def open(self) -> None:
        """Look the device up and open the connection."""
        if self._host is not None:
            await self._transport.resolve(self._host)
        await self._transport.open()

    def send(self, universes: Mapping[int, bytes], *, is_last: bool = False) -> None:
        """
        Send a packet for each universe.

        :param universes: All values of each universe. Always full ones, because some receivers
            take nothing else.
        :param is_last: Tell receivers that the stream ends.
        """
        options = _TERMINATED if is_last else 0
        self._transport.send(
            [
                (self._host or multicast_group(universe), self._packet(universe, slots, options))
                for universe, slots in universes.items()
            ]
        )

    async def close(self, final: Mapping[int, bytes]) -> None:
        """
        Tell receivers that the stream ends and close the connection; safe to call repeatedly.

        :param final: The values to leave behind, because many receivers hold the last ones.
        """
        if self.is_open:
            self.send(final)
            for _ in range(_TERMINATIONS):
                self.send(final, is_last=True)
        await self._transport.close()

    def _packet(self, universe: int, slots: bytes, options: int) -> bytes:
        """Return the packet with the values of a universe."""
        sequence = self._sequences.get(universe, 0)
        self._sequences[universe] = (sequence + 1) % 256
        dmp_size = _DMP.size + len(slots)
        framing_size = _FRAMING.size + dmp_size
        root_size = _ROOT.size + framing_size - _UNCOUNTED
        return b"".join(
            (
                _ROOT.pack(0x10, 0, _ACN_ID, _length(root_size), _VECTOR_DATA, self._source_id),
                _FRAMING.pack(
                    _length(framing_size),
                    _VECTOR_PACKET,
                    self._source_name,
                    self._priority,
                    0,  # no synchronization
                    sequence,
                    options,
                    universe,
                ),
                # the values follow a start code of 0, for dimmers
                _DMP.pack(
                    _length(dmp_size), _VECTOR_SET_PROPERTY, _ADDRESS_TYPE, 0, 1, len(slots) + 1, 0
                ),
                slots,
            )
        )


class E131Driver(OutputDriver):
    """Sends fixtures their colors, one packet per universe and frame."""

    _all: ClassVar[WeakSet[E131Driver]] = WeakSet()

    def __init__(  # noqa: PLR0913 - what the protocol lets a sender choose
        self,
        name: str,
        fixtures: Sequence[Fixture],
        *,
        source_id: UUID,
        source_name: str = "Light Controller",
        host: str | None = None,
        interface: str | None = None,
        priority: int = DEFAULT_PRIORITY,
        latency_us: int = 0,
    ) -> None:
        """
        Initialize the driver.

        :param name: Display name, for logs.
        :param fixtures: The lights, at least one.
        :param source_id: Identifies this sender; keep it the same across restarts.
        :param source_name: The name that consoles show for this sender.
        :param host: The device to send to; without one every universe goes to its multicast
            group.
        :param interface: Address of the network interface for multicast.
        :param priority: 0 to 200; receivers follow the sender with the highest one.
        :param latency_us: Time until the lights show a frame.
        :raises ValueError: When fixtures overlap or a value is out of range.
        """
        self.check(fixtures, priority=priority)
        super().__init__(DriverCapabilities(MAX_RATE_HZ, latency_us))
        self._stream = E131Stream(
            source_id,
            source_name=source_name,
            host=host,
            interface=interface,
            priority=priority,
        )
        self._name = name
        self._fixtures = tuple(fixtures)
        self._lights = tuple(
            Light(fixture.name, fixture.position, fixture.key) for fixture in fixtures
        )
        self._targets = {(host, fixture.universe) for fixture in fixtures}
        self._all.add(self)

    @staticmethod
    def check(fixtures: Sequence[Fixture], *, priority: int) -> None:
        """
        Check that a driver can be made.

        :param fixtures: The lights.
        :param priority: The priority among senders.
        :raises ValueError: When fixtures overlap or a value is out of range.
        """
        if not fixtures:
            raise ValueError("At least one fixture is needed")
        if not 0 <= priority <= MAX_PRIORITY:
            raise ValueError(f"The priority must be 0 to {MAX_PRIORITY}")
        _check_overlap(fixtures)

    @property
    def name(self) -> str:
        """Return the display name."""
        return self._name

    @property
    def lights(self) -> Sequence[Light]:
        """Return a light per fixture."""
        return self._lights

    @property
    def is_ready(self) -> bool:
        """Return whether the stream is open."""
        return self._stream.is_open

    async def is_free(self) -> bool:
        """Return whether no other zone sends these universes now."""
        return not any(
            other.is_ready and self._targets & other._targets  # noqa: SLF001
            for other in self._all
            if other is not self
        )

    async def start(self) -> None:
        """Look the device up and start sending."""
        await self._stream.open()

    def send(self, colors: Sequence[Color]) -> None:
        """Send the colors."""
        if self.is_ready:
            self._stream.send(self._universes(colors))

    async def close(self) -> None:
        """Turn the lights off, tell receivers that the stream ends and stop sending."""
        await self._stream.close(self._universes([BLACK] * len(self._fixtures)))

    def _universes(self, colors: Sequence[Color]) -> dict[int, bytes]:
        """Return the values of each universe."""
        universes = {fixture.universe: bytearray(UNIVERSE_SIZE) for fixture in self._fixtures}
        for fixture, color in zip(self._fixtures, colors, strict=True):
            slots = universes[fixture.universe]
            for channel, value in fixture.fixed.items():
                slots[fixture.address + channel - 2] = value
            start = fixture.color_slot
            slots[start : start + fixture.encoder.size] = fixture.encoder.encode(color)
        return {universe: bytes(slots) for universe, slots in universes.items()}


def multicast_group(universe: int) -> str:
    """
    Return the address that receivers of a universe listen on.

    :param universe: The universe.
    """
    return f"239.255.{universe >> 8}.{universe & 0xFF}"


def _length(size: int) -> int:
    """Return the length field of a layer, with its fixed flags."""
    return 0x7000 | size


def _utf8(text: str, limit: int) -> bytes:
    """Return text in UTF-8, cut to a number of bytes without splitting a character."""
    return text.encode()[:limit].decode(errors="ignore").encode()


def _check_overlap(fixtures: Sequence[Fixture]) -> None:
    """Refuse fixtures that share a channel."""
    users: dict[tuple[int, int], Fixture] = {}
    for fixture in fixtures:
        for slot in fixture.slots:
            other = users.setdefault((fixture.universe, slot), fixture)
            if other is not fixture:
                raise ValueError(
                    f"'{other.name}' and '{fixture.name}' both use address {slot + 1} "
                    f"of universe {fixture.universe}"
                )
