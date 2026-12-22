"""The E1.31 driver, against a receiver on this machine."""

from __future__ import annotations

import asyncio
import socket
import struct
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass
from uuid import UUID

import pytest

from light_controller.drivers import e131
from light_controller.drivers.e131 import E131Driver, Fixture, multicast_group
from light_controller.drivers.udp import Datagram
from light_controller.engine.color import Color
from light_controller.engine.outputs.encoders import DimmerEncoder, RgbEncoder, RgbwEncoder

from .driver_contract import DriverContract

SOURCE_ID = UUID("12345678-1234-5678-1234-567812345678")
RED = Color(1.0, 0.0, 0.0)


@dataclass
class Packet:
    """An E1.31 data packet, read by the offsets in the standard (ANSI E1.31, table 4-1)."""

    data: bytes

    def __post_init__(self) -> None:
        """Check everything that is the same in every packet."""
        data = self.data
        assert len(data) == 638
        assert data[0:4] == b"\x00\x10\x00\x00"
        assert data[4:16] == b"ASC-E1.17\x00\x00\x00"
        assert data[16:18] == b"\x72\x6e"
        assert data[18:22] == b"\x00\x00\x00\x04"
        assert data[38:40] == b"\x72\x58"
        assert data[40:44] == b"\x00\x00\x00\x02"
        assert data[109:111] == b"\x00\x00"
        assert data[115:117] == b"\x72\x0b"
        assert data[117:119] == b"\x02\xa1"
        assert data[119:125] == b"\x00\x00\x00\x01\x02\x01"
        assert data[125] == 0

    source_id = property(lambda self: UUID(bytes=self.data[22:38]))
    source_name = property(lambda self: self.data[44:108].rstrip(b"\0").decode())
    priority = property(lambda self: self.data[108])
    sequence = property(lambda self: self.data[111])
    is_last = property(lambda self: bool(self.data[112] & 0x40))
    universe = property(lambda self: struct.unpack("!H", self.data[113:115])[0])
    slots = property(lambda self: self.data[126:])


class Receiver:
    """A lighting node that listens on this machine."""

    def __init__(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.setblocking(False)
        self.port: int = self._sock.getsockname()[1]

    async def packets(self, count: int) -> list[Packet]:
        """Return the next packets, and check that no more arrive."""
        loop = asyncio.get_running_loop()
        async with asyncio.timeout(2):
            found = [Packet(await loop.sock_recv(self._sock, 2048)) for _ in range(count)]
        await asyncio.sleep(0.02)
        with pytest.raises(BlockingIOError):
            self._sock.recv(2048)
        return found

    def waiting(self) -> list[Packet]:
        """Return the packets that arrived since the last call."""
        found = []
        with suppress(BlockingIOError):
            while True:
                found.append(Packet(self._sock.recv(2048)))
        return found

    def close(self) -> None:
        self._sock.close()


@pytest.fixture
def receiver(monkeypatch: pytest.MonkeyPatch) -> Iterator[Receiver]:
    node = Receiver()
    monkeypatch.setattr(e131, "PORT", node.port)
    yield node
    node.close()


def _driver(*fixtures: Fixture, host: str | None = "127.0.0.1", priority: int = 100) -> E131Driver:
    return E131Driver(
        "stage",
        fixtures or [Fixture("par", 1, 1)],
        source_id=SOURCE_ID,
        host=host,
        priority=priority,
    )


@pytest.mark.usefixtures("receiver")
class TestContract(DriverContract):
    def make_driver(self) -> E131Driver:
        return _driver(Fixture("left", 1, 1), Fixture("right", 2, 1))


async def test_packet(receiver: Receiver) -> None:
    driver = _driver(Fixture("par", 258, 3), priority=150)
    await driver.start()
    driver.send([Color(1.0, 0.5, 0.0)])
    [packet] = await receiver.packets(1)
    assert packet.source_id == SOURCE_ID
    assert packet.source_name == "Light Controller"
    assert packet.priority == 150
    assert packet.universe == 258
    assert not packet.is_last
    assert packet.slots == bytes([0, 0, 255, 128, 0]) + bytes(507)
    await driver.close()


async def test_fixtures_share_and_span_universes(receiver: Receiver) -> None:
    driver = _driver(
        Fixture("grb", 1, 510, RgbEncoder("grb")),
        Fixture("rgbw", 2, 10, RgbwEncoder()),
        Fixture("dimmer", 1, 1, DimmerEncoder()),
        # a moving head: shutter on 2, color on 4 to 6, master dimmer on 7
        Fixture("head", 2, 101, first_channel=4, fixed={2: 32, 7: 255}),
    )
    await driver.start()
    driver.send([RED, Color(1.0, 1.0, 1.0), Color(0.0, 0.0, 1.0), Color(0.0, 1.0, 0.0)])
    first, second = await receiver.packets(2)
    assert (first.universe, second.universe) == (1, 2)
    assert first.slots == bytes([255]) + bytes(508) + bytes([0, 255, 0])
    assert second.slots[9:13] == bytes([0, 0, 0, 255])
    assert second.slots[100:107] == bytes([0, 32, 0, 0, 255, 0, 255])
    assert sum(second.slots) == 255 + 32 + 255 + 255
    await driver.close()


async def test_every_universe_counts_its_own_packets(receiver: Receiver) -> None:
    driver = _driver(Fixture("a", 1, 1), Fixture("b", 2, 1))
    await driver.start()
    packets: list[Packet] = []
    for _ in range(258):
        driver.send([RED, RED])
        await asyncio.sleep(0)
        # read along: the socket drops what does not fit in its buffer
        packets += receiver.waiting()
    packets += await receiver.packets(516 - len(packets))
    for universe in (1, 2):
        numbers = [packet.sequence for packet in packets if packet.universe == universe]
        assert numbers == [*range(256), 0, 1]
    await driver.close()


async def test_close_turns_off_and_ends_the_stream(receiver: Receiver) -> None:
    driver = _driver()
    await driver.start()
    driver.send([RED])
    await driver.close()
    packets = await receiver.packets(5)
    assert [packet.is_last for packet in packets] == [False, False, True, True, True]
    assert [packet.slots[0] for packet in packets] == [255, 0, 0, 0, 0]
    assert [packet.sequence for packet in packets] == [0, 1, 2, 3, 4]


async def test_multicast_goes_to_the_group_of_the_universe(monkeypatch: pytest.MonkeyPatch) -> None:
    driver = _driver(Fixture("a", 1, 1), Fixture("b", 63_999, 1), host=None)
    sent: list[Datagram] = []
    monkeypatch.setattr(driver._stream._transport, "send", sent.extend)
    monkeypatch.setattr(type(driver._stream._transport), "is_open", True)
    driver.send([RED, RED])
    assert [host for host, _ in sent] == ["239.255.0.1", "239.255.249.255"]
    assert multicast_group(256) == "239.255.1.0"


async def test_multicast_leaves_through_the_chosen_interface(receiver: Receiver) -> None:
    group = socket.inet_aton("239.255.0.1") + socket.inet_aton("127.0.0.1")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as member:
        receiver.close()
        member.bind(("", receiver.port))
        member.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, group)
        member.setblocking(False)
        driver = E131Driver("x", [Fixture("par", 1, 1)], source_id=SOURCE_ID, interface="127.0.0.1")
        await driver.start()
        driver.send([RED])
        async with asyncio.timeout(2):
            data = await asyncio.get_running_loop().sock_recv(member, 2048)
        assert Packet(data).slots[0] == 255
        await driver.close()


async def test_unknown_host_fails_the_start() -> None:
    driver = _driver(host="lights.invalid")
    with pytest.raises(OSError):  # noqa: PT011 - the message depends on the system
        await driver.start()
    assert not driver.is_ready


async def test_long_names_keep_whole_characters(receiver: Receiver) -> None:
    driver = E131Driver(
        "x",
        [Fixture("par", 1, 1)],
        source_id=SOURCE_ID,
        source_name="é" * 40,
        host="127.0.0.1",
    )
    await driver.start()
    driver.send([RED])
    [packet] = await receiver.packets(1)
    assert packet.source_name == "é" * 31
    await driver.close()


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"universe": 0}, "universe"),
        ({"universe": 64_000}, "universe"),
        ({"address": 0}, "start at 1"),
        ({"address": 511}, "end of its universe"),
        ({"fixed": {0: 1}}, "start at 1"),
        ({"fixed": {2: 1}}, "also a color"),
        ({"fixed": {4: 256}}, "0 to 255"),
    ],
)
def test_impossible_fixtures(changes: dict[str, object], message: str) -> None:
    settings = {"name": "par", "universe": 1, "address": 1} | changes
    with pytest.raises(ValueError, match=message):
        Fixture(**settings)  # type: ignore[arg-type]


def test_impossible_patches() -> None:
    with pytest.raises(ValueError, match="'a' and 'b' both use address 3 of universe 1"):
        _driver(Fixture("a", 1, 1), Fixture("b", 1, 3))
    with pytest.raises(ValueError, match="'par' and 'par' both use"):
        _driver(Fixture("par", 1, 1), Fixture("par", 1, 1))
    with pytest.raises(ValueError, match="priority"):
        _driver(priority=201)
