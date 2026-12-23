"""What differs between the servers House DJ runs on."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from music_assistant.controllers.player_queues import constants as queue_constants
from music_assistant.controllers.streams import constants as stream_constants

if TYPE_CHECKING:
    from music_assistant.mass import MusicAssistant
    from music_assistant.models.plugin import TTSEngine

# Queue item attributes of the audio mixer that some servers have: they let a voice start over the
# end of the song before it. Other servers ignore them.
ATTR_VOICE_LEAD_IN = "voice_lead_in"
ATTR_VOICE_DUCK_DB = "voice_duck_db"
ATTR_VOICE_BED = "voice_bed"
ATTR_VOICE_FADE_OUT = "voice_fade_out"
ATTR_VOICE_FADE_IN = "voice_fade_in"


def mixes_voice_lead_in() -> bool:
    """Return whether this server can start a voice over the end of the song before it."""
    return hasattr(stream_constants, "ATTR_VOICE_LEAD_IN")


def player_id_for(mass: MusicAssistant, queue_id: str) -> str:
    """
    Return the player of a queue; before 2.12 a queue has the id of its player.

    :param mass: The Music Assistant server.
    :param queue_id: The queue.
    """
    queues: Any = mass.player_queues
    return str(queues.player_id_for(queue_id)) if _has_queue_ids() else queue_id


def queue_id_for(mass: MusicAssistant, player_id: str) -> str:
    """
    Return the queue of a player; before 2.12 a queue has the id of its player.

    :param mass: The Music Assistant server.
    :param player_id: The player.
    """
    queues: Any = mass.player_queues
    return str(queues.queue_id_for(player_id)) if _has_queue_ids() else player_id


def is_queue_id(value: str) -> bool:
    """
    Return whether an id is one that a queue has of its own, rather than that of a player.

    :param value: The id.
    """
    pattern: Any = getattr(queue_constants, "QUEUE_ID_PATTERN", None)
    return pattern is not None and pattern.fullmatch(value) is not None


def step_pending(mass: MusicAssistant, queue_id: str) -> bool:
    """
    Return whether a queue is about to play the item that Next or Previous put it on.

    The server shows that item at once and plays it a second later. It has no public way to tell,
    so a server that does this differently counts as never having a step pending.

    :param mass: The Music Assistant server.
    :param queue_id: The queue.
    """
    return f"queue_play_index_{queue_id}" in getattr(mass, "_tracked_timers", ())


def speech_cues(engine: TTSEngine) -> tuple[str, ...]:
    """
    Return the delivery cues a voice performs, which only some servers can tell.

    :param engine: The text-to-speech engine.
    """
    return tuple(getattr(engine, "speech_cues", ()))


def _has_queue_ids() -> bool:
    return hasattr(queue_constants, "QUEUE_ID_PATTERN")
