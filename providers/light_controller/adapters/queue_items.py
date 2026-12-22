"""What a queue item is."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..engine.audio.events import TrackInfo

if TYPE_CHECKING:
    from music_assistant_models.queue_item import QueueItem


def info_of(item: QueueItem) -> TrackInfo:
    """
    Return the title of a queue item and what else is known about it.

    :param item: The queue item.
    """
    live = item.streamdetails.stream_metadata if item.streamdetails else None
    if live is not None and live.title:
        # a radio station tells what it plays
        return TrackInfo(
            live.title, (live.artist,) if live.artist else (), live.album or "", live.duration
        )
    media = item.media_item
    if media is None:
        return TrackInfo(item.name, duration_s=item.duration)
    # not every kind of media has artists and an album
    artists = tuple(artist.name for artist in getattr(media, "artists", None) or ())
    album = getattr(media, "album", None)
    return TrackInfo(
        media.name,
        artists,
        album.name if album is not None else "",
        item.duration or None,
        tuple(sorted(genres_of(item))),
    )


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
