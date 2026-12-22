"""Finding the Zigbee network in Home Assistant."""

from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace
from typing import Any

import pytest

from light_controller.adapters.zha import ZhaLamp, ZhaNetwork, ZhaUnavailableError
from light_controller.drivers.hue_zigbee import ZigbeeDevice

NETWORK_KEY = "secret-network-key"


def _device(ieee: str, **changes: Any) -> dict[str, Any]:
    return {
        "ieee": ieee,
        "nwk": "0x1A2B",
        "manufacturer": "Signify Netherlands B.V.",
        "name": "LCA001",
        "user_given_name": None,
        "area_id": None,
        "signature": {"endpoints": {"11": {"input_clusters": ["0x0006", "0xfc01"]}}},
        "entities": [{"entity_id": "light.lamp"}],
    } | changes


class FakeHass:
    """The Home Assistant plugin of the server."""

    def __init__(self, path: str = "ws://127.0.0.1:9999") -> None:
        self.url = "http://homeassistant.test:8123"
        self.hass = self
        self.connected = True
        self.published: dict[str, str] = {}
        self.answers: dict[str, Any] = {
            "zha/network/settings": {
                "device": {"path": path},
                "settings": {"network_info": {"network_key": NETWORK_KEY}},
            },
            "zha/devices": [],
            "config_entries/get": [{"domain": "mqtt", "state": "loaded"}],
            "network/url": {"internal": "http://192.0.2.5:8123"},
        }

    async def send_command(self, command: str, **data: Any) -> Any:
        if command == "call_service":
            message = data["service_data"]
            self.published[message["topic"]] = message["payload"]
            return None
        return self.answers[command]

    async def get_area_registry(self) -> dict[str, Any]:
        return {"den": {"name": "Den"}}


def _network(hass: FakeHass | None, *, is_app: bool = False) -> ZhaNetwork:
    mass: Any = SimpleNamespace(
        get_provider=lambda domain: hass if domain == "hass" else None,
        running_as_hass_addon=is_app,
        loop=asyncio.get_running_loop(),
    )
    return ZhaNetwork(mass)


async def test_finds_the_network(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    hass = FakeHass()
    hass.answers["zha/devices"] = [
        _device("AA:01", user_given_name="Lamp"),
        _device("AA:02", nwk=7),
        _device("AA:03", nwk="?"),
    ]
    network = await _network(hass).find()
    assert network.url == "ws://127.0.0.1:9999"
    assert network.devices == {
        "aa:01": ZigbeeDevice(0x1A2B, "Lamp"),
        "aa:02": ZigbeeDevice(7, "LCA001"),
    }
    assert NETWORK_KEY not in caplog.text + repr(network)


async def test_lists_only_lamps_that_can_stream() -> None:
    hass = FakeHass()
    hass.answers["zha/devices"] = [
        _device("AA:01", name="b", area_id="den"),
        _device("AA:02", name="A", area_id="den"),
        _device("AA:03", name="z"),
        _device("AA:04", manufacturer="IKEA"),
        _device("AA:05", signature={"endpoints": {"11": {"input_clusters": ["0x0006"]}}}),
        _device("AA:06", entities=[{"entity_id": "switch.plug"}]),
        _device("AA:07", nwk=None),
        _device("AA:08", signature=None),
    ]
    assert await _network(hass).lamps() == [
        ZhaLamp("aa:03", "z"),
        ZhaLamp("aa:02", "A", "Den"),
        ZhaLamp("aa:01", "b", "Den"),
    ]


async def test_moves_an_app_host_name_to_the_home_assistant_host() -> None:
    hass = FakeHass("ws://ziggurat.invalid:9999/path")
    assert (await _network(hass).find()).url == "ws://192.0.2.5:9999/path"
    assert (await _network(hass, is_app=True).find()).url == "ws://ziggurat.invalid:9999/path"
    hass.answers["network/url"] = {"internal": "http://[2001:db8::1]:8123"}
    assert (await _network(hass).find()).url == "ws://[2001:db8::1]:9999/path"
    del hass.answers["network/url"]
    assert (await _network(hass).find()).url == "ws://homeassistant.test:9999/path"


async def test_without_a_network() -> None:
    with pytest.raises(ZhaUnavailableError, match="not connected"):
        await _network(None).find()
    with pytest.raises(ZhaUnavailableError, match="Ziggurat"):
        await _network(FakeHass("/dev/ttyUSB0")).find()
    offline = FakeHass()
    offline.connected = False
    with pytest.raises(ZhaUnavailableError, match="not connected"):
        await _network(offline).lamps()
