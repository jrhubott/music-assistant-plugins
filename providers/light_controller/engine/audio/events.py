"""Music features as they leave an audio source, stamped with when they are heard."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar

from ..color import Color
from .song import SongMap


@dataclass(frozen=True, slots=True)
class FeatureEvent:
    """
    Something measured in the music.

    :param timestamp_us: When it is heard, on the clock of the audio source.
    """

    # Schedules reach the stages on arrival, so that they can look ahead; anything else waits
    # until it is heard.
    on_arrival: ClassVar[bool] = False
    # Whether the event still holds after a seek.
    survives_seek: ClassVar[bool] = False

    timestamp_us: int


@dataclass(frozen=True, slots=True)
class LoudnessEvent(FeatureEvent):
    """Perceived loudness: 0.0 is silence (-60 dB or less), 1.0 is full scale."""

    level: float


@dataclass(frozen=True, slots=True)
class DominantFrequencyEvent(FeatureEvent):
    """The strongest frequency and its strength, 0.0 to 1.0."""

    hz: float
    strength: float


@dataclass(frozen=True, slots=True)
class SpectrumEvent(FeatureEvent):
    """The level of each frequency band from low to high, 0.0 to 1.0."""

    bands: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class OnsetEvent(FeatureEvent):
    """A sudden hit and its strength, 0.0 to 1.0."""

    strength: float


@dataclass(frozen=True, slots=True)
class BeatEvent(FeatureEvent):
    """A beat of the schedule; a downbeat starts a bar."""

    on_arrival: ClassVar[bool] = True

    is_downbeat: bool = False


@dataclass(frozen=True, slots=True)
class PaletteEvent(FeatureEvent):
    """
    The cover colors by name, valid from the timestamp on.

    Replaces the colors before it, and any that were to take over at its timestamp or later.
    """

    on_arrival: ClassVar[bool] = True
    survives_seek: ClassVar[bool] = True

    colors: Mapping[str, Color]


@dataclass(frozen=True, slots=True)
class SongEvent(FeatureEvent):
    """The map of the song that plays; the timestamp is when its position zero is or was heard."""

    on_arrival: ClassVar[bool] = True

    song: SongMap


@dataclass(frozen=True, slots=True)
class TrackInfo:
    """
    What a track is, for people.

    :param title: Its title.
    :param artists: The names of its artists.
    :param album: The name of its album, empty without one.
    :param duration_s: Its length in seconds, None when that is not known, as for radio.
    :param genres: The genres of the track, its album and its artists, sorted.
    """

    title: str
    artists: tuple[str, ...] = ()
    album: str = ""
    duration_s: float | None = None
    genres: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class UpcomingTrack:
    """
    The track that follows the one that plays.

    :param track_id: Identifies the track in the queue.
    :param start_us: The moment from which only this track is heard.
    :param overlap_us: How long both tracks are heard before that.
    :param colors: Its cover colors by name, None while they are not known.
    """

    track_id: str
    start_us: int
    overlap_us: int = 0
    colors: Mapping[str, Color] | None = None


@dataclass(frozen=True, slots=True)
class TrackEvent(FeatureEvent):
    """Which track plays now and which one follows; replaces what was known before."""

    on_arrival: ClassVar[bool] = True

    track_id: str | None
    upcoming: UpcomingTrack | None = None
    # what plays, what is next in the queue, and about when the current one started
    info: TrackInfo | None = None
    next_info: TrackInfo | None = None
    start_us: int | None = None
