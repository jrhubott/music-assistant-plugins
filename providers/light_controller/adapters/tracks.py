"""Follows which track plays, and which one takes over."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, Final

from music_assistant.helpers.colors import get_palette_for_url
from music_assistant.providers.sendspin.player import SendspinPlayer

from ..engine.audio.events import TrackEvent, UpcomingTrack
from ..engine.color import Color
from .colors import colors_of
from .queue_items import info_of

if TYPE_CHECKING:
    from aiosendspin.server import SendspinClient
    from music_assistant_models.player_queue import PlayerQueue
    from music_assistant_models.queue_item import QueueItem

    from music_assistant.mass import MusicAssistant

LOGGER = logging.getLogger(__name__)

_INTERVAL_S: Final[float] = 0.5
# the size the server itself asks for, so that the colors are usually known already
_IMAGE_SIZE: Final[int] = 512
# the queue only knows about where it is; more than this is a seek
_START_TOLERANCE_US: Final[int] = 2_000_000


def active_queue(mass: MusicAssistant, client_id: str) -> PlayerQueue | None:
    """
    Return the queue that a light player follows.

    :param mass: The Music Assistant server.
    :param client_id: The Sendspin client id of the player.
    """
    # the player that Music Assistant shows for the lights can have an id of its own
    player = mass.players.get_player_by_protocol(client_id)
    return None if player is None else mass.players.get_active_queue(player)


class TrackFollower:
    """Watches the queue while music plays and reports each change."""

    def __init__(self, mass: MusicAssistant) -> None:
        """
        Initialize the follower.

        :param mass: The Music Assistant server.
        """
        self._mass = mass
        self._started: tuple[str, int] | None = None
        self._next_id: str | None = None
        self._next_colors: Mapping[str, Color] | None = None
        self._colors_task: asyncio.Task[None] | None = None

    async def run(
        self,
        client: SendspinClient,
        now_us: Callable[[], int],
        report: Callable[[TrackEvent], None],
    ) -> None:
        """
        Report the tracks, then each change, until cancelled.

        :param client: The Sendspin client of the light player.
        :param now_us: Returns the time of the server clock.
        :param report: Called with each change.
        """
        told: TrackEvent | None = None
        failed = False
        try:
            while True:
                try:
                    tracks = self._look(client, now_us())
                    if told is None or replace(tracks, timestamp_us=told.timestamp_us) != told:
                        told = tracks
                        report(tracks)
                    failed = False
                except Exception:
                    # logged once per run of failures, the lights do without meanwhile
                    if not failed:
                        LOGGER.exception("Could not look up the track that plays")
                    failed = True
                await asyncio.sleep(_INTERVAL_S)
        finally:
            self._forget_next()

    def _look(self, client: SendspinClient, now_us: int) -> TrackEvent:
        """Return the track that plays and the one that follows, with what they are."""
        queue = active_queue(self._mass, client.client_id)
        item = None if queue is None else queue.current_item
        upcoming = self._upcoming(client)
        if queue is None or item is None:
            return TrackEvent(now_us, None, upcoming)
        following = queue.next_item
        return TrackEvent(
            now_us,
            item.queue_item_id,
            upcoming,
            info=info_of(item),
            next_info=None if following is None else info_of(following),
            start_us=self._start_of(item, now_us - int(queue.corrected_elapsed_time * 1_000_000)),
        )

    def _start_of(self, item: QueueItem, start_us: int) -> int:
        """Return when a track started, the same moment until a seek."""
        if self._started is not None:
            item_id, known_us = self._started
            if item_id == item.queue_item_id and abs(start_us - known_us) < _START_TOLERANCE_US:
                return known_us
        self._started = item.queue_item_id, start_us
        return start_us

    def _upcoming(self, client: SendspinClient) -> UpcomingTrack | None:
        """Return the track that follows, None while that is not planned."""
        found = self._upcoming_item(client)
        if found is None:
            self._forget_next()
            return None
        item, start_us = found
        if item.queue_item_id != self._next_id:
            self._forget_next()
            self._next_id = item.queue_item_id
            self._colors_task = asyncio.create_task(self._load_colors(item))
        # a crossfade makes a track start past its beginning, by what was already heard
        overlap_s = item.streamdetails.seek_position if item.streamdetails else 0
        return UpcomingTrack(
            item.queue_item_id, start_us, int(overlap_s * 1_000_000), self._next_colors
        )

    def _upcoming_item(self, client: SendspinClient) -> tuple[QueueItem, int] | None:
        """Return the queue item that follows and when it takes over."""
        for member in client.group.clients:
            player = self._mass.players.get_protocol(member.client_id)
            if not isinstance(player, SendspinPlayer):
                continue
            if (upcoming := player.playback_session.upcoming_item()) is None:
                continue
            _, media, start_us = upcoming
            if not media.source_id or not media.queue_item_id:
                return None
            item = self._mass.player_queues.get_item(media.source_id, media.queue_item_id)
            return None if item is None else (item, start_us)
        return None

    async def _load_colors(self, item: QueueItem) -> None:
        """Look up the cover colors of the next track, for the next report."""
        if item.image is None:
            return
        try:
            url = self._mass.metadata.get_image_url(
                item.image, size=_IMAGE_SIZE, prefer_stream_server=True
            )
            palette = await get_palette_for_url(self._mass, url)
        except Exception:
            LOGGER.exception("Could not look up the colors of the next track")
            return
        if palette is not None:
            self._next_colors = colors_of(palette)

    def _forget_next(self) -> None:
        """Drop the colors of a track that is no longer next."""
        self._next_id = None
        self._next_colors = None
        if self._colors_task is not None:
            self._colors_task.cancel()
            self._colors_task = None
