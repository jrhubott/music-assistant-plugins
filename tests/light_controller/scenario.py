"""Made-up music that takes the light shows through all their parts, the same on every run."""

from __future__ import annotations

import math
import random
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from light_controller.engine.audio import (
    AudioPipeline,
    BeatEvent,
    FeatureEvent,
    OnsetEvent,
    PaletteEvent,
    SongEvent,
    SpectrumEvent,
    TrackEvent,
    UpcomingTrack,
)
from light_controller.engine.audio.song import SongAnalysis, build_song_map
from light_controller.engine.audio.stages import BeatClock, Palette, SongStructure, Tracks
from light_controller.engine.color import Color
from light_controller.engine.light import Light

type Layout = Sequence[tuple[str, int]]

S = 1_000_000
START_US = 1000 * S
FRAME_US = 33_333
FEATURE_US = 50_000
# how far ahead of the music its features arrive
LEAD_US = 8 * S
BANDS = 17

COVERS: dict[str, dict[str, tuple[int, int, int]]] = {
    "two hues": {
        "primary": (200, 40, 30),
        "accent": (30, 90, 210),
        "on_dark": (240, 220, 210),
        "on_light": (60, 10, 5),
        "background_dark": (40, 12, 10),
        "background_light": (250, 235, 230),
    },
    "one hue": {
        "primary": (20, 120, 60),
        "on_dark": (190, 230, 200),
        "background_dark": (5, 30, 15),
    },
    "many hues": {
        "primary": (220, 160, 20),
        "accent": (160, 30, 200),
        "on_dark": (90, 220, 220),
        "on_light": (30, 60, 20),
        "background_dark": (70, 20, 40),
        "background_light": (255, 200, 180),
    },
    "grey": {"primary": (120, 120, 120), "background_dark": (10, 10, 10)},
    "none": {},
}
# parts of a song as (kind of music, bars)
SONG: Layout = (("quiet", 4), ("groove", 8), ("quiet", 4), ("loud", 12), ("groove", 4), ("loud", 8))
LAYOUTS: tuple[Layout, ...] = (
    SONG,
    # loud from the start, with a break into near silence
    (("loud", 6), ("silent", 5), ("loud", 6), ("quiet", 2), ("loud", 10), ("silent", 3)),
    # a jump right after the start, and drops close to each other
    (("quiet", 1), ("groove", 7), ("quiet", 1), ("loud", 9), ("quiet", 3), ("loud", 13)),
    (("silent", 2), ("loud", 7), ("groove", 6), ("quiet", 6), ("loud", 6), ("quiet", 8)),
    # quiet for more than a minute and a half
    (("quiet", 70), ("loud", 12)),
)
LOUD = 0.95


@dataclass(frozen=True)
class Arrival:
    """Something the source reports at a moment; None clears all, a type clears that type."""

    at_us: int
    event: FeatureEvent | type[FeatureEvent] | None


@dataclass(frozen=True)
class Track:
    """A track of the scenario."""

    track_id: str
    start_us: int
    bpm: float
    cover: str
    kinds: tuple[str, ...]
    levels: dict[str, float]
    analysis: SongAnalysis
    beats: tuple[tuple[float, bool], ...]

    @property
    def end_us(self) -> int:
        """Return when the track ends."""
        return self.start_us + int((self.analysis.duration or 0.0) * S)


@dataclass(frozen=True)
class Scenario:
    """
    A made-up evening.

    :param seed: Chooses tempos and details.
    :param mapped: Whether the songs were analyzed as a whole.
    :param has_beats: Whether there is a beat schedule.
    :param overlap_s: Crossfade between the tracks.
    :param seek: Whether the listener seeks during the second track.
    :param knows_tracks: Whether the source tells which track plays.
    :param queue_lag_s: How long the source still names the old track after a change.
    :param layouts: The parts of the songs, those of `LAYOUTS` in turn from this one on; None
        for the first one in every song.
    """

    seed: int = 1
    mapped: bool = True
    has_beats: bool = True
    overlap_s: float = 6.0
    seek: bool = True
    knows_tracks: bool = True
    queue_lag_s: float = 0.0
    layouts: int | None = None
    covers: tuple[str, ...] = ("two hues", "one hue", "many hues")
    lights: Sequence[Light] = field(default_factory=lambda: ROOMS["row"])

    def tracks(self) -> list[Track]:
        """Return the tracks, one after the other."""
        rng = random.Random(self.seed)
        tracks: list[Track] = []
        start_us = START_US + 2 * S
        for number, cover in enumerate(self.covers):
            layout = SONG
            if self.layouts is not None:
                layout = LAYOUTS[(self.layouts + number) % len(LAYOUTS)]
            track = _track(rng, f"track {number}", start_us, cover, layout)
            tracks.append(track)
            start_us = track.end_us - int(self.overlap_s * S)
        return tracks

    def arrivals(self) -> list[Arrival]:
        """Return what the source reports, in order."""
        rng = random.Random(self.seed + 1000)
        tracks = self.tracks()
        arrivals: list[Arrival] = []
        for number, track in enumerate(tracks):
            following = tracks[number + 1] if number + 1 < len(tracks) else None
            previous_id = tracks[number - 1].track_id if number else None
            arrivals += self._track_arrivals(rng, track, following, previous_id)
        arrivals.sort(key=lambda arrival: arrival.at_us)
        if self.seek:
            arrivals = _with_seek(arrivals, tracks[1].start_us + 25 * S)
        return arrivals

    def end_us(self) -> int:
        """Return when the last track ends."""
        return self.tracks()[-1].end_us

    def _track_arrivals(
        self,
        rng: random.Random,
        track: Track,
        following: Track | None,
        previous_id: str | None,
    ) -> Iterator[Arrival]:
        """Yield what the source reports about one track."""
        is_first = previous_id is None
        overlap_us = 0 if is_first else int(self.overlap_s * S)
        known_us = START_US if is_first else track.start_us + overlap_us
        if not is_first:
            yield Arrival(known_us, BeatEvent)
            yield Arrival(known_us, SongEvent)
        palette = {name: _color(rgb) for name, rgb in COVERS[track.cover].items()}
        yield Arrival(known_us, PaletteEvent(known_us, palette))
        if self.knows_tracks:
            lag_us = 0 if is_first else int(self.queue_lag_s * S)
            if lag_us:
                yield Arrival(known_us, TrackEvent(known_us, previous_id))
            yield Arrival(known_us + lag_us, TrackEvent(known_us, track.track_id))
            if following is not None:
                yield from self._plan(track, following)
        if self.has_beats:
            for beat_s, is_downbeat in track.beats:
                beat_us = track.start_us + int(beat_s * S)
                if beat_us >= known_us:
                    yield Arrival(known_us + 1, BeatEvent(beat_us, is_downbeat))
            song = build_song_map(track.analysis)
            if self.mapped and song is not None:
                # looking it up takes a moment
                yield Arrival(known_us + S // 2, SongEvent(track.start_us, song))
        yield from _features(rng, track, overlap_us)

    def _plan(self, track: Track, following: Track) -> Iterator[Arrival]:
        """Yield the news about the next track: first without its colors."""
        overlap_us = int(self.overlap_s * S)
        start_us = following.start_us + overlap_us
        colors = {name: _color(rgb) for name, rgb in COVERS[following.cover].items()}
        for before_s, known in ((20, None), (19, colors)):
            at_us = following.start_us - before_s * S
            upcoming = UpcomingTrack(following.track_id, start_us, overlap_us, known)
            yield Arrival(at_us, TrackEvent(at_us, track.track_id, upcoming))


def pipeline() -> AudioPipeline:
    """Return a pipeline with everything the shows use."""
    return AudioPipeline([BeatClock(), Palette(), SongStructure(), Tracks()])


def deliver(target: AudioPipeline, arrival: Arrival) -> None:
    """Hand the pipeline what the source reports."""
    if arrival.event is None:
        target.clear()
    elif isinstance(arrival.event, type):
        target.clear_type(arrival.event)
    else:
        target.push(arrival.event)


def _color(rgb: tuple[int, int, int]) -> Color:
    """Return a cover color as the Sendspin source reports it."""
    return Color(*(part / 255.0 for part in rgb))


def _track(
    rng: random.Random,
    track_id: str,
    start_us: int,
    cover: str,
    layout: Layout,
) -> Track:
    """Return a track with a random tempo and an analysis that fits its parts."""
    # now and then slower or faster than the shows are made for
    slowest, fastest = rng.choice(((70.0, 215.0),) * 6 + ((25.0, 40.0), (280.0, 340.0)))
    bpm = rng.uniform(slowest, fastest)
    if bpm < 60.0:
        layout = [(kind, max(1, bars // 3)) for kind, bars in layout]
    beat_s = 60.0 / bpm
    # from songs that hardly change to ones with sudden jumps
    levels = {
        "silent": rng.uniform(0.02, 0.1),
        "quiet": rng.uniform(0.1, 0.5),
        "groove": rng.uniform(0.5, 0.85),
        "loud": LOUD,
    }
    beats: list[tuple[float, bool]] = []
    energy: list[float] = []
    vocals: list[float] = []
    for kind, bars in layout:
        for bar in range(bars):
            first = len(beats)
            beats += [((first + beat) * beat_s, beat == 0) for beat in range(4)]
            energy += [levels[kind] * rng.uniform(0.92, 1.0) for _ in range(16)]
            sings = kind == "groove" or (kind == "loud" and bar % 4 == 3)
            vocals += [1.0 if sings else 0.0] * 16
    return Track(
        track_id,
        start_us,
        bpm,
        cover,
        tuple(kind for kind, bars in layout for _ in range(bars * 4)),
        levels,
        SongAnalysis(
            duration=len(beats) * beat_s,
            downbeats=[at_s for at_s, is_downbeat in beats if is_downbeat],
            rms_energy=energy,
            vocal_activity=vocals,
            band_rms_low=energy,
            band_rms_mid=[level * 0.5 for level in energy],
            loudness_integrated=rng.uniform(-14.0, -6.0),
            bpm=bpm,
            danceability=rng.uniform(0.3, 0.9),
            genres=frozenset({rng.choice(("techno", "pop", "ambient", "house"))}),
        ),
        tuple(beats),
    )


def _features(rng: random.Random, track: Track, overlap_us: int) -> Iterator[Arrival]:
    """Yield the spectra and hits of a track, from where it is the only one heard."""
    beat_us = 60 * S / track.bpm
    # in some songs most kicks are soft, so that a hard one stands out
    kick_level = rng.choice((0.3, 1.0))
    hard = False
    last_beat = -1
    at_us = track.start_us + overlap_us
    while at_us < track.end_us:
        beat, phase = divmod((at_us - track.start_us) / beat_us, 1.0)
        level = track.levels[track.kinds[min(int(beat), len(track.kinds) - 1)]]
        if int(beat) != last_beat:
            last_beat = int(beat)
            hard = rng.random() < 0.15
        kick = math.exp(-phase * 6.0) * (1.0 if hard else kick_level)
        snare = kick_level * math.exp(-phase * 8.0) if int(beat) % 2 else 0.0
        hats = math.exp(-((phase * 2) % 1.0) * 9.0)
        shape = [kick] * 3 + [0.35 + 0.65 * snare] * 8 + [hats * 0.8] * 6
        bands = tuple(
            int(65535 * min(1.0, level**2 * (0.15 + 0.85 * part) * rng.uniform(0.7, 1.0))) / 65535.0
            for part in shape
        )
        yield Arrival(max(START_US, at_us - LEAD_US), SpectrumEvent(at_us, bands))
        if min(phase, abs(phase - 0.5)) * beat_us < FEATURE_US / 2 and level > 0.1:
            strength = rng.randrange(20, 256) / 255.0
            yield Arrival(max(START_US, at_us - LEAD_US), OnsetEvent(at_us, strength))
        at_us += FEATURE_US


def _with_seek(arrivals: list[Arrival], seek_us: int) -> list[Arrival]:
    """Return the arrivals with everything told again after a seek to the same place."""
    result = [arrival for arrival in arrivals if arrival.at_us <= seek_us]
    again = [
        Arrival(seek_us + 2, arrival.event)
        for arrival in result
        if isinstance(arrival.event, (BeatEvent, SongEvent, SpectrumEvent, OnsetEvent))
        and _holds_after(arrival.event, result, seek_us)
    ]
    again.sort(key=lambda arrival: isinstance(arrival.event, SongEvent))
    track = [arrival for arrival in result if isinstance(arrival.event, TrackEvent)][-1:]
    later = [arrival for arrival in arrivals if arrival.at_us > seek_us]
    news = [Arrival(seek_us + 3, arrival.event) for arrival in track]
    return [*result, Arrival(seek_us + 1, None), *again, *news, *later]


def _holds_after(event: FeatureEvent, told: list[Arrival], seek_us: int) -> bool:
    """Return whether an event is still true after the seek."""
    if isinstance(event, SongEvent):
        songs = [arrival.event for arrival in told if isinstance(arrival.event, SongEvent)]
        return event is songs[-1]
    return event.timestamp_us > seek_us


ROOMS: dict[str, Sequence[Light]] = {
    "row": tuple(Light(f"row {i}", (i / 2.5 - 1.0, 0.0, 0.0)) for i in range(6)),
    "walls": tuple(
        Light(f"wall {i}", position)
        for i, position in enumerate(
            [(-0.9, 0.2, 1.0), (0.8, -0.4, -1.0), (0.1, 0.9, 0.3), (-0.2, -0.8, -0.5)]
        )
    ),
    "one": (Light("one"),),
    "heap": tuple(Light(f"heap {i}") for i in range(3)),
    "pair": (Light("left", (-0.5, 0.0, 0.0)), Light("right", (0.5, 0.0, 0.1))),
}
