"""Stand-ins for parts of the server, on the versions with and without ids for queues."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType, MethodType
from typing import Any

import pytest

from music_assistant.controllers.player_queues import PlayerQueuesController

HAS_QUEUE_IDS = hasattr(PlayerQueuesController, "queue_id_for")
needs_queue_ids = pytest.mark.skipif(
    not HAS_QUEUE_IDS, reason="queues have the id of their player on this server"
)

_LINKS = (
    "_queue_id_by_player",
    "_player_by_queue_id",
    "_retired_queue_id_by_player",
    "_retired_player_by_queue_id",
)
_METHODS = (
    "queue_id_for",
    "player_id_for",
    "ensure_queue_id",
    "_new_queue_id",
    "_is_free_queue_id",
    "_stored_player_configs",
    "_store_queue_id_link",
    "_bind_queue_id",
)


def bare_queue_controller() -> PlayerQueuesController:
    """Return a queue controller without its initializer; only the ids of queues are set up."""
    queues = PlayerQueuesController.__new__(PlayerQueuesController)
    use_queue_id_binding(queues)
    controller: Any = queues
    controller._queues_changing_hands = set()
    return queues


class UnlinkedQueueIds:
    """The lookups of a queue controller where every queue has the id of its player."""

    _queue_id_by_player: Mapping[str, str] = MappingProxyType({})
    _player_by_queue_id: Mapping[str, str] = MappingProxyType({})
    _retired_queue_id_by_player: Mapping[str, str] = MappingProxyType({})
    _retired_player_by_queue_id: Mapping[str, str] = MappingProxyType({})
    queue_id_for = getattr(PlayerQueuesController, "queue_id_for", None)
    player_id_for = getattr(PlayerQueuesController, "player_id_for", None)


def use_queue_id_binding(queues: Any) -> None:
    """
    Give a stand-in for the queue controller the real links between queues and players.

    :param queues: The stand-in, or a queue controller without its initializer.
    """
    if not HAS_QUEUE_IDS:
        return
    for links in _LINKS:
        setattr(queues, links, {})
    queues._unsaved_queue_ids = set()
    queues._adoption_locks = {}
    if not issubclass(type(queues), PlayerQueuesController):
        for method in _METHODS:
            setattr(queues, method, MethodType(getattr(PlayerQueuesController, method), queues))


def bind_queue_id(queues: Any, player_id: str) -> str:
    """
    Give the queue of a player an id of its own.

    :param queues: The queue controller, or a stand-in with use_queue_id_binding.
    :param player_id: The player.
    """
    queue_id: str = queues.ensure_queue_id(player_id)
    assert queue_id != player_id
    return queue_id
