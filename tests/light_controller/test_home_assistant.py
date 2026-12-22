"""The device in Home Assistant, against a stand-in for its MQTT integration."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest

from light_controller.adapters.mqtt import HassMqtt, MqttUnavailableError
from light_controller.drivers.home_assistant import HomeAssistantDriver, remove_device
from light_controller.engine.audio import MusicState
from light_controller.engine.audio.song import STYLES
from light_controller.engine.audio.state import (
    BeatState,
    LoudnessState,
    PaletteState,
    SongState,
    StatePart,
)
from light_controller.engine.color import Color
from light_controller.engine.outputs import OutputRunner

from .driver_contract import DriverContract
from .fakes import until

CONFIG = "homeassistant/device/zone/config"
STATE = "light_controller/zone/state"


class FakeBroker:
    """Keeps what is published, as the broker does."""

    def __init__(self) -> None:
        self.kept: dict[str, str] = {}
        self.states: list[dict[str, Any]] = []
        self.is_down = False

    async def publish(self, topic: str, payload: str) -> None:
        if self.is_down:
            raise ConnectionError("gone")
        self.kept[topic] = payload
        if topic == STATE and payload:
            self.states.append(json.loads(payload))


class TestContract(DriverContract):
    has_lights = False

    def make_driver(self) -> HomeAssistantDriver:
        return HomeAssistantDriver("Patio", "zone", FakeBroker().publish)


@pytest.fixture
def broker() -> FakeBroker:
    return FakeBroker()


@pytest.fixture
def driver(broker: FakeBroker) -> HomeAssistantDriver:
    return HomeAssistantDriver("Patio", "zone", broker.publish)


def _music(*parts: StatePart) -> MusicState:
    return MusicState(0, parts)


async def test_announces_a_sensor_for_every_value(
    broker: FakeBroker, driver: HomeAssistantDriver
) -> None:
    await driver.start()
    driver.publish(_music())
    await until(lambda: broker.states)
    config = json.loads(broker.kept[CONFIG])
    sensors = config["components"]
    assert config["device"]["name"] == "Patio"
    assert config["origin"]["name"]
    assert set(sensors) == set(broker.states[0])
    assert len({sensor["unique_id"] for sensor in sensors.values()}) == len(sensors)
    for key, sensor in sensors.items():
        value = broker.states[0][key]
        assert sensor["state_topic"] == STATE
        assert sensor["value_template"] == f"{{{{ value_json.{key} }}}}"
        assert (sensor["platform"] == "binary_sensor") == (value in ("ON", "OFF"))
        if "options" in sensor:
            assert value in sensor["options"]
            assert not {"state_class", "unit_of_measurement"} & set(sensor)
    assert sensors["style"]["options"] == ["none", *STYLES]
    await driver.close()


async def test_describes_the_music(broker: FakeBroker, driver: HomeAssistantDriver) -> None:
    await driver.start()
    driver.publish(
        _music(
            LoudnessState(slow=0.62),
            BeatState(locked=True, bpm=127.6),
            SongState(known=True, section="peak", style="rave", vocals=True, building=True),
            PaletteState({"primary": Color(1.0, 0.5, 0.0)}),
        )
    )
    await until(lambda: broker.states)
    assert broker.states == [
        {
            "playing": "ON",
            "loudness": 62,
            "tempo": 128,
            "section": "peak",
            "style": "rave",
            "vocals": "ON",
            "building": "ON",
            "primary_color": "#ff8000",
            "accent_color": "none",
        }
    ]
    await driver.close()
    assert broker.states[-1]["playing"] == "OFF"
    assert broker.states[-1]["section"] == "none"


async def test_leaves_small_changes_out(broker: FakeBroker, driver: HomeAssistantDriver) -> None:
    await driver.start()
    for level, bpm in ((0.50, 120.0), (0.54, 122.0), (0.46, 118.0), (0.55, 120.0), (0.55, 123.0)):
        driver.publish(_music(LoudnessState(slow=level), BeatState(locked=True, bpm=bpm)))
        await asyncio.sleep(0.005)
    seen = [(state["loudness"], state["tempo"]) for state in broker.states]
    assert seen == [(50, 120), (55, 120), (55, 123)]
    await driver.close()


async def test_announces_itself_again_after_an_outage(
    broker: FakeBroker, driver: HomeAssistantDriver
) -> None:
    runner = OutputRunner(driver, first_retry_s=0.01)
    runner.start()
    await until(lambda: driver.is_ready)
    broker.is_down = True
    broker.kept.clear()
    driver.publish(_music())
    await until(lambda: not driver.is_ready)
    broker.is_down = False
    await until(lambda: driver.is_ready)
    assert CONFIG in broker.kept
    # what was missed is sent now
    driver.publish(_music())
    await until(lambda: broker.states)
    broker.is_down = True
    await runner.stop()


async def test_removing_the_device(broker: FakeBroker) -> None:
    await remove_device("zone", broker.publish)
    assert broker.kept == {CONFIG: "", STATE: ""}


def _mqtt(answer: Any = None, *, connected: bool = True) -> tuple[HassMqtt, list[Any]]:
    calls: list[Any] = []

    async def send_command(command: str, **data: Any) -> Any:
        calls.append((command, data))
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = SimpleNamespace(connected=connected, send_command=send_command)
    mass: Any = SimpleNamespace(get_provider=lambda _: SimpleNamespace(hass=client))
    return HassMqtt(mass), calls


async def test_publishes_through_home_assistant() -> None:
    mqtt, calls = _mqtt()
    await mqtt.publish("a/b", "{}")
    assert calls == [
        (
            "call_service",
            {
                "domain": "mqtt",
                "service": "publish",
                "service_data": {"topic": "a/b", "payload": "{}", "retain": True},
            },
        )
    ]
    mqtt, _ = _mqtt(connected=False)
    with pytest.raises(MqttUnavailableError):
        await mqtt.publish("a/b", "{}")


@pytest.mark.parametrize(
    ("answer", "connected", "expected"),
    [
        ([{"state": "loaded"}], True, True),
        ([{"state": "setup_retry"}], True, False),
        ([], True, False),
        (RuntimeError("unauthorized"), True, False),
        ([{"state": "loaded"}], False, False),
    ],
)
async def test_needs_mqtt(answer: Any, connected: bool, expected: bool) -> None:
    mqtt, _ = _mqtt(answer, connected=connected)
    assert await mqtt.is_available() is expected
