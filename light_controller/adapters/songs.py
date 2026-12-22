"""Finds the stored analysis of the song that plays."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Final

from music_assistant.controllers.streams.audio_analysis import TRACK_EXPORT_AA_PRIORITY

from ..engine.audio.events import BeatEvent, SongEvent
from ..engine.audio.song import SongAnalysis, SongMap, build_song_map

if TYPE_CHECKING:
    from music_assistant_models.queue_item import QueueItem

    from music_assistant.mass import MusicAssistant

# Furthest a scheduled beat may be from the analyzed one to belong to the same song.
_BEAT_MATCH_US: Final[int] = 5_000


class SongLookup:
    """Looks up the song a player's beats belong to."""

    def __init__(self, mass: MusicAssistant, client_id: str) -> None:
        """
        Initialize the lookup.

        :param mass: The Music Assistant server.
        :param client_id: The Sendspin client id of the player.
        """
        self._mass = mass
        self._client_id = client_id
        # the last song found, because a seek schedules its beats again
        self._cached: tuple[str, Sequence[float], SongMap] | None = None

    async def find(self, beats: Sequence[BeatEvent]) -> SongEvent | None:
        """
        Return the song that beats belong to, or None when it was not analyzed.

        :param beats: The beats of the song that are still ahead.
        """
        # the player that Music Assistant shows for the lights can have an id of its own
        player = self._mass.players.get_player_by_protocol(self._client_id)
        queue = None if player is None else self._mass.players.get_active_queue(player)
        if queue is None:
            return None
        # around a track change the queue can still name the song before or after this one
        for item in (queue.current_item, queue.next_item):
            if item is None or (found := await self._load(item)) is None:
                continue
            analyzed_beats, song = found
            start_us = song_start_us(analyzed_beats, beats)
            if start_us is not None:
                return SongEvent(start_us, song)
        return None

    async def _load(self, item: QueueItem) -> tuple[Sequence[float], SongMap] | None:
        """Return the beats and the map of a queue item, None without a full analysis."""
        if self._cached is not None and self._cached[0] == item.queue_item_id:
            return self._cached[1:]
        details = item.streamdetails
        if details is None:
            return None
        data = await self._mass.streams.audio_analysis.get_audio_analysis(
            details.item_id,
            details.provider,
            media_type=details.media_type,
            priority=TRACK_EXPORT_AA_PRIORITY,
        )
        if data is None or not data.beats:
            return None
        song = build_song_map(
            SongAnalysis(
                duration=data.duration,
                downbeats=data.downbeats,
                rms_energy=data.rms_energy,
                vocal_activity=data.vocal_activity,
                band_rms_low=data.band_rms_low,
                band_rms_low_mid=data.band_rms_low_mid,
                band_rms_mid=data.band_rms_mid,
                band_rms_high=data.band_rms_high,
                loudness_integrated=data.loudness_integrated,
                bpm=data.bpm,
                energy_level=data.energy_level,
                danceability=data.danceability,
                genres=genres_of(item),
            )
        )
        if song is None:
            return None
        self._cached = (item.queue_item_id, data.beats, song)
        return self._cached[1:]


def song_start_us(analyzed: Sequence[float], scheduled: Sequence[BeatEvent]) -> int | None:
    """
    Return when position zero of a song is heard, or None when the beats are of another song.

    :param analyzed: All beats of the song, in seconds.
    :param scheduled: The beats of the playing song that are still ahead.
    """
    if not scheduled or len(scheduled) > len(analyzed):
        return None
    tail = analyzed[-len(scheduled) :]
    start_us = scheduled[-1].timestamp_us - int(tail[-1] * 1_000_000)
    if any(
        abs(start_us + position * 1_000_000 - beat.timestamp_us) > _BEAT_MATCH_US
        for position, beat in zip(tail, scheduled, strict=True)
    ):
        return None
    return start_us


def genres_of(item: QueueItem) -> frozenset[str]:
    """
    Return the genres of a queue item's track, its album and its artists.

    :param item: The queue item.
    """
    media = item.media_item
    sources = [media, getattr(media, "album", None), *(getattr(media, "artists", None) or ())]
    return frozenset(
        genre
        for source in sources
        for genre in getattr(getattr(source, "metadata", None), "genres", None) or ()
    )
