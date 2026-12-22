"""House Party for Music Assistant."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .migration import copy_party_settings
from .provider import HousePartyPlugin

if TYPE_CHECKING:
    from music_assistant_models.config_entries import ProviderConfig
    from music_assistant_models.provider import ProviderManifest

    from music_assistant.mass import MusicAssistant
    from music_assistant.models import ProviderInstanceType


async def setup(
    mass: MusicAssistant, manifest: ProviderManifest, config: ProviderConfig
) -> ProviderInstanceType:
    """
    Return the plugin, with the settings of the built-in Party plugin on the first start.

    :param mass: The Music Assistant server.
    :param manifest: The manifest of the plugin.
    :param config: The settings of the plugin.
    """
    # the server reads the stored settings again once the plugin exists
    copy_party_settings(mass, config.instance_id)
    return HousePartyPlugin(mass, manifest, config, set())
