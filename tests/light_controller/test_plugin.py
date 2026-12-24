"""The plugin in a real server: its setup screens, its settings and a zone of mixed lights."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from aiosendspin.server.audio import AudioFormat
from music_assistant_models.enums import FlowStepType
from music_assistant_models.setup_flow import SetupFlowStep
from zeroconf import ServiceStateChange

from music_assistant.mass import MusicAssistant

from .fake_hue_bridge import (
    APP_KEY,
    AREA_ID,
    BRIDGE_ID,
    CLIENT_KEY,
    OTHER_AREA_ID,
    FakeHueBridge,
    FakeStreamer,
)
from .fake_ziggurat import FakeLight, FakeZiggurat
from .fakes import until
from .test_e131 import Receiver
from .test_sendspin import RATE, _tone
from .test_zha import FakeHass, _device

DOMAIN = "light_controller"
# the name the server imports the plugin by
PLUGIN = f"music_assistant.providers.{DOMAIN}"
FOLDER = Path(__file__).parents[2] / "providers" / DOMAIN


class Wizard:
    """Fills in the setup screens as the frontend does."""

    def __init__(self, mass: MusicAssistant) -> None:
        self.mass = mass
        self.step: SetupFlowStep

    async def add(self) -> None:
        self.step = await self.mass.config.setup_provider(DOMAIN)

    async def reconfigure(self, instance_id: str) -> None:
        self.step = await self.mass.config.reconfigure_provider(instance_id)

    async def submit(self, step_id: str, **values: Any) -> None:
        """Submit a form and go on to the next one."""
        assert (self.step.type, self.step.step_id) == (FlowStepType.FORM, step_id), self.step
        self.step = await self.mass.config.submit_setup_flow(self.step.flow_id, values)
        await until(lambda: self._latest().type is not FlowStepType.PROGRESS)

    async def choose(self, action: str, zone: str = "Party room") -> None:
        await self.submit(self.step.step_id, zone_name=zone, action=action)

    @property
    def instance_id(self) -> str:
        assert self.step.type is FlowStepType.FINISH, self.step
        assert self.step.result is not None
        return str(self.step.result["instance_id"])

    def value(self, key: str) -> Any:
        return next(entry.value for entry in self.step.entries if entry.key == key)

    def options(self, key: str) -> dict[str, bool]:
        """Return the choices of a field, and whether each can be chosen."""
        entry = next(entry for entry in self.step.entries if entry.key == key)
        return {str(option.value): not option.disabled for option in entry.options}

    def _latest(self) -> SetupFlowStep:
        flow = self.mass.config._setup_flows.get(self.step.flow_id)
        if flow is not None and flow.session.current_step is not None:
            self.step = flow.session.current_step
        return self.step


async def _zone_of(mass: MusicAssistant, instance_id: str) -> Any:
    """Return the plugin instance of a zone once it runs, which is after the server loaded it."""
    provider: Any = mass.get_provider(instance_id)
    assert provider is not None
    await until(lambda: provider._zone and provider._zone._source._client)
    return provider


def _e131(name: str = "Truss", **values: Any) -> dict[str, Any]:
    return {"name": name, "host": "127.0.0.1", **values}


async def _add_mixed_zone(mass: MusicAssistant) -> str:
    wizard = Wizard(mass)
    await wizard.add()
    await wizard.choose("add_hue_bridge")
    await wizard.submit("hue_pair", bridge_host="192.0.2.7")
    await wizard.submit("hue_area", area=AREA_ID)
    await wizard.choose("add_e131")
    await wizard.submit("e131", **_e131(count=3))
    await wizard.choose("save")
    return wizard.instance_id


def _use_receiver(monkeypatch: pytest.MonkeyPatch, receiver: Receiver) -> None:
    # the server has imported the plugin by now
    monkeypatch.setattr(sys.modules[f"{PLUGIN}.drivers.e131"], "PORT", receiver.port)


async def _play(provider: Any) -> None:
    """Play a loud tone to the light player of a zone."""
    group = provider._zone._source._client.group
    stream = group.start_stream()
    stream.prepare_audio(_tone(440.0, 0.8, 2.0), AudioFormat(RATE, 16, 2))
    await stream.commit_audio()


async def test_a_mixed_zone_from_setup_to_light(
    mass: MusicAssistant,
    bridge: FakeHueBridge,
    streamers: list[FakeStreamer],
    receiver: Receiver,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await mass.config.setup_provider(DOMAIN)  # imports the plugin
    _use_receiver(monkeypatch, receiver)
    provider = await _zone_of(mass, await _add_mixed_zone(mass))
    assert [light.name for light in provider._zone.lights][2:] == ["Truss 1", "Truss 2", "Truss 3"]

    await _play(provider)
    await until(lambda: any(any(packet.slots[:9]) for packet in receiver.waiting()))
    await until(lambda: bool(streamers and streamers[-1].frames))
    assert ("start", AREA_ID) in bridge.actions
    [frame] = streamers[-1].frames[-1:]
    assert [command.channel_id for command in frame] == [0, 1]

    # taking the plugin away gives the lights back
    await mass.config.remove_provider_config(provider.instance_id)
    assert bridge.active == set()


@pytest.mark.usefixtures("bridge", "streamers")
async def test_secrets_are_stored_encrypted(mass: MusicAssistant) -> None:
    instance_id = await _add_mixed_zone(mass)
    raw = mass.config.get(f"providers/{instance_id}")
    assert APP_KEY not in json.dumps(raw)
    assert CLIENT_KEY not in json.dumps(raw)
    config = await mass.config.get_provider_config(instance_id)
    assert CLIENT_KEY not in json.dumps(config.to_dict())


@pytest.mark.usefixtures("bridge", "streamers")
async def test_changing_a_zone(mass: MusicAssistant) -> None:
    instance_id = await _add_mixed_zone(mass)
    before = (await _zone_of(mass, instance_id)).outputs
    wizard = Wizard(mass)
    await wizard.reconfigure(instance_id)
    assert wizard.value("zone_name") == "Party room"
    assert wizard.step.translation_params == ["Den, Truss"]

    await wizard.choose("change")
    await wizard.submit("change_output", output=before[1].output_id)
    assert wizard.value("count") == 3
    await wizard.submit("e131", count=5)
    await wizard.choose("change")
    await wizard.submit("change_output", output=before[0].output_id)
    # it is paired already
    assert wizard.value("area") == AREA_ID
    await wizard.submit("hue_area", area=OTHER_AREA_ID)
    # nothing is stored before the user saves
    assert (await _zone_of(mass, instance_id)).outputs == before
    await wizard.choose("save", zone="Bar")
    assert wizard.instance_id == instance_id

    provider = await _zone_of(mass, instance_id)
    after = provider.outputs
    assert [output.output_id for output in after] == [output.output_id for output in before]
    assert (after[0].settings.area_name, after[1].settings.count) == ("Hall", 5)
    assert provider.instance_name_postfix == "Bar"
    assert len(provider._zone.lights) == 7

    await wizard.reconfigure(instance_id)
    await wizard.choose("remove")
    await wizard.submit("remove_output", output=before[0].output_id)
    await wizard.choose("save")
    assert [output.output_id for output in (await _zone_of(mass, instance_id)).outputs] == [
        before[1].output_id
    ]


@pytest.mark.usefixtures("bridge", "streamers")
async def test_a_bridge_is_paired_once(mass: MusicAssistant) -> None:
    await _add_mixed_zone(mass)
    wizard = Wizard(mass)
    await wizard.add()
    await wizard.choose("add_hue_bridge", zone="Hall")
    assert wizard.options("bridge") == {"0": True, "new": True}
    await wizard.submit("hue_bridge", bridge="0")
    await wizard.submit("hue_area", area=OTHER_AREA_ID)
    # one bridge lights one area at a time
    await wizard.choose("add_hue_bridge", zone="Hall")
    await wizard.submit("hue_pair", bridge_host="192.0.2.7")
    assert wizard.step.step_id == "zone"
    assert wizard.step.errors == {"base": "bridge_in_use"}


async def test_pairing_can_be_tried_again(mass: MusicAssistant, bridge: FakeHueBridge) -> None:
    bridge.button_pressed = False
    wizard = Wizard(mass)
    await wizard.add()
    await wizard.choose("add_hue_bridge")
    await wizard.submit("hue_pair", bridge_host="192.0.2.7")
    assert wizard.step.errors == {"base": "button_not_pressed"}
    assert wizard.value("bridge_host") == "192.0.2.7"
    bridge.button_pressed = True
    await wizard.submit("hue_pair")
    assert wizard.options("area") == {AREA_ID: True, OTHER_AREA_ID: True}


async def test_e131_lights_that_do_not_fit_are_refused(mass: MusicAssistant) -> None:
    wizard = Wizard(mass)
    await wizard.add()
    assert "save" not in wizard.options("action")
    await wizard.choose("add_e131")
    await wizard.submit("e131", **_e131(count=2))
    await wizard.choose("add_e131")
    good: dict[str, Any] = _e131(
        "Bar", universe=1, address=7, count=1, first_channel=1, spacing=0, fixed="", priority=100
    )
    for values, field, problem in (
        ({"address": 6}, "address", "Truss 2"),
        ({"address": 0}, "address", "start at 1"),
        ({"address": 511}, "address", "past the end"),
        ({"universe": 0}, "universe", "must be 1 to"),
        ({"first_channel": 0}, "first_channel", "start at 1"),
        ({"count": 0}, "count", "number of lights"),
        ({"count": 2, "spacing": 2}, "spacing", "that far apart"),
        ({"fixed": "1:255"}, "fixed", "must look like"),
        ({"fixed": "4=256"}, "fixed", "up to 255"),
        ({"priority": 201}, "priority", "must be 0 to"),
        ({"priority": 90}, "priority", "another priority"),
    ):
        await wizard.submit("e131", **(good | values))
        assert problem in wizard.step.errors[field], values
    await wizard.submit("e131", **good)
    await wizard.choose("save")
    provider = await _zone_of(mass, wizard.instance_id)
    # what goes to one receiver shares a driver, so that they can share a universe
    assert len(provider._drivers) == 1
    assert len(provider._zone.lights) == 3


async def test_long_strips_go_on_in_the_next_universe(mass: MusicAssistant) -> None:
    wizard = Wizard(mass)
    await wizard.add()
    await wizard.choose("add_e131")
    await wizard.submit("e131", **_e131(count=171, fixed="4=255", spacing=0))
    await wizard.choose("save")
    [output] = (await _zone_of(mass, wizard.instance_id)).outputs
    places = [(f.universe, f.address) for f in output.settings.fixtures()]
    # 128 fixtures of 4 channels fill a universe
    assert places[127:129] == [(1, 509), (2, 1)]


async def test_hue_lamps_on_zha(
    mass: MusicAssistant, monkeypatch: pytest.MonkeyPatch, receiver: Receiver
) -> None:
    wizard = Wizard(mass)
    await wizard.add()
    assert wizard.options("action")["add_hue_zigbee"] is False
    await wizard.choose("add_hue_zigbee")
    assert wizard.step.errors == {"base": "hue_zigbee_unavailable"}

    ziggurat = FakeZiggurat()
    await ziggurat.start()
    ziggurat.add_light(FakeLight(0x1A2B, "aa:01", segments=5))
    ziggurat.add_light(FakeLight(0x1A2C, "aa:02"))
    hass = FakeHass(ziggurat.url)
    hass.answers["zha/devices"] = [
        _device("AA:01", user_given_name="Strip", area_id="den"),
        _device("AA:02", nwk="0x1A2C", user_given_name="Lamp", area_id="den"),
    ]
    find = mass.get_provider
    monkeypatch.setattr(
        mass, "get_provider", lambda name, *a, **k: hass if name == "hass" else find(name, *a, **k)
    )
    try:
        await wizard.choose("add_hue_zigbee")
        assert list(wizard.options("lamps")) == ["aa:02", "aa:01"]
        await wizard.submit("hue_zigbee", lamps=[])
        assert "lamps" in wizard.step.errors
        await wizard.submit("hue_zigbee", lamps=["aa:01", "aa:02"])
        await wizard.choose("add_hue_zigbee")
        assert wizard.step.errors == {"base": "zigbee_in_use"}
        await wizard.choose("add_e131")
        await wizard.submit("e131", **_e131())
        _use_receiver(monkeypatch, receiver)
        await wizard.choose("save")
        provider = await _zone_of(mass, wizard.instance_id)
        lamps, _ = provider.outputs
        assert lamps.settings.name == "Den"
        assert {lamp.name: lamp.zones for lamp in lamps.settings.lamps} == {"Strip": 3, "Lamp": 1}
        # the user can place each zone of a lamp, under a key that keeps when the lamp is renamed
        [(found, own), (truss, _)] = provider.light_groups
        assert (found, truss) == tuple(provider.outputs)
        keys = [provider.zone.lights[index].key for index in own]
        assert set(keys) == {
            f"{lamps.output_id}/{part}" for part in ("aa:01/0", "aa:01/1", "aa:01/2", "aa:02/0")
        }
        provider.move_lights({keys[1]: (0.1, 0.2, 0.3)})
        await mass.load_provider_config(await mass.config.get_provider_config(wizard.instance_id))
        provider = await _zone_of(mass, wizard.instance_id)
        assert provider.zone.lights[own[1]].position == (0.1, 0.2, 0.3)
        assert provider.zone.lights[own[0]] == provider.zone.default_lights[own[0]]
        await _play(provider)
        await until(lambda: ziggurat.frames and receiver.waiting())
        await mass.config.remove_provider_config(provider.instance_id)
    finally:
        await ziggurat.close()


async def test_sharing_the_music(
    mass: MusicAssistant, monkeypatch: pytest.MonkeyPatch, receiver: Receiver
) -> None:
    wizard = Wizard(mass)
    await wizard.add()
    _use_receiver(monkeypatch, receiver)
    assert wizard.options("action")["add_home_assistant"] is False
    hass = FakeHass()
    find = mass.get_provider
    monkeypatch.setattr(
        mass, "get_provider", lambda name, *a, **k: hass if name == "hass" else find(name, *a, **k)
    )
    # a zone can do without lights
    await wizard.choose("add_home_assistant")
    await wizard.submit("home_assistant", name="Patio music")
    await wizard.choose("add_home_assistant")
    assert wizard.step.errors == {"base": "home_assistant_in_use"}
    await wizard.choose("add_e131_music")
    good = {"name": "QLC+", "host": "127.0.0.1", "universe": 9, "address": 11, "priority": 100}
    for values, field in (
        ({"universe": 0}, "universe"),
        ({"address": 471}, "address"),
        ({"priority": 201}, "priority"),
    ):
        await wizard.submit("e131_music", **(good | values))
        assert "must be" in wizard.step.errors[field]
    await wizard.submit("e131_music", **good)
    await wizard.choose("add_e131_music")
    await wizard.submit("e131_music", **good)
    assert "QLC+" in wizard.step.errors["universe"]
    await wizard.submit("e131_music", **(good | {"universe": 10}))
    await wizard.choose("save")
    provider = await _zone_of(mass, wizard.instance_id)
    assert provider._zone.lights == ()
    assert hass.published == {}

    await _play(provider)
    await until(
        lambda: any(p.universe == 9 and p.slots[10] and p.slots[11] for p in receiver.waiting())
    )
    await until(lambda: len(hass.published) == 2)
    [config, state] = sorted(hass.published)
    assert json.loads(hass.published[config])["device"]["name"] == "Patio music"
    await until(lambda: json.loads(hass.published[state])["loudness"] > 0)

    # taking the output away takes the device out of Home Assistant
    await wizard.reconfigure(provider.instance_id)
    await wizard.choose("remove")
    await wizard.submit("remove_output", output=provider.outputs[0].output_id)
    await wizard.choose("save")
    await until(lambda: hass.published == {config: "", state: ""})


async def test_removing_the_zone_removes_the_device(
    mass: MusicAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    hass = FakeHass()
    find = mass.get_provider
    monkeypatch.setattr(
        mass, "get_provider", lambda name, *a, **k: hass if name == "hass" else find(name, *a, **k)
    )
    wizard = Wizard(mass)
    await wizard.add()
    await wizard.choose("add_home_assistant")
    await wizard.submit("home_assistant", name="Patio music")
    await wizard.choose("save")
    provider = await _zone_of(mass, wizard.instance_id)
    await _play(provider)
    await until(lambda: len(hass.published) == 2)
    await mass.config.remove_provider_config(provider.instance_id)
    assert list(hass.published.values()) == ["", ""]


async def test_publishing_to_a_topic(mass: MusicAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    wizard = Wizard(mass)
    await wizard.add()
    assert wizard.options("action")["add_mqtt"] is False
    await wizard.choose("add_mqtt")
    assert wizard.step.errors == {"base": "mqtt_unavailable"}
    hass = FakeHass()
    find = mass.get_provider
    monkeypatch.setattr(
        mass, "get_provider", lambda name, *a, **k: hass if name == "hass" else find(name, *a, **k)
    )
    await wizard.choose("add_mqtt")
    topic = "light_controller/party_room/info"
    assert wizard.value("topic") == topic
    for bad in ("a/+", "a/#", "$SYS/a", "a" * 201):
        await wizard.submit("mqtt", topic=bad)
        assert "topic" in wizard.step.errors, bad
    await wizard.submit("mqtt", topic=topic)
    await wizard.choose("add_mqtt")
    assert wizard.step.errors == {"base": "mqtt_in_use"}
    await wizard.choose("save")
    provider = await _zone_of(mass, wizard.instance_id)
    await mass.config.save_provider_config(DOMAIN, {"awesome": True}, provider.instance_id)

    def message() -> Any:
        return json.loads(hass.published.get(topic) or "{}")

    await _play(provider)
    await until(lambda: message().get("playing"))
    assert message()["zone"] == "Party room"
    # Party Auto also decides without any lights
    assert message()["auto"]["style"] == "club"
    assert message()["now"]["show"] == "party_auto"
    settings = message()["settings"]
    assert (settings["awesome"], settings["effect"], settings["flash_limit"]) == (
        True,
        "smooth",
        True,
    )
    assert settings["effects"]["backbeat"] == "auto"
    assert not [key for key in settings if key.startswith(("party_", "no_"))]
    await mass.config.save_provider_config(
        DOMAIN, {"awesome": False, "effect": "chase", "brightness": 40}, provider.instance_id
    )
    await until(lambda: message()["now"] and message()["now"]["show"] == "chase")
    assert message()["settings"]["brightness"] == 40
    assert message()["auto"] is None

    # another zone can not use the same topic
    other = Wizard(mass)
    await other.add()
    await other.choose("add_mqtt")
    await other.submit("mqtt", topic=topic)
    assert "already uses" in other.step.errors["topic"]

    # the broker does not keep the old topic
    await wizard.reconfigure(provider.instance_id)
    await wizard.choose("change")
    await wizard.submit("change_output", output=provider.outputs[0].output_id)
    await wizard.submit("mqtt", topic="house/patio")
    await wizard.choose("save")
    await until(lambda: hass.published[topic] == "")
    provider = await _zone_of(mass, wizard.instance_id)
    await _play(provider)
    await until(lambda: hass.published.get("house/patio"))
    await mass.config.remove_provider_config(provider.instance_id)
    assert set(hass.published.values()) == {""}


async def test_settings_apply_while_the_lights_run(mass: MusicAssistant) -> None:
    wizard = Wizard(mass)
    await wizard.add()
    await wizard.choose("add_e131")
    await wizard.submit("e131", **_e131())
    await wizard.choose("save")
    provider = await _zone_of(mass, wizard.instance_id)
    zone, effect = provider._zone, provider._zone.effect
    [(plan, driver)] = provider._drivers

    async def save(**values: Any) -> None:
        await mass.config.save_provider_config(DOMAIN, values, provider.instance_id)
        assert (await _zone_of(mass, provider.instance_id)) is provider
        assert provider._zone is zone

    await save(**{"brightness": 40, f"latency_{plan.key}": 120})
    assert provider._brightness.level == pytest.approx(0.4)
    assert driver.capabilities.latency_us == 120_000
    # the show goes on where it was
    assert zone.effect is effect
    await save(effect="chase")
    assert zone.effect is not effect
    chase = zone.effect
    await save(effect="smooth")
    assert type(zone.effect) is type(effect)
    assert zone.effect is not chase
    await save(awesome=True)
    assert provider._brightness.level == 1.0
    assert provider._zone.show.settings["white_flashes"] is True
    before = zone.effect
    await save(no_white_flashes=True)
    assert zone.effect is not before
    assert zone.effect._settings.show.white_flashes is False
    assert provider._zone.show.settings["white_flashes"] is False


@pytest.mark.usefixtures("bridge", "streamers")
async def test_follows_a_bridge_to_a_new_address(mass: MusicAssistant) -> None:
    provider = await _zone_of(mass, await _add_mixed_zone(mass))

    async def announce(bridge_id: str, *addresses: str) -> str:
        info: Any = SimpleNamespace(
            properties={b"bridgeid": bridge_id.encode()}, parsed_addresses=lambda: list(addresses)
        )
        current = await _zone_of(mass, provider.instance_id)
        await current.on_mdns_service_state_change("Hue", ServiceStateChange.Updated, info)
        return str(current.outputs[0].settings.host)

    assert await announce("001788fffe999999", "192.0.2.9") == "192.0.2.7"
    assert await announce(BRIDGE_ID.lower(), "192.0.2.8", "192.0.2.7") == "192.0.2.7"
    assert await announce(BRIDGE_ID.lower(), "192.0.2.9") == "192.0.2.9"
    await until(lambda: mass.get_provider(provider.instance_id) not in (None, provider))


@pytest.mark.usefixtures("streamers")
async def test_starts_without_the_bridge(mass: MusicAssistant, bridge: FakeHueBridge) -> None:
    provider = await _zone_of(mass, await _add_mixed_zone(mass))
    await bridge.close()
    await mass.load_provider_config(provider.config)
    again = await _zone_of(mass, provider.instance_id)
    assert again is not provider
    assert len(again._zone.lights) == 5


@pytest.mark.usefixtures("bridge", "streamers")
async def test_every_screen_has_its_texts(mass: MusicAssistant) -> None:
    texts = json.loads((FOLDER / "strings.json").read_text())
    provider = await _zone_of(mass, await _add_mixed_zone(mass))
    for entry in await provider.get_config_entries():
        text = texts["config_entries"][entry.translation_key or entry.key]
        assert text["label"]
        assert {str(o.value) for o in entry.options} == set(text.get("options", {}))

    source = "".join(path.read_text() for path in FOLDER.glob("*.py"))
    source += "".join(path.read_text() for path in (FOLDER / "outputs").glob("*.py"))
    steps = set(re.findall(r'step_id="(\w+)"', source)) | {"zone", "new_zone"}
    assert steps | {"change_output", "remove_output"} == set(texts["setup_flow"])
    raised = set(re.findall(r'OutputError\("(\w+)"\)|error = "(\w+)"|"base": "(\w+)"', source))
    slugs = {slug for found in raised for slug in found if slug}
    assert (
        slugs | {"hue_zigbee_unavailable", "home_assistant_unavailable", "mqtt_unavailable"}
        >= set(texts["errors"])
        >= slugs
    )
    fields = set(re.findall(r'(?:key=|number\()"(\w+)"', source)) - {"lamp"}
    assert fields <= set(texts["config_entries"])
