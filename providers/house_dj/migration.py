"""
Takes over from the built-in AI Radio plugin, once.

Until House DJ has started, AI Radio is in charge: each attempt to start copies its settings, hosts,
shows and DJs again, and leaves AI Radio on. The first start that succeeds switches AI Radio off.
AI Radio keeps its own files and settings, so it can be switched on again; House DJ then leaves it
alone.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Any

from music_assistant.constants import CONF_ENABLED, CONF_PROVIDERS

from .constants import CONF_AI_ENGINE, CONF_TTS_ENGINE

if TYPE_CHECKING:
    from music_assistant_models.config_entries import ConfigValueType

    from music_assistant.mass import MusicAssistant

AI_RADIO = "ai_radio"
CONF_TAKEN_OVER = "ai_radio_taken_over"
FILES = ("sections.json", "hosts.json", "stations.json", "queue_dj.json")
# the attribute that marks an item of a queue as a break of AI Radio
ATTR_AI_RADIO_PROMPT = "ai_radio_prompt"


def find_ai_radio(mass: MusicAssistant) -> str | None:
    """
    Return the instance id of AI Radio, or None when it was never set up.

    :param mass: The MusicAssistant instance.
    """
    providers: dict[str, dict[str, Any]] = mass.config.get(CONF_PROVIDERS) or {}
    return next(
        (key for key, config in providers.items() if config.get("domain") == AI_RADIO), None
    )


def is_ai_radio_on(mass: MusicAssistant) -> bool:
    """
    Return whether AI Radio is set up and switched on.

    :param mass: The MusicAssistant instance.
    """
    old = find_ai_radio(mass)
    return old is not None and bool(mass.config.get(f"{CONF_PROVIDERS}/{old}/{CONF_ENABLED}", True))


def is_taken_over(mass: MusicAssistant, instance_id: str) -> bool:
    """
    Return whether House DJ has started before.

    :param mass: The MusicAssistant instance.
    :param instance_id: The instance id of House DJ.
    """
    return bool(mass.config.get(f"{CONF_PROVIDERS}/{instance_id}/values/{CONF_TAKEN_OVER}"))


def get_ai_radio_engines(mass: MusicAssistant) -> dict[str, ConfigValueType]:
    """
    Return the engines that AI Radio was set up with.

    :param mass: The MusicAssistant instance.
    """
    if (old := find_ai_radio(mass)) is None:
        return {}
    engines = {
        key: mass.config.get_provider_setup_value(old, key)
        for key in (CONF_AI_ENGINE, CONF_TTS_ENGINE)
    }
    return {key: str(engine) for key, engine in engines.items() if engine}


def copy_settings(mass: MusicAssistant, instance_id: str) -> None:
    """
    Copy the stored options of AI Radio, and the weather location of its setup.

    Works on the stored values: only options that differ from their default are stored, and both
    plugins use the encryption key of the server.

    :param mass: The MusicAssistant instance.
    :param instance_id: The instance id of House DJ.
    """
    if is_taken_over(mass, instance_id) or (old := find_ai_radio(mass)) is None:
        return
    config = mass.config.get(f"{CONF_PROVIDERS}/{old}") or {}
    own = f"{CONF_PROVIDERS}/{instance_id}"
    values = {**(mass.config.get(f"{own}/values") or {}), **(config.get("values") or {})}
    mass.config.set(f"{own}/values", values)
    engines = (CONF_AI_ENGINE, CONF_TTS_ENGINE)
    setup_data = mass.config.get(f"{own}/setup_data") or {}
    location = {
        key: value for key, value in (config.get("setup_data") or {}).items() if key not in engines
    }
    mass.config.set(f"{own}/setup_data", {**setup_data, **location})


def copy_files(storage_path: str, old: str, folder: Path) -> list[str]:
    """
    Copy the hosts, segments, shows and DJs of AI Radio; blocking.

    :param storage_path: The folder where the server keeps its data.
    :param old: The instance id of AI Radio.
    :param folder: The folder of House DJ, which exists.
    :return: The names of the copied files.
    """
    source = Path(storage_path) / AI_RADIO / old
    copied = []
    for name in FILES:
        if not (source / name).is_file():
            continue
        # a copy that is cut off never replaces the file
        part = folder / f"{name}.part"
        shutil.copyfile(source / name, part)
        part.replace(folder / name)
        copied.append(name)
    return copied


async def switch_off_ai_radio(mass: MusicAssistant) -> bool:
    """
    Switch AI Radio off, now that House DJ has started.

    :param mass: The MusicAssistant instance.
    :return: Whether it was on.
    """
    old = find_ai_radio(mass)
    if old is None or not is_ai_radio_on(mass):
        return False
    await mass.config.save_provider_config(AI_RADIO, {CONF_ENABLED: False}, old)
    return True


async def move_shows(mass: MusicAssistant, shows: dict[str, Any]) -> None:
    """
    Point the library entries of AI Radio's shows at the copies in House DJ.

    An entry stays the same one, so it stays a favorite and links to it keep working.

    :param mass: The MusicAssistant instance.
    :param shows: The radio item of each show of House DJ, by id.
    """
    if (old := find_ai_radio(mass)) is None:
        return
    entries = [item async for item in mass.music.radio.iter_library_items(provider=old)]
    for entry in entries:
        show = next(
            (
                shows[mapping.item_id]
                for mapping in entry.provider_mappings
                if mapping.provider_instance == old and mapping.item_id in shows
            ),
            None,
        )
        if show is not None:
            # overwriting also takes out the mapping to AI Radio
            await mass.music.radio.update_item_in_library(entry.item_id, show, overwrite=True)


def remove_old_breaks(mass: MusicAssistant, queue_id: str) -> int:
    """
    Take the breaks that AI Radio planned out of a queue, except those the player already has.

    :param mass: The MusicAssistant instance.
    :param queue_id: The queue.
    :return: How many breaks were removed.
    """
    # await-free, so that the queue cannot change between reading and updating it
    if (queue := mass.player_queues.get(queue_id)) is None:
        return 0
    committed = mass.player_queues.committed_index(queue_id)
    first = 0 if committed is None else committed + 1
    items = list(mass.player_queues.items(queue_id, limit=max(queue.items, 1)))
    kept = [
        item
        for index, item in enumerate(items)
        if index < first or ATTR_AI_RADIO_PROMPT not in item.extra_attributes
    ]
    if len(kept) != len(items):
        mass.player_queues.update_items(queue_id, kept)
    return len(items) - len(kept)
