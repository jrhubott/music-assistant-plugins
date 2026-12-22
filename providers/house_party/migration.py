"""
Takes over from the built-in Party plugin, once.

The first start copies the settings of Party and then switches Party off. Party keeps its own
settings, so it can be switched on again; this plugin then leaves it alone.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from music_assistant.constants import CONF_ENABLED, CONF_PROVIDERS

if TYPE_CHECKING:
    import logging

    from music_assistant.mass import MusicAssistant

PARTY = "party"
CONF_TAKEN_OVER = "party_taken_over"


def copy_party_settings(mass: MusicAssistant, instance_id: str) -> None:
    """
    Copy the stored settings of Party, except those this plugin already has a value for.

    Works on the stored values: only settings that differ from their default are stored, and
    passwords stay encrypted, as both plugins use the key of the server.

    :param mass: The MusicAssistant instance.
    :param instance_id: The instance id of this plugin.
    """
    own = f"{CONF_PROVIDERS}/{instance_id}/values"
    stored = mass.config.get(own) or {}
    if stored.get(CONF_TAKEN_OVER):
        return
    party = (mass.config.get(f"{CONF_PROVIDERS}/{PARTY}") or {}).get("values") or {}
    mass.config.set(own, {**party, **stored})


async def switch_off_party(mass: MusicAssistant, instance_id: str, logger: logging.Logger) -> None:
    """
    Switch Party off, now that this plugin has its settings and runs.

    :param mass: The MusicAssistant instance.
    :param instance_id: The instance id of this plugin.
    :param logger: The logger of this plugin.
    """
    if mass.config.get(f"{CONF_PROVIDERS}/{instance_id}/values/{CONF_TAKEN_OVER}"):
        return
    party = mass.config.get(f"{CONF_PROVIDERS}/{PARTY}")
    if party and party.get(CONF_ENABLED, True):
        await mass.config.save_provider_config(PARTY, {CONF_ENABLED: False}, PARTY)
        logger.info("Took over the settings of the Party plugin and switched it off")
    mass.config.set_raw_provider_config_value(
        instance_id, CONF_TAKEN_OVER, value=True, immediate=True
    )
