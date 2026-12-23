"""Lights that the user moved: how that is kept, and the page where it is done."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import aiohttp
import pytest
from music_assistant_models.auth import Scope, UserRole
from music_assistant_models.enums import FlowStepType

from light_controller.positions import dump_positions, load_positions, read_position
from light_controller.web import PAGE_SCOPE
from music_assistant.controllers.webserver.helpers.auth_middleware import user_auth_context
from music_assistant.mass import MusicAssistant

from .fake_hue_bridge import (
    APP_KEY,
    AREA_ID,
    CLIENT_KEY,
    OTHER_AREA_ID,
    FakeHueBridge,
    FakeStreamer,
)
from .fakes import until
from .test_e131 import Receiver
from .test_plugin import (
    DOMAIN,
    FOLDER,
    Wizard,
    _add_mixed_zone,
    _e131,
    _play,
    _use_receiver,
    _zone_of,
)


@asynccontextmanager
async def _page(
    mass: MusicAssistant,
    provider: Any,
    role: UserRole = UserRole.ADMIN,
    scope: Scope | None = None,
    name: str = "example",
) -> AsyncGenerator[aiohttp.ClientSession]:
    """Open the page of a zone as a user with a role, as the app does."""
    user = await mass.webserver.auth.create_user(name, role)
    path = mass.webserver.provider_pages.create_address(user.user_id, provider, scope or PAGE_SCOPE)
    base = f"http://127.0.0.1:{mass.webserver.publish_port}/{path}"
    async with aiohttp.ClientSession(base, trust_env=False) as session:
        yield session


async def _ask(page: aiohttp.ClientSession, command: str, status: int = 200, **args: Any) -> Any:
    async with page.post(f"api/{command}", json=args) as response:
        assert response.status == status, await response.text()
        return await response.json()


def _places(provider: Any) -> list[tuple[float, float, float]]:
    return [light.position for light in provider.zone.lights]


def _keys(provider: Any) -> list[str]:
    return [light.key for light in provider.zone.lights]


async def _again(mass: MusicAssistant, provider: Any) -> Any:
    """Start a zone again, as a restart of the server does."""
    await mass.load_provider_config(await mass.config.get_provider_config(provider.instance_id))
    again = await _zone_of(mass, provider.instance_id)
    assert again is not provider
    return again


@pytest.mark.usefixtures("streamers")
async def test_moved_lights_stay_and_others_follow_the_hue_app(
    mass: MusicAssistant, bridge: FakeHueBridge
) -> None:
    provider = await _zone_of(mass, await _add_mixed_zone(mass))
    hue, truss = (output.output_id for output in provider.outputs)
    assert _keys(provider) == [
        f"{hue}/{AREA_ID}/left/0",
        f"{hue}/{AREA_ID}/right/0",
        *(f"{truss}/{number}" for number in (1, 2, 3)),
    ]
    assert _places(provider)[2:] == [(-1.0, 0.0, 0.0), (0.0, 0.0, 0.0), (1.0, 0.0, 0.0)]

    left, right, first, *_ = _keys(provider)
    provider.move_lights({left: (0.1, 0.2, 0.3), first: (0.0, 0.0, 1.0)})
    assert _places(provider)[:3] == [(0.1, 0.2, 0.3), (1.0, 0.5, 0.0), (0.0, 0.0, 1.0)]

    # the user moves both in the Hue app, and the bridge numbers and names them anew
    bridge.lights = [("left", (-0.9, -0.9, 0.0)), ("right", (0.7, -0.7, 0.1))]
    provider = await _again(mass, provider)
    assert _places(provider)[:3] == [(0.1, 0.2, 0.3), (0.7, -0.7, 0.1), (0.0, 0.0, 1.0)]

    provider.move_lights({left: None})
    assert _places(provider)[0] == (-0.9, -0.9, 0.0)
    assert set(provider.positions) == {first}
    # what the bridge said is there when it does not answer
    await bridge.close()
    provider = await _again(mass, provider)
    assert _places(provider)[:2] == [(-0.9, -0.9, 0.0), (0.7, -0.7, 0.1)]
    assert provider.silent_outputs == {hue}
    assert _keys(provider)[1] == right


@pytest.mark.usefixtures("bridge", "streamers")
async def test_positions_outlive_other_changes(mass: MusicAssistant) -> None:
    provider = await _zone_of(mass, await _add_mixed_zone(mass))
    hue, truss = provider.outputs
    left, _, _, _, third = _keys(provider)
    provider.move_lights({left: (0.5, 0.5, 0.5), third: (0.0, 1.0, 0.0)})

    wizard = Wizard(mass)

    async def change(output: Any, step: str, **values: Any) -> Any:
        await wizard.reconfigure(provider.instance_id)
        await wizard.choose("change")
        await wizard.submit("change_output", output=output.output_id)
        await wizard.submit(step, **values)
        await wizard.choose("save")
        return await _zone_of(mass, provider.instance_id)

    # a longer row puts its other lights elsewhere, and a shorter one loses some for now
    longer = await change(truss, "e131", count=5)
    assert _places(longer)[4] == (0.0, 1.0, 0.0)
    assert _places(longer)[6] == (1.0, 0.0, 0.0)
    await change(truss, "e131", count=2)
    assert _places(await change(truss, "e131", count=3))[4] == (0.0, 1.0, 0.0)

    # another area starts from its own places
    other = await change(hue, "hue_area", area=OTHER_AREA_ID)
    assert _places(other)[0] == (-1.0, 0.5, 0.0)
    back = await change(hue, "hue_area", area=AREA_ID)
    assert _places(back)[0] == (0.5, 0.5, 0.5)

    # nothing is left of an output that the user took away
    await wizard.reconfigure(provider.instance_id)
    await wizard.choose("remove")
    await wizard.submit("remove_output", output=hue.output_id)
    await wizard.choose("save")
    provider = await _zone_of(mass, provider.instance_id)
    provider.move_lights({f"{truss.output_id}/1": (0.0, 0.0, 0.0)})
    assert set(provider.positions) == {f"{truss.output_id}/1", third}


@pytest.mark.usefixtures("streamers")
async def test_a_zone_from_before_the_editor(mass: MusicAssistant, bridge: FakeHueBridge) -> None:
    provider = await _zone_of(mass, await _add_mixed_zone(mass))
    stored = json.loads(provider.get_setup_value("outputs"))
    [hue] = [output for output in stored if "services" in json.dumps(output)]
    del next(part for part in (hue, *hue.values()) if "services" in part)["services"]
    provider._update_setup_data("outputs", json.dumps(stored))
    lights = bridge.lights
    bridge.lights = []

    # the bridge does not tell which light is which, so those can not be moved yet
    provider = await _again(mass, provider)
    assert _keys(provider)[:2] == ["", ""]
    assert _places(provider)[0] == (-1.0, 0.5, 0.0)
    async with _page(mass, provider) as page:
        layout = await _ask(page, "layout")
        assert layout["outputs"][0]["is_silent"]
        await _ask(page, "move", 400, positions={"": [0, 0, 0]})
        bridge.lights = lights
        layout = await _ask(page, "layout", refresh=True)
        assert layout["outputs"][0]["lights"][0]["key"].endswith("/left/0")
    assert not provider.has_other_lights


@pytest.mark.usefixtures("streamers")
async def test_the_page_moves_and_resets(mass: MusicAssistant, bridge: FakeHueBridge) -> None:
    provider = await _zone_of(mass, await _add_mixed_zone(mass))
    async with _page(mass, provider) as page:
        async with page.get("") as response:
            assert response.status == 200
            assert "text/html" in response.headers["Content-Type"]
        async with page.get("%2e%2e/manifest.json") as response:
            assert response.status == 404
        async with page.get("api/layout") as response:
            assert response.status == 405

        layout = await _ask(page, "layout")
        # no keys of the bridge, and not where it is
        for secret in (APP_KEY, CLIENT_KEY, "192.0.2.7", "127.0.0.1"):
            assert secret not in json.dumps(layout)
        assert [output["positions_from"] for output in layout["outputs"]] == ["Hue", ""]
        left, right, first, *_ = [
            light["key"] for output in layout["outputs"] for light in output["lights"]
        ]

        await _ask(page, "move", positions={left: [0, 0, 1], first: [0.12345, 0, 0]})
        await _ask(page, "move", positions={right: [1, 1, 1]})
        assert _places(provider)[:3] == [(0.0, 0.0, 1.0), (1.0, 1.0, 1.0), (0.1235, 0.0, 0.0)]
        for wrong in ([0, 0], [0, 0, 1.1], [0, 0, "0"], [0, 0, True], "x", {"x": 0}):
            await _ask(page, "move", 400, positions={left: [0, 0, 0], right: wrong})
        async with page.post(
            "api/move", data=json.dumps({"positions": {left: [float("nan"), 0, 0]}})
        ) as sent:
            assert sent.status == 400
        await _ask(page, "move", 400, positions={"other/1": [0, 0, 0]})
        await _ask(page, "nothing", 400)
        assert _places(provider)[0] == (0.0, 0.0, 1.0)

        # a reset reads the bridge first
        bridge.lights[0] = ("left", (-0.4, 0.4, 0.4))
        layout = await _ask(page, "reset", keys=[left])
        assert layout["outputs"][0]["lights"][0]["moved"] is None
        assert _places(provider)[:2] == [(-0.4, 0.4, 0.4), (1.0, 1.0, 1.0)]

        await bridge.close()
        assert await _ask(page, "reset", 503, keys=[right, first]) == {"code": "silent"}
        assert _places(provider)[1:3] == [(1.0, 1.0, 1.0), (0.1235, 0.0, 0.0)]
        # the others need no bridge
        await _ask(page, "reset", keys=[first])
        assert _places(provider)[2] == (-1.0, 0.0, 0.0)


@pytest.mark.usefixtures("bridge", "streamers")
async def test_only_users_who_may_change_settings(mass: MusicAssistant) -> None:
    provider = await _zone_of(mass, await _add_mixed_zone(mass))
    asked = PAGE_SCOPE
    # the server asks for the right to change settings, and so does the plugin
    for number, scope in enumerate((asked, Scope.PLAYERS_READ)):
        async with _page(mass, provider, UserRole.USER, scope, f"guest{number}") as page:
            for command in ("layout", "move", "reset", "identify", "preview", "reload"):
                async with page.post(f"api/{command}", json={}) as response:
                    assert response.status == 403
            for path in ("", "events"):
                async with page.get(path) as response:
                    assert response.status == 403
    assert asked == Scope.CONFIG_PROVIDERS_WRITE


@pytest.mark.usefixtures("streamers")
async def test_lights_that_come_and_go(mass: MusicAssistant, bridge: FakeHueBridge) -> None:
    provider = await _zone_of(mass, await _add_mixed_zone(mass))
    left, right, *_ = _keys(provider)
    provider.move_lights({right: (0.2, 0.2, 0.2)})
    bridge.lights[0] = ("left", (-0.3, 0.3, 0.3))
    bridge.lights.insert(0, ("new", (0.0, 1.0, 0.0)))
    async with _page(mass, provider) as page, page.get("events") as events:
        assert await events.content.readline() == b": connected\n"
        await events.content.readline()
        layout = await _ask(page, "layout", refresh=True)
        assert layout["has_other_lights"]
        assert await events.content.readline() == b'data: ""\n'
        # until then the show goes on with the lights it has
        assert _keys(provider)[:2] == [left, right]
        assert _places(provider)[:2] == [(-0.3, 0.3, 0.3), (0.2, 0.2, 0.2)]
        await _ask(page, "reload")
        await until(lambda: mass.get_provider(provider.instance_id) not in (None, provider))
    provider = await _zone_of(mass, provider.instance_id)
    assert _keys(provider)[1:3] == [left, right]
    assert _places(provider)[:3] == [(0.0, 1.0, 0.0), (-0.3, 0.3, 0.3), (0.2, 0.2, 0.2)]


@pytest.mark.usefixtures("bridge", "streamers")
async def test_pages_hear_who_moved_lights(mass: MusicAssistant) -> None:
    provider = await _zone_of(mass, await _add_mixed_zone(mass))
    async with _page(mass, provider) as page, page.get("events") as events:
        await events.content.readline()
        await events.content.readline()
        await _ask(page, "move", positions={_keys(provider)[2]: [0, 0, 0]}, source="me")
        assert await events.content.readline() == b'data: "me"\n'


async def test_flashing_without_music(
    mass: MusicAssistant,
    bridge: FakeHueBridge,
    streamers: list[FakeStreamer],
    receiver: Receiver,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await mass.config.setup_provider(DOMAIN)  # imports the plugin
    _use_receiver(monkeypatch, receiver)
    provider = await _zone_of(mass, await _add_mixed_zone(mass))
    left, _, first, *_ = _keys(provider)
    async with _page(mass, provider) as page:
        # another app has the bridge
        bridge.active = {OTHER_AREA_ID}
        assert await _ask(page, "identify", 503, keys=[left]) == {"code": "busy"}
        assert bridge.actions == []
        bridge.active = set()
        await _ask(page, "identify", keys=[first])
        await until(lambda: any(p.slots[:3] == b"\xff\xff\xff" for p in receiver.waiting()))
        # only the lights that are asked for are taken over
        assert bridge.actions == []
        await _ask(page, "identify", keys=[left])
        await until(lambda: streamers and any(_red(f, 0) > 0.9 for f in streamers[-1].frames))
        assert all(_red(frame, 1) < 0.1 for frame in streamers[-1].frames)

        # music takes over at once
        await _play(provider)
        await until(lambda: provider.zone.is_active)
        await until(lambda: any(_red(f, 1) > 0.2 for f in streamers[-1].frames))
        await _ask(page, "identify", 400, keys=[])
    await mass.config.remove_provider_config(provider.instance_id)
    assert bridge.active == set()


def _red(frame: list[Any], channel: int) -> float:
    """Return the red of a channel, from 0 to 1."""
    return float(frame[channel].red / 65535)


@pytest.mark.usefixtures("streamers")
async def test_flashing_needs_an_answer(mass: MusicAssistant, bridge: FakeHueBridge) -> None:
    provider = await _zone_of(mass, await _add_mixed_zone(mass))
    await bridge.close()
    async with _page(mass, provider) as page:
        answer = await _ask(page, "identify", 503, keys=[_keys(provider)[0]])
        assert answer == {"code": "unreachable"}


@pytest.mark.usefixtures("bridge", "streamers")
async def test_previews(mass: MusicAssistant) -> None:
    provider = await _zone_of(mass, await _add_mixed_zone(mass))
    texts = json.loads(
        (FOLDER.parents[1] / "web" / DOMAIN / "src/translations/en.json").read_text()
    )
    async with _page(mass, provider) as page:
        for effect in (await _ask(page, "layout"))["previews"]:
            assert f"effect.{effect}" in texts
            preview = await _ask(page, "preview", effect=effect)
            assert len(preview["frames"]) == preview["count"] * 5 * 3 * 4 / 3
        await _ask(page, "preview", 400, effect="disco")


async def test_a_running_show_follows_the_lights(
    mass: MusicAssistant, receiver: Receiver, monkeypatch: pytest.MonkeyPatch
) -> None:
    wizard = Wizard(mass)
    await wizard.add()
    await wizard.choose("add_e131")
    await wizard.submit("e131", **_e131(count=3))
    _use_receiver(monkeypatch, receiver)
    await wizard.choose("save")
    provider = await _zone_of(mass, wizard.instance_id)
    await _play(provider)
    await until(receiver.waiting)
    session = provider.zone._session
    provider.move_lights({_keys(provider)[0]: (0.0, 0.0, 1.0)})
    await asyncio.sleep(0.1)
    receiver.waiting()
    await until(receiver.waiting)
    assert provider.zone._session is session
    assert provider.zone._stage[0].position == (0.0, 0.0, 1.0)


def test_stored_positions() -> None:
    positions = {"b/1": (0.0, 0.5, -1.0), "a/1": (1.0, 0.0, 0.0)}
    assert load_positions(dump_positions(positions)) == positions
    assert load_positions("") == {}
    assert load_positions("[1]") == load_positions("{") == {}
    assert load_positions('{"a": [0, 0, 5], "b": [0, 0, 1]}') == {"b": (0.0, 0.0, 1.0)}
    with pytest.raises(ValueError, match="three numbers"):
        read_position([0, 0, float("nan")])


def test_the_app_does_not_list_the_page() -> None:
    assert "page" not in json.loads((FOLDER / "manifest.json").read_text())
    assert (FOLDER / "web" / "index.html").is_file()


@pytest.mark.usefixtures("bridge", "streamers")
async def test_the_setup_opens_the_page(mass: MusicAssistant) -> None:
    instance_id = await _add_mixed_zone(mass)
    provider = await _zone_of(mass, instance_id)
    admin = await mass.webserver.auth.create_user("admin", UserRole.ADMIN)
    wizard = Wizard(mass)
    with user_auth_context(admin):
        await wizard.reconfigure(instance_id)
    assert wizard.options("action")["place"]
    await wizard.choose("place")
    assert (wizard.step.type, wizard.step.step_id) == (FlowStepType.EXTERNAL, "place")
    url = wizard.step.url
    assert url is not None
    assert url.startswith(f"{mass.webserver.base_url}/provider_page/")

    path = url.removeprefix(mass.webserver.base_url)
    base = f"http://127.0.0.1:{mass.webserver.publish_port}{path}"
    async with aiohttp.ClientSession(base, trust_env=False) as page:
        async with page.get("") as response:
            assert response.status == 200
        # the setup goes back to its menu, and saving there keeps what the page did
        await until(lambda: wizard._latest().type is FlowStepType.FORM)
        await _ask(page, "move", positions={_keys(provider)[0]: [0, 0, 1]})
    wizard.step = wizard._latest()
    await wizard.choose("save")
    assert wizard.instance_id == instance_id
    assert _places(await _zone_of(mass, instance_id))[0] == (0.0, 0.0, 1.0)


@pytest.mark.usefixtures("bridge", "streamers")
async def test_the_setup_offers_the_page_only_when_it_can_open(mass: MusicAssistant) -> None:
    instance_id = await _add_mixed_zone(mass)
    wizard = Wizard(mass)
    # nobody to open it for
    await wizard.reconfigure(instance_id)
    assert "place" not in wizard.options("action")
    await wizard.choose("place")
    assert wizard.step.errors
