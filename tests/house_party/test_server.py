"""The plugin in a real server: what it takes over from Party, its links and its pages."""

import asyncio
import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock
from urllib.parse import urljoin

import aiohttp
import pytest
from music_assistant_models.auth import User
from music_assistant_models.config_entries import ConfigActionResult
from music_assistant_models.enums import ConfigEntryType, EventType
from music_assistant_models.errors import InsufficientPermissions

from house_party.links import SCREEN_USERNAME, build_guest_url, build_tv_url
from music_assistant.controllers.webserver.helpers.auth_middleware import user_auth_context
from music_assistant.helpers.guest_access import get_or_create_guest_user
from music_assistant.mass import MusicAssistant
from music_assistant.models.plugin import PluginProvider

DOMAIN = "house_party"
FOLDER = Path(__file__).parents[2] / "providers" / DOMAIN


async def _start(mass: MusicAssistant) -> PluginProvider:
    await mass.config.setup_provider(DOMAIN)
    await _settle(mass)
    provider = mass.get_provider(DOMAIN)
    assert isinstance(provider, PluginProvider)
    return provider


async def _settle(mass: MusicAssistant) -> None:
    """Wait for the tasks a provider starts once it is loaded."""
    for task in list(mass._tracked_tasks.values()):
        if DOMAIN in task.get_name():
            await task


def _values(mass: MusicAssistant, domain: str) -> dict[str, Any]:
    return dict(mass.config.get(f"providers/{domain}/values") or {})


async def _start_party(mass: MusicAssistant, **values: Any) -> None:
    """Start the built-in Party plugin with some settings."""
    if not mass.config.get("providers/party"):
        await mass.config.create_builtin_provider_config("party")
    await mass.config.save_provider_config("party", {"enabled": True}, "party")
    await mass.config.save_provider_config("party", values, "party")


async def test_the_first_start_takes_over_from_party(mass: MusicAssistant) -> None:
    await _start_party(mass, party_name="Garden", enable_guest_access=True, boost_limit=7)
    secret = mass.config.encrypt_string("example-pin")
    mass.config.set("providers/party/values/host_pin", secret)

    provider = await _start(mass)

    assert provider.config.get_value("party_name") == "Garden"
    assert provider.config.get_value("enable_guest_access") is True
    assert provider.config.get_value("boost_limit") == 7
    assert provider.config.get_value("host_pin") == "example-pin"
    assert _values(mass, DOMAIN)["host_pin"].startswith(secret[:10])
    assert mass.config.get("providers/party/enabled") is False
    assert mass.get_provider("party") is None
    assert _values(mass, "party")["party_name"] == "Garden"


async def test_party_is_left_alone_after_that(mass: MusicAssistant) -> None:
    await _start_party(mass, party_name="Garden")
    await _start(mass)
    await mass.config.save_provider_config(DOMAIN, {"party_name": "Attic"}, DOMAIN)
    await _start_party(mass, party_name="Cellar", boost_limit=9)

    await mass.config.save_provider_config(DOMAIN, {"enabled": False}, DOMAIN)
    await mass.config.save_provider_config(DOMAIN, {"enabled": True}, DOMAIN)
    await _settle(mass)

    provider = mass.get_provider(DOMAIN)
    assert isinstance(provider, PluginProvider)
    assert provider.config.get_value("party_name") == "Attic"
    assert provider.config.get_value("boost_limit") != 9
    assert mass.get_provider("party") is not None


async def test_it_starts_without_party(mass: MusicAssistant) -> None:
    mass.config.remove("providers/party")

    provider = await _start(mass)

    assert provider.available
    assert mass.config.get("providers/party") is None
    assert _values(mass, DOMAIN)["party_taken_over"] is True


async def test_the_tv_link_signs_in_until_it_is_revoked(mass: MusicAssistant) -> None:
    provider = await _start(mass)
    auth = mass.webserver.auth
    assert await _tv_code(provider) is None

    await provider.handle_config_action("create_tv_link")
    first = await _tv_code(provider)
    assert first is not None
    assert await auth._exchange_join_code(first)
    token = await auth._exchange_join_code(first)
    assert token

    await provider.handle_config_action("replace_tv_link")
    second = await _tv_code(provider)
    assert second not in (None, first)
    assert await auth._exchange_join_code(first) is None
    assert await auth.authenticate_with_token(token) is None

    await provider.handle_config_action("revoke_tv_link")
    assert await _tv_code(provider) is None


async def test_switching_it_off_ends_only_its_own_links(mass: MusicAssistant) -> None:
    provider = await _start(mass)
    auth = mass.webserver.auth
    viewer = await get_or_create_guest_user(mass, "dashboard_viewer", "Dashboard Viewer")
    cast_code, _ = await auth.generate_join_code(viewer, max_uses=0)
    await provider.handle_config_action("create_tv_link")
    tv_code = await _tv_code(provider)
    assert tv_code

    await mass.config.save_provider_config(DOMAIN, {"enabled": False}, DOMAIN)

    assert await auth._exchange_join_code(tv_code) is None
    assert await auth._exchange_join_code(cast_code)


async def test_the_pages_are_served(mass: MusicAssistant) -> None:
    provider = await _start(mass)
    base = f"http://127.0.0.1:{mass.webserver.publish_port}"
    asset = next((FOLDER / "web" / "assets").glob("*.js")).name
    async with aiohttp.ClientSession(base, trust_env=False) as session:
        for path, status in (
            ("/house_party/guest?join=ABC", 200),
            ("/house_party/screen", 200),
            (f"/house_party/assets/{asset}", 200),
            ("/house_party/%2e%2e/manifest.json", 404),
            ("/house_party/..%2fmanifest.json", 404),
            ("/house_partyx", 404),
            ("/house_party/nothing", 404),
        ):
            async with session.get(path) as response:
                assert response.status == status, path
        for path in ("/house_party", "/house_party/"):
            async with session.get(path) as response:
                assert (response.status, response.url.path) == (200, "/house_party/screen")

    # the menu entry opens the screen, signed in once
    page = await provider.handle_page_request(MagicMock(), "")
    route, code = page.headers["Location"].split("?code=")
    assert page.status == 302
    # also below the path that Home Assistant opens the server under
    address = "http://192.0.2.10/ingress/provider_page/session/"
    assert urljoin(address, route) == "http://192.0.2.10/ingress/house_party/screen"
    assert await mass.webserver.auth._exchange_join_code(code)
    assert await mass.webserver.auth._exchange_join_code(code) is None


@pytest.mark.parametrize("external", ["https://music.example.com", None])
def test_urls(external: str | None) -> None:
    mass = MagicMock()
    mass.webserver.base_url = "http://192.0.2.10:8095"
    mass.webserver.external_url = external

    base = external or mass.webserver.base_url
    assert build_guest_url(mass, "ABC") == f"{base}/house_party/guest?join=ABC"
    assert build_tv_url(mass, "ABC") == "http://192.0.2.10:8095/house_party/screen?tv=ABC"


async def test_just_us_mode_goes_on_with_the_party(mass: MusicAssistant) -> None:
    provider = await _start(mass)
    read_config: Any = mass.command_handlers["house_party/config"].target
    set_just_us: Any = mass.command_handlers["house_party/just_us"].target
    events: list[Any] = []
    mass.subscribe(lambda event: events.append(event.data), EventType.PROVIDER_EVENT)

    async def is_on() -> bool:
        """Return what the pages are told, and check that it is stored too."""
        config = await read_config()
        assert _values(mass, DOMAIN).get("just_us", False) is config.just_us
        return bool(config.just_us)

    async def switch(user: User | None, *, enabled: bool) -> None:
        with user_auth_context(user):
            await set_just_us(enabled)

    screen = await get_or_create_guest_user(mass, SCREEN_USERNAME, "Screen")
    guest = await get_or_create_guest_user(mass, "party_guest", "Guest")
    assert not await is_on()
    # the party screen has only the account of a guest
    await switch(screen, enabled=True)
    assert await is_on()
    for refused in (guest, None):
        with pytest.raises(InsufficientPermissions):
            await switch(refused, enabled=False)
    assert await is_on()

    await mass.config.save_provider_config(DOMAIN, {"just_us": False}, DOMAIN)
    assert not await is_on()
    await _settle(mass)
    # the same party: a reload would forget its guests
    assert mass.get_provider(DOMAIN) is provider
    assert f"load_provider_{DOMAIN}" not in mass._tracked_timers
    await asyncio.sleep(0)
    assert events == [{"event": "config_updated"}] * 2


async def test_every_setting_has_its_text(mass: MusicAssistant) -> None:
    provider = await _start(mass)
    texts = json.loads((FOLDER / "strings.json").read_text())
    entries = await provider.get_config_entries()

    assert {entry.key for entry in entries} == set(texts["config_entries"])
    assert {entry.category for entry in entries} - {"generic"} == set(texts["config_categories"])


async def _tv_code(provider: PluginProvider) -> str | None:
    """Return the code of the TV link as the settings show it."""
    entries = await provider.get_config_entries()
    assert not isinstance(entries, ConfigActionResult)
    entry = next(entry for entry in entries if entry.key == "tv_link_url")
    assert entry.type is ConfigEntryType.LABEL
    url = (entry.translation_params or [""])[0]
    return url.split("?tv=")[1] if url else None
