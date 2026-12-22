"""Guests can only join or leave the party audio with their own phone."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from music_assistant_models.errors import InsufficientPermissions

from house_party.provider import HousePartyPlugin

from .fakes import fake_mass


@pytest.fixture
def plugin() -> HousePartyPlugin:
    plugin = HousePartyPlugin.__new__(HousePartyPlugin)
    plugin.mass = fake_mass()
    plugin.logger = MagicMock()
    plugin.config = MagicMock()
    plugin._session = MagicMock(
        queue_id="venue", add_guest_listener=AsyncMock(), remove_guest_listener=AsyncMock()
    )
    plugin._session_lock = asyncio.Lock()
    plugin._listeners = set()
    return plugin


async def test_a_phone_joins_and_leaves(plugin: HousePartyPlugin) -> None:
    with patch("house_party.provider.check_listen_in_access") as check:
        assert (await plugin.listen_in("phone"))["queue_id"] == "venue"
        assert plugin._listeners == {"phone"}

        await plugin.stop_listen_in("phone")
        assert plugin._listeners == set()

    assert [call.args for call in check.call_args_list] == [(plugin.mass, "phone")] * 2


async def test_another_player_is_refused(plugin: HousePartyPlugin) -> None:
    refuse = patch(
        "house_party.provider.check_listen_in_access", side_effect=InsufficientPermissions("no")
    )
    with refuse, pytest.raises(InsufficientPermissions):
        await plugin.listen_in("speaker")
    with refuse, pytest.raises(InsufficientPermissions):
        await plugin.stop_listen_in("speaker")

    assert isinstance(plugin._session, MagicMock)
    plugin._session.add_guest_listener.assert_not_awaited()
    plugin._session.remove_guest_listener.assert_not_awaited()
