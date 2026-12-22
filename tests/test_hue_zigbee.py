"""The Hue over Zigbee driver, against a simulated Ziggurat server and lamps."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from light_controller.drivers.hue_zigbee import (
    HueLamp,
    HueZigbeeDriver,
    LampsMissingError,
    ZigbeeDevice,
    ZigbeeNetwork,
)
from light_controller.engine.color import Color
from light_controller.engine.outputs import OutputRunner

from .driver_contract import DriverContract
from .fake_ziggurat import FakeLight, FakeZiggurat
from .fakes import until

LEFT, RIGHT = "00:17:88:01:00:00:00:01", "00:17:88:01:00:00:00:02"
_ENTERTAINMENT_ACTIVE = (0xFC01, 0x0001)


@pytest.fixture
async def ziggurat() -> AsyncIterator[FakeZiggurat]:
    fake = FakeZiggurat()
    await fake.start()
    for nwk, ieee in ((0x1001, LEFT), (0x1002, RIGHT)):
        # on, at a level of 77 and a color of its own
        attributes: dict[tuple[int, int], tuple[int, int | bytes]] = {
            (6, 0): (0x10, 1),
            (8, 0): (0x20, 77),
            (0x300, 8): (0x30, 1),
            (0x300, 3): (0x21, 20_000),
            (0x300, 4): (0x21, 21_000),
        }
        fake.add_light(FakeLight(nwk, ieee, attributes=attributes))
    yield fake
    await fake.close()
    assert fake.violations == []


def _driver(ziggurat: FakeZiggurat, *lamps: HueLamp, name: str = "Den") -> HueZigbeeDriver:
    async def find_network() -> ZigbeeNetwork:
        devices = {light.ieee: ZigbeeDevice(nwk, "x") for nwk, light in ziggurat.lights.items()}
        return ZigbeeNetwork(ziggurat.url, devices)

    return HueZigbeeDriver(
        name, lamps or [HueLamp(LEFT, "Left"), HueLamp(RIGHT, "Right")], find_network
    )


class TestContract(DriverContract):
    @pytest.fixture(autouse=True)
    def _network(self, ziggurat: FakeZiggurat) -> None:
        self.ziggurat = ziggurat

    def make_driver(self) -> HueZigbeeDriver:
        return _driver(self.ziggurat)


async def _restored(ziggurat: FakeZiggurat, nwk: int) -> bool:
    """Return whether a lamp got its level of 77 back."""
    return any(
        request.nwk == nwk and request.cluster == 8 and request.zcl_payload[:1] == bytes([77])
        for request in ziggurat.requests
    )


async def test_streams_and_restores(ziggurat: FakeZiggurat) -> None:
    driver = _driver(ziggurat)
    assert [(light.name, light.position[0]) for light in driver.lights] == [
        ("Left", -1.0),
        ("Right", 1.0),
    ]
    await driver.start()
    before = len(ziggurat.frames)
    driver.send([Color(1.0, 0.0, 0.0), Color(0.0, 0.0, 1.0)])
    await until(lambda: len(ziggurat.frames) > before)
    payload = ziggurat.frames[-1].zcl_payload
    # both lamps are addressed in the one frame
    assert b"\x01\x10" in payload
    assert b"\x02\x10" in payload
    await driver.close()
    assert await _restored(ziggurat, 0x1001)
    assert await _restored(ziggurat, 0x1002)


async def test_gradient_lamp_has_a_light_per_zone(ziggurat: FakeZiggurat) -> None:
    driver = _driver(ziggurat, HueLamp(LEFT, "Tube", zones=3), HueLamp(RIGHT, "Bulb"))
    assert [light.name for light in driver.lights] == ["Tube 1", "Tube 2", "Tube 3", "Bulb"]


async def test_missing_lamps_are_left_out(
    ziggurat: FakeZiggurat, caplog: pytest.LogCaptureFixture
) -> None:
    gone = HueLamp("00:17:88:01:00:00:00:09", "Gone")
    driver = _driver(ziggurat, gone, HueLamp(LEFT, "Left"))
    await driver.start()
    assert driver.is_ready
    assert "Gone" in caplog.text
    driver.send([Color(), Color(1.0, 1.0, 1.0)])
    await driver.close()
    with pytest.raises(LampsMissingError):
        await _driver(ziggurat, gone).start()


async def test_newest_stream_wins_after_the_lamps_were_restored(ziggurat: FakeZiggurat) -> None:
    first = _driver(ziggurat, HueLamp(LEFT, "Left"), name="first")
    second = _driver(ziggurat, HueLamp(RIGHT, "Right"), name="second")
    await first.start()
    await second.start()
    assert (first.is_ready, second.is_ready) == (False, True)
    assert await _restored(ziggurat, 0x1001)
    await second.close()
    await first.start()
    assert first.is_ready
    await first.close()


async def test_waits_for_lamps_that_another_app_uses(ziggurat: FakeZiggurat) -> None:
    lamp = ziggurat.lights[0x1001]
    lamp.attributes[_ENTERTAINMENT_ACTIVE] = (0x20, 1)
    driver = _driver(ziggurat)
    runner = OutputRunner(driver, first_retry_s=0.01)
    runner.start()
    await until(lambda: driver._is_waiting)
    assert not driver.is_ready
    lamp.attributes[_ENTERTAINMENT_ACTIVE] = (0x20, 0)
    await until(lambda: driver.is_ready)
    await runner.stop()


async def test_a_lost_connection_keeps_what_the_lamps_showed(ziggurat: FakeZiggurat) -> None:
    driver = _driver(ziggurat)
    runner = OutputRunner(driver, first_retry_s=0.01)
    runner.start()
    await until(lambda: driver.is_ready)
    # while streaming the lamps no longer report what they showed before
    for lamp in ziggurat.lights.values():
        lamp.attributes[8, 0] = (0x20, 200)
    ziggurat.close_after_hello = True
    await ziggurat.drop()
    await until(lambda: driver._is_waiting)
    ziggurat.close_after_hello = False
    await until(lambda: driver.is_ready)
    await runner.stop()
    assert await _restored(ziggurat, 0x1001)
