"""Light Controller for Music Assistant."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from music_assistant_models.config_entries import ProviderConfig
    from music_assistant_models.provider import ProviderManifest

    from music_assistant.mass import MusicAssistant
    from music_assistant.models import ProviderInstanceType


async def setup(
    mass: MusicAssistant, manifest: ProviderManifest, config: ProviderConfig
) -> ProviderInstanceType:
    """
    Return the plugin for one zone.

    :param mass: The Music Assistant server.
    :param manifest: The manifest of the plugin.
    :param config: The settings of the zone.
    """
    from music_assistant.helpers.util import import_module_in_thread  # noqa: PLC0415

    module = await import_module_in_thread(".provider", __name__)
    return cast(
        "ProviderInstanceType", module.LightControllerProvider(mass, manifest, config, set())
    )
