"""The Hue bridge driver, against a simulated bridge."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest
from hue_entertainment import HueEntertainmentAPI
from hue_entertainment.models import EntertainmentArea, LightChannel

from light_controller.drivers import hue_bridge
from light_controller.drivers.hue_bridge import HueBridge, HueBridgeDriver
from light_controller.engine.color import Color
from light_controller.engine.light import Light
from light_controller.engine.outputs import OutputRunner

from .driver_contract import DriverContract
from .fake_hue_bridge import (
    APP_KEY,
    AREA_ID,
    CLIENT_KEY,
    OTHER_AREA_ID,
    DtlsServer,
    FakeHueBridge,
    FakeStreamer,
)
from .fakes import until


@pytest.fixture
async def bridge(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FakeHueBridge]:
    fake = FakeHueBridge()
    await fake.start()
    monkeypatch.setattr(HueEntertainmentAPI, "base_url", fake.url)
    monkeypatch.setattr(hue_bridge, "_STALE_PAUSE_S", 0.01)
    yield fake
    await fake.close()


@pytest.fixture
def streamers(monkeypatch: pytest.MonkeyPatch) -> list[FakeStreamer]:
    made: list[FakeStreamer] = []

    def make() -> FakeStreamer:
        made.append(FakeStreamer())
        return made[-1]

    monkeypatch.setattr("hue_entertainment.session.HueDtlsStreamer", make)
    return made


def _driver(area_id: str = AREA_ID) -> HueBridgeDriver:
    channels = [
        LightChannel(0, "a", "Left", (-1.0, 0.5, 0.0)),
        LightChannel(4, "b", "Right", (1.0, 0.5, 0.2)),
    ]
    return HueBridgeDriver(
        HueBridge("127.0.0.1", APP_KEY, CLIENT_KEY), EntertainmentArea(area_id, "Den", channels)
    )


@pytest.mark.usefixtures("bridge", "streamers")
class TestContract(DriverContract):
    def make_driver(self) -> HueBridgeDriver:
        return _driver()


async def test_frames_reach_the_channels(
    bridge: FakeHueBridge, streamers: list[FakeStreamer]
) -> None:
    driver = _driver()
    assert list(driver.lights) == [
        Light("Left", (-1.0, 0.5, 0.0), f"{AREA_ID}/a/0"),
        Light("Right", (1.0, 0.5, 0.2), f"{AREA_ID}/b/0"),
    ]
    await driver.start()
    await driver.start()
    assert bridge.active == {AREA_ID}
    assert len(streamers) == 1
    driver.send([Color(1.0, 0.5, 0.0), Color(0.0, 0.0, 1.0)])
    [frame] = streamers[0].frames
    assert [(c.channel_id, c.red, c.green, c.blue) for c in frame] == [
        (0, 65_535, 32_767, 0),
        (4, 0, 0, 65_535),
    ]
    await driver.close()
    assert bridge.active == set()


@pytest.mark.usefixtures("streamers")
async def test_clears_a_stream_that_was_left_behind(bridge: FakeHueBridge) -> None:
    bridge.active = {AREA_ID}
    driver = _driver()
    await driver.start()
    assert driver.is_ready
    await driver.close()


@pytest.mark.usefixtures("streamers")
async def test_newest_area_wins_and_the_other_returns(bridge: FakeHueBridge) -> None:
    first, second = _driver(AREA_ID), _driver(OTHER_AREA_ID)
    await first.start()
    await second.start()
    assert bridge.active == {OTHER_AREA_ID}
    await first.start()
    assert (first.is_ready, second.is_ready) == (False, True)
    await second.close()
    await first.start()
    assert (first.is_ready, second.is_ready) == (True, False)
    assert bridge.active == {AREA_ID}
    await first.close()


@pytest.mark.usefixtures("streamers")
@pytest.mark.parametrize("step", ["stop", "start"])
async def test_a_cancelled_start_leaves_nothing_behind(bridge: FakeHueBridge, step: str) -> None:
    bridge.active = {AREA_ID}
    bridge.start_delay_s = 0.05
    driver = _driver()
    starting = asyncio.create_task(driver.start())
    await until(lambda: (step, AREA_ID) in bridge.actions)
    starting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await starting
    await driver.close()
    # long enough for the bridge to finish anything it was still doing
    await asyncio.sleep(0.15)
    assert bridge.active == set()


async def test_the_runner_recovers(bridge: FakeHueBridge, streamers: list[FakeStreamer]) -> None:
    bridge.fail_starts = 2
    driver = _driver()
    runner = OutputRunner(driver, first_retry_s=0.01)
    runner.start()
    await until(lambda: driver.is_ready)
    assert len(streamers) == 3
    # the stream breaks off, and the bridge still thinks that it runs
    streamers[-1].is_connected = False
    await until(lambda: driver.is_ready)
    await runner.stop()
    assert bridge.active == set()


def test_keys_stay_out_of_logs() -> None:
    text = repr(HueBridge("127.0.0.1", APP_KEY, CLIENT_KEY))
    assert APP_KEY not in text
    assert CLIENT_KEY not in text


@pytest.mark.skipif(not DtlsServer.is_available(), reason="needs OpenSSL")
@pytest.mark.usefixtures("bridge")
async def test_encrypted_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    server = DtlsServer()
    await server.start()
    monkeypatch.setattr("hue_entertainment.dtls.HUE_ENTERTAINMENT_PORT", server.port)
    driver = _driver()
    try:
        await driver.start()
        driver.send([Color(1.0, 0.5, 0.0), Color(0.0, 0.0, 1.0)])
        channels = bytes([0, 255, 255, 127, 127, 0, 0, 4, 0, 0, 0, 0, 255, 255])
        await until(lambda: channels in server.received)
        start = server.received.index(b"HueStream")
        frame = server.received[start : start + 66]
        assert frame[9:16] == bytes([2, 0, 0, 0, 0, 0, 0])
        assert frame[16:52] == AREA_ID.encode()
        assert frame[52:] == channels
    finally:
        await driver.close()
        await server.close()
