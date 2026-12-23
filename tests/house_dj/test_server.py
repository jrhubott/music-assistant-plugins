"""House DJ in a real server: what it takes over from AI Radio, its page and its menu entry."""

from __future__ import annotations

import asyncio
import json
import shutil
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import pytest
from music_assistant_models.auth import UserRole
from music_assistant_models.enums import PlaybackState, ProviderFeature
from music_assistant_models.player_queue import PlayerQueue
from music_assistant_models.queue_item import QueueItem

from music_assistant.controllers.player_queues.state import PlayerQueueData
from music_assistant.controllers.webserver.helpers.auth_middleware import user_auth_context
from music_assistant.helpers import plugin_engines
from music_assistant.mass import MusicAssistant
from music_assistant.models.plugin import AIEngine, PluginProvider, TTSEngine

DOMAIN = "house_dj"
OLD = "ai_radio"
FOLDER = Path(__file__).parents[2] / "providers" / DOMAIN
SECTION = {"id": "link", "name": "Link", "type": "ai_text", "prompt": "Link the songs."}
HOST = {
    "id": "night_owl",
    "name": "Night Owl",
    "instructions": "Whisper.",
    "tts_engine": "",
    "language": "",
    "options": {},
    "section_ids": ["link"],
    "section_order": [{"when": "between_songs", "flow": [{"MUST": "link"}]}],
    "merge_section_id": "",
}
SHOW = {
    "id": "late_show",
    "name": "Late Show",
    "source_playlist_id": "1",
    "source_playlist_provider": "library",
    "host_id": "night_owl",
}


@pytest.fixture
def engines(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Give the server one engine that writes and one that speaks; empty it to take them away."""
    plugin = MagicMock(spec=PluginProvider, instance_id="voices", domain="voices")
    plugin.name = "Voices"
    available: dict[str, Any] = {
        ProviderFeature.AI_QUERY: [AIEngine(id="writer", name="Writer", provider=plugin)],
        ProviderFeature.TTS: [TTSEngine(id="speaker", name="Speaker", provider=plugin)],
    }

    async def collect(_mass: Any, feature: ProviderFeature, _get: Any) -> list[Any]:
        return list(available.get(feature, []))

    monkeypatch.setattr(plugin_engines, "_collect_engines", collect)
    return available


async def _settle(mass: MusicAssistant) -> None:
    """Wait for the tasks a provider starts once it is loaded."""
    for task in list(mass._tracked_tasks.values()):
        if DOMAIN in task.get_name() or OLD in task.get_name():
            await task


async def _start_ai_radio(mass: MusicAssistant) -> Any:
    """Start the built-in AI Radio plugin with a host, a show and some options."""
    step = await mass.config.setup_provider(OLD)
    await mass.config.submit_setup_flow(
        step.flow_id,
        {
            "ai_engine": "voices/writer",
            "tts_engine": "voices/speaker",
            "weather_city": "Springfield",
            "weather_country": "US",
        },
    )
    await _settle(mass)
    old: Any = mass.get_provider(OLD)
    await old.save_section(SECTION)
    await old.save_host(HOST)
    await old.save_station(SHOW)
    await mass.config.save_provider_config(
        OLD, {"weather_timeout_seconds": 21, "tts_loudness_boost": -3}, old.instance_id
    )
    await _settle(mass)
    old = mass.get_provider(OLD)
    assert old is not None
    return old


async def _start(mass: MusicAssistant) -> Any:
    step = await mass.config.setup_provider(DOMAIN)
    await _settle(mass)
    provider: Any = mass.get_provider(DOMAIN)
    assert provider is not None, step
    return provider


def _stored(mass: MusicAssistant, key: str) -> Any:
    return mass.config.get(f"providers/{DOMAIN}/{key}")


async def _show_entries(mass: MusicAssistant, instance_id: str) -> list[Any]:
    return [item async for item in mass.music.radio.iter_library_items(provider=instance_id)]


@pytest.mark.usefixtures("engines")
async def test_the_first_start_takes_over_from_ai_radio(mass: MusicAssistant) -> None:
    old = await _start_ai_radio(mass)
    old_folder = Path(mass.storage_path) / OLD / old.instance_id
    before = {file.name: file.read_bytes() for file in old_folder.iterdir()}
    (entry,) = await _show_entries(mass, old.instance_id)
    user = await mass.webserver.auth.create_user("example-listener", UserRole.USER)
    with user_auth_context(user):
        await mass.music.set_item_favorite(entry.uri, favorite=True)

    provider = await _start(mass)

    assert [host["name"] for host in await provider.list_hosts() if host["id"] == HOST["id"]]
    assert [show["id"] for show in await provider.list_stations()] == ["late_show"]
    assert provider.config.get_value("weather_timeout_seconds") == 21
    assert provider.config.get_value("tts_loudness_boost") == -3
    assert provider.config.get_value("weather_city") == "Springfield"
    # AI Radio is off, with everything it had
    assert mass.config.get(f"providers/{old.instance_id}/enabled") is False
    assert mass.get_provider(OLD) is None
    assert {file.name: file.read_bytes() for file in old_folder.iterdir()} == before
    # the show is the same entry of the library
    (moved,) = await _show_entries(mass, provider.instance_id)
    assert moved.item_id == entry.item_id
    with user_auth_context(user):
        assert (await mass.music.radio.get_library_item(entry.item_id)).favorite
    assert {mapping.provider_domain for mapping in moved.provider_mappings} == {DOMAIN}
    assert await _show_entries(mass, old.instance_id) == []


@pytest.mark.usefixtures("engines")
async def test_ai_radio_is_left_alone_after_that(mass: MusicAssistant) -> None:
    old = await _start_ai_radio(mass)
    provider = await _start(mass)
    await provider.delete_station("late_show")
    await mass.config.save_provider_config(OLD, {"enabled": True}, old.instance_id)
    await _settle(mass)

    await mass.config.save_provider_config(DOMAIN, {"enabled": False}, DOMAIN)
    await mass.config.save_provider_config(DOMAIN, {"enabled": True}, DOMAIN)
    await _settle(mass)

    again: Any = mass.get_provider(DOMAIN)
    assert await again.list_stations() == []
    assert mass.get_provider(OLD) is not None


async def test_ai_radio_stays_on_when_house_dj_cannot_start(
    mass: MusicAssistant, engines: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    old = await _start_ai_radio(mass)
    (entry,) = await _show_entries(mass, old.instance_id)

    def fail(*_args: Any) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as broken:
        broken.setattr(shutil, "copyfile", fail)
        await mass.config.setup_provider(DOMAIN)
        await _settle(mass)

    assert mass.get_provider(DOMAIN) is None
    assert mass.get_provider(OLD) is not None
    assert [item.item_id for item in await _show_entries(mass, old.instance_id)] == [entry.item_id]

    # what changed in AI Radio since then still comes along
    await old.save_station({**SHOW, "name": "Later Show"})
    provider = await _start(mass)
    assert [show["name"] for show in await provider.list_stations()] == ["Later Show"]


@pytest.mark.usefixtures("engines")
async def test_a_takeover_that_was_cut_off_is_finished(mass: MusicAssistant) -> None:
    old = await _start_ai_radio(mass)
    (entry,) = await _show_entries(mass, old.instance_id)
    # the server stopped right after AI Radio was switched off
    await mass.config.save_provider_config(OLD, {"enabled": False}, old.instance_id)

    provider = await _start(mass)

    assert [show["id"] for show in await provider.list_stations()] == ["late_show"]
    assert [item.item_id for item in await _show_entries(mass, DOMAIN)] == [entry.item_id]
    assert _stored(mass, "values")["ai_radio_taken_over"] is True


async def test_it_only_asks_for_an_engine_that_is_gone(
    mass: MusicAssistant, engines: dict[str, Any]
) -> None:
    await _start_ai_radio(mass)
    voice = engines[ProviderFeature.TTS][0]
    engines[ProviderFeature.TTS] = [TTSEngine(id="other", name="Other", provider=voice.provider)]

    step = await mass.config.setup_provider(DOMAIN)

    assert mass.get_provider(DOMAIN) is None
    keys = {entry.key for entry in step.entries}
    assert not any(key.startswith("weather") for key in keys)
    assert mass.get_provider(OLD) is not None


@pytest.mark.usefixtures("engines")
async def test_it_asks_for_its_engines_without_ai_radio(mass: MusicAssistant) -> None:
    step = await mass.config.setup_provider(DOMAIN)

    assert mass.get_provider(DOMAIN) is None
    assert "weather_city" in {entry.key for entry in step.entries}


@pytest.mark.usefixtures("engines")
async def test_unplayed_breaks_of_ai_radio_leave_the_queue(mass: MusicAssistant) -> None:
    await _start_ai_radio(mass)
    provider = await _start(mass)
    breaks = [_queue_item(f"break{number}", {"ai_radio_prompt": "x"}) for number in range(2)]
    songs = [_queue_item(f"song{number}", {}) for number in range(3)]
    items = [songs[0], breaks[0], songs[1], breaks[1], songs[2]]
    queues = MagicMock()
    queues.get.return_value = MagicMock(items=len(items))
    queues.items.return_value = items
    # the player already has the first break
    queues.committed_index.return_value = 1
    provider.mass = MagicMock(player_queues=queues)

    provider._remove_old_breaks("den")

    queues.update_items.assert_called_once_with("den", [songs[0], breaks[0], songs[1], songs[2]])


@pytest.mark.usefixtures("engines")
async def test_the_page_and_its_commands(mass: MusicAssistant) -> None:
    await _start_ai_radio(mass)
    await _start(mass)
    async with _page(mass, UserRole.ADMIN) as page:
        async with page.get("") as response:
            assert response.status == 200
            assert "text/html" in response.headers["Content-Type"]
        async with page.get("%2e%2e/manifest.json") as response:
            assert response.status == 404
        async with page.post("api/context", json={}) as response:
            context = await response.json()
            assert context == {"can_edit": True, "can_pick_dj": True, "players": []}
        async with page.post("api/stations/list", json={}) as response:
            assert [show["id"] for show in await response.json()] == ["late_show"]
        async with page.post("api/playlists", json={}) as response:
            assert isinstance(await response.json(), list)
        async with page.post("api/hosts/get", json={"host_id": "nobody"}) as response:
            assert response.status == 400
            assert "nobody" in (await response.json())["message"]
        async with page.post("api/config/save", json={}) as response:
            assert response.status == 400


@pytest.mark.usefixtures("engines")
async def test_the_page_checks_what_a_user_may_do(mass: MusicAssistant) -> None:
    await _start_ai_radio(mass)
    provider = await _start(mass)
    async with _page(mass, UserRole.USER) as page:
        async with page.post("api/context", json={}) as response:
            assert (await response.json())["can_edit"] is False
        async with page.post("api/stations/list", json={}) as response:
            assert response.status == 200
        async with page.post("api/stations/delete", json={"station_id": "late_show"}) as response:
            assert response.status == 403
    assert await provider.list_stations()


@pytest.mark.usefixtures("engines")
async def test_the_page_hears_about_changes(mass: MusicAssistant) -> None:
    await _start_ai_radio(mass)
    provider = await _start(mass)
    async with _page(mass, UserRole.ADMIN) as page, page.get("events") as response:
        assert response.headers["Content-Type"].startswith("text/event-stream")
        assert await response.content.readline() == b": connected\n"
        await response.content.readline()
        await provider.delete_station("late_show")
        assert await response.content.readline() == b"data: stations_updated\n"


@pytest.mark.usefixtures("engines")
async def test_the_menu_entry_makes_a_show_once(
    mass: MusicAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _start_ai_radio(mass)
    provider = await _start(mass)
    playlist = MagicMock(item_id="7", provider="library")
    playlist.name = "Road Trip"
    monkeypatch.setattr(mass.music, "get_item_by_uri", AsyncMock(return_value=playlist))
    play = AsyncMock()
    monkeypatch.setattr(mass.player_queues, "play_media", play)

    for _ in range(2):
        result = await provider.handle_menu_action("play_show", "library://playlist/7", "den")
        assert result.message

    shows = [show for show in await provider.list_stations() if show["source_playlist_id"] == "7"]
    assert len(shows) == 1
    assert shows[0]["name"].endswith("Road Trip")
    play.assert_awaited_with("den", f"{DOMAIN}://radio/{shows[0]['id']}")


@pytest.mark.usefixtures("engines")
async def test_its_cover_is_served(mass: MusicAssistant) -> None:
    await _start_ai_radio(mass)
    provider = await _start(mass)
    (entry,) = await _show_entries(mass, DOMAIN)

    image = entry.metadata.images[0]
    data = await mass.metadata.get_thumbnail(image.path, image.provider, size=64)

    assert data
    assert await provider.resolve_image("../manifest.json") is None


def test_every_text_is_there() -> None:
    strings = json.loads((FOLDER / "strings.json").read_text())
    manifest = json.loads((FOLDER / "manifest.json").read_text())
    assert strings["manifest"]["description"] == manifest["description"]
    assert strings["page"]["label"] == manifest["page"]["label"]
    for action in manifest["menu_actions"]:
        assert strings["menu_actions"][action["id"]]["label"] == action["label"]


@asynccontextmanager
async def _page(mass: MusicAssistant, role: UserRole) -> AsyncGenerator[aiohttp.ClientSession]:
    """Open the page as a user with a role, as the app does."""
    user = await mass.webserver.auth.create_user(f"example-{role.value}", role)
    provider = mass.get_provider(DOMAIN)
    assert provider is not None
    page = provider.manifest.page
    assert page is not None
    path = mass.webserver.provider_pages.create_address(user.user_id, provider, page.scope)
    base = f"http://127.0.0.1:{mass.webserver.publish_port}/{path}"
    async with aiohttp.ClientSession(base, trust_env=False) as session:
        yield session


def _queue_item(name: str, attributes: dict[str, Any]) -> QueueItem:
    item = QueueItem(queue_id="den", queue_item_id=name, name=name, duration=10)
    item.extra_attributes = attributes
    return item


@pytest.mark.usefixtures("engines")
async def test_next_goes_to_the_next_song_instead_of_the_break(
    mass: MusicAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real Next of the server puts the queue on the break, and House DJ moves it on."""
    step = await mass.config.setup_provider(DOMAIN)
    await mass.config.submit_setup_flow(
        step.flow_id, {"ai_engine": "voices/writer", "tts_engine": "voices/speaker"}
    )
    await _settle(mass)
    provider: Any = mass.get_provider(DOMAIN)
    assert provider is not None
    items = [QueueItem(queue_id="den", queue_item_id=i, name=i, duration=200) for i in "abc"]
    items[1].extra_attributes = {"house_dj_queue_dj": True, "house_dj_gap_next_id": "c"}
    queue = PlayerQueue(
        queue_id="den", active=True, display_name="Den", available=True, items=len(items)
    )
    queue.state = PlaybackState.PLAYING
    queue.current_index, queue.current_item = 0, items[0]
    controller: Any = mass.player_queues
    controller._queue_data["den"] = PlayerQueueData(queue=queue, items=items)
    monkeypatch.setattr(mass.players, "get_player", lambda *_args, **_kwargs: None)
    moved: list[int] = []
    arrived = asyncio.Event()

    async def _move(_queue_id: str, index: int, _starts_player: bool) -> None:
        moved.append(index)
        arrived.set()

    monkeypatch.setattr(controller, "_move_to_index", _move)
    provider._arm_dj_state("den", next(iter(provider._hosts)))
    controller.signal_update("den")
    await asyncio.sleep(0.05)

    await controller.next("den")
    await asyncio.wait_for(arrived.wait(), 5)

    assert moved == [2]
    assert "house_dj_aired_at" not in items[1].extra_attributes
