"""The music at one moment, as effects see it."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from ..color import Color
from .events import FeatureEvent, TrackInfo, UpcomingTrack
from .song import SongMap


@dataclass(frozen=True, slots=True)
class StatePart:
    """What one analysis stage knows; the defaults describe silence."""


@dataclass(frozen=True, slots=True)
class LoudnessState(StatePart):
    """
    How loud the music is.

    :param fast: Follows every hit, for brightness.
    :param slow: The energy of the passage, over several seconds.
    :param trend: -1.0 to 1.0: above zero while the music builds, below while it fades.
    """

    fast: float = 0.0
    slow: float = 0.0
    trend: float = 0.0


@dataclass(frozen=True, slots=True)
class DominantFrequencyState(StatePart):
    """
    The strongest frequency; often the melody or bass line, but not always.

    :param hz: The last clear reading, 0.0 before the first.
    :param position: Where it sits from low (0.0) to high (1.0), equal steps per octave.
    :param strength: The latest strength, also of a reading too weak to follow.
    :param clear: Whether the latest reading was strong enough to follow.
    """

    hz: float = 0.0
    position: float = 0.0
    strength: float = 0.0
    clear: bool = False


@dataclass(frozen=True, slots=True)
class SpectrumState(StatePart):
    """The smoothed frequency bands from low to high, and their averages in three groups."""

    bands: tuple[float, ...] = ()
    bass: float = 0.0
    mid: float = 0.0
    treble: float = 0.0


@dataclass(frozen=True, slots=True)
class OnsetState(StatePart):
    """The last hit, fading from its strength to 0.0."""

    level: float = 0.0


@dataclass(frozen=True, slots=True)
class BeatState(StatePart):
    """
    The position in the beat schedule.

    :param locked: Whether the music is inside a known beat schedule; the rest is 0 when not.
    :param bpm: Tempo of the current beat.
    :param beat_phase: Progress to the next beat, 0.0 to 1.0.
    :param bar_phase: Progress to the next bar, 0.0 to 1.0.
    :param beat_in_bar: Beats since the bar started, from 0.
    :param beat_us: When the current beat started; also known during a break in the schedule.
    :param next_us: When the next one starts; both are None unless one is known on each side.
    :param is_downbeat: Whether the current beat starts a bar.
    :param next_is_downbeat: Whether the next one does.
    :param index: Beats of this schedule before the current one.
    :param first_us: When the schedule starts, also before it does.
    :param schedule: Goes up when the schedule is dropped, such as for a new track.
    """

    locked: bool = False
    bpm: float = 0.0
    beat_phase: float = 0.0
    bar_phase: float = 0.0
    beat_in_bar: int = 0
    beat_us: int | None = None
    next_us: int | None = None
    is_downbeat: bool = False
    next_is_downbeat: bool = False
    index: int = 0
    first_us: int | None = None
    schedule: int = 0


@dataclass(frozen=True, slots=True)
class PaletteState(StatePart):
    """The cover colors by name."""

    colors: dict[str, Color] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SongState(StatePart):
    """
    The place in the song, for songs that were analyzed as a whole.

    :param known: Whether the song was analyzed; the rest keeps its defaults when not.
    :param position_s: Seconds since the start of the song.
    :param style: The light show that suits the song: chill, groove, club or rave.
    :param section: What this part is: breakdown, calm, groove or peak.
    :param level: How loud the section is against the loudest one, 0.0 to 1.0.
    :param vocals: Whether someone sings.
    :param drop_in_s: Seconds until the next drop, None when there is none left.
    :param drop_impact: Size of that drop against the biggest one, 0.0 to 1.0.
    :param building: Whether the music builds up to that drop now.
    :param map: The whole song, for effects that plan ahead; also set just outside the song.
    :param start_us: When position zero of the song is or was heard.
    """

    known: bool = False
    position_s: float = 0.0
    style: str = ""
    section: str = ""
    level: float = 0.0
    vocals: bool = False
    drop_in_s: float | None = None
    drop_impact: float = 0.0
    building: bool = False
    map: SongMap | None = None
    start_us: int = 0


@dataclass(frozen=True, slots=True)
class TrackState(StatePart):
    """
    Which track plays, whether or not it was analyzed.

    :param track_id: Identifies the track in the queue, None while that is not known.
    :param upcoming: The track that follows, once it is planned.
    :param info: What the track is.
    :param next_info: What the next track in the queue is, also before it is planned.
    :param start_us: About when the track started, or would have without a seek.
    """

    track_id: str | None = None
    upcoming: UpcomingTrack | None = None
    info: TrackInfo | None = None
    next_info: TrackInfo | None = None
    start_us: int | None = None


def _nothing_ahead() -> Sequence[FeatureEvent]:
    """Return no events."""
    return ()


class MusicState:
    """A read-only snapshot of the music, made of the parts the analysis stages provide."""

    __slots__ = ("_ahead", "_heard", "_parts", "timestamp_us")

    def __init__(
        self,
        timestamp_us: int,
        parts: Iterable[StatePart] = (),
        *,
        heard: Sequence[FeatureEvent] = (),
        ahead: Callable[[], Sequence[FeatureEvent]] = _nothing_ahead,
    ) -> None:
        """
        Initialize the snapshot.

        :param timestamp_us: The moment it describes, on the clock of the audio source.
        :param parts: At most one part of each type.
        :param heard: The timed events since the previous snapshot, in order.
        :param ahead: Returns the timed events that are still to come, in order.
        """
        self._heard = heard
        self._ahead = ahead
        self.timestamp_us = timestamp_us
        self._parts = {type(part): part for part in parts}

    def part[PartT: StatePart](self, part_type: type[PartT]) -> PartT:
        """
        Return a part, or its silent default when no stage provides it.

        :param part_type: The class of the part.
        """
        part = self._parts.get(part_type)
        return part if isinstance(part, part_type) else part_type()

    def with_part(self, part: StatePart) -> MusicState:
        """
        Return the same snapshot with one more part.

        :param part: The part, in place of one of the same type.
        """
        parts = {**self._parts, type(part): part}
        return MusicState(self.timestamp_us, parts.values(), heard=self._heard, ahead=self._ahead)

    def heard[EventT: FeatureEvent](self, event_type: type[EventT]) -> list[EventT]:
        """
        Return the events since the previous snapshot, for effects that need every one.

        :param event_type: The class of the events.
        """
        return [event for event in self._heard if isinstance(event, event_type)]

    def ahead[EventT: FeatureEvent](self, event_type: type[EventT]) -> list[EventT]:
        """
        Return the events that are known but not heard yet; only valid until the next snapshot.

        :param event_type: The class of the events.
        """
        return [event for event in self._ahead() if isinstance(event, event_type)]

    @property
    def loudness(self) -> LoudnessState:
        """Return how loud the music is."""
        return self.part(LoudnessState)

    @property
    def dominant_frequency(self) -> DominantFrequencyState:
        """Return the strongest frequency."""
        return self.part(DominantFrequencyState)

    @property
    def spectrum(self) -> SpectrumState:
        """Return the frequency bands."""
        return self.part(SpectrumState)

    @property
    def onset(self) -> OnsetState:
        """Return the last hit."""
        return self.part(OnsetState)

    @property
    def beat(self) -> BeatState:
        """Return the position in the beat schedule."""
        return self.part(BeatState)

    @property
    def palette(self) -> PaletteState:
        """Return the cover colors."""
        return self.part(PaletteState)

    @property
    def song(self) -> SongState:
        """Return the place in the song."""
        return self.part(SongState)

    @property
    def track(self) -> TrackState:
        """Return which track plays."""
        return self.part(TrackState)
