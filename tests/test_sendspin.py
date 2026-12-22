"""The Sendspin source on a real Music Assistant server, with real audio."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable, Sequence
from typing import TYPE_CHECKING, cast

import numpy as np
import pytest
from aiosendspin.models.color import ColorStatePayload
from aiosendspin.models.visualizer import BeatTiming
from aiosendspin.server.audio import AudioFormat
from aiosendspin.server.roles.color.group import ColorGroupRole
from aiosendspin.server.roles.color.state import Color as SendspinColor
from aiosendspin.server.roles.visualizer.features import ExtractedFrame
from aiosendspin.server.roles.visualizer.group import VisualizerGroupRole
from music_assistant_models.enums import PlayerType

from light_controller.adapters.sendspin import (
    BAND_CENTERS_HZ,
    SendspinSource,
    events_of,
    palette_of,
)
from light_controller.adapters.songs import SongLookup
from light_controller.adapters.tracks import TrackFollower
from light_controller.engine.audio import (
    AudioPipeline,
    BeatEvent,
    DominantFrequencyEvent,
    FeatureEvent,
    LoudnessEvent,
    OnsetEvent,
    PaletteEvent,
    SongEvent,
    SourceUnavailableError,
    SpectrumEvent,
    TrackEvent,
)
from light_controller.engine.audio.song import SongAnalysis, build_song_map
from light_controller.engine.audio.stages import Loudness, Palette
from light_controller.engine.color import Color
from light_controller.engine.effects import LoudnessEffect
from light_controller.engine.zone import Zone
from music_assistant.mass import MusicAssistant

from .fakes import FakeDriver

if TYPE_CHECKING:
    from aiosendspin.server import SendspinClient

RATE = 48_000
CLIENT_ID = "light-controller-test"


class RecordingSink:
    """Writes down what a source reports."""

    def __init__(self) -> None:
        self.events: list[FeatureEvent] = []
        self.calls: list[object] = []

    def on_started(self) -> None:
        self.calls.append("started")

    def on_event(self, event: FeatureEvent) -> None:
        self.events.append(event)

    def on_cleared(self, event_type: type[FeatureEvent] | None = None) -> None:
        self.calls.append(event_type or "cleared")

    def on_ended(self) -> None:
        self.calls.append("ended")

    def of[EventT: FeatureEvent](self, event_type: type[EventT]) -> list[EventT]:
        return [event for event in self.events if isinstance(event, event_type)]


class FakeSongs(SongLookup):
    """Finds one song, or fails."""

    def __init__(self, result: SongEvent | Exception) -> None:
        self.result = result
        self.release = asyncio.Event()

    async def find(self, beats: Sequence[BeatEvent]) -> SongEvent | None:
        await self.release.wait()
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _tone(hz: float, level: float, seconds: float) -> bytes:
    times = np.arange(int(RATE * seconds)) / RATE
    mono = (np.sin(2 * np.pi * hz * times) * level * 32767).astype("<i2")
    return np.repeat(mono, 2).tobytes()


def _song_event() -> SongEvent:
    song = build_song_map(
        SongAnalysis(
            duration=64.0, downbeats=[bar * 2.0 for bar in range(32)], rms_energy=[0.5] * 64
        )
    )
    assert song is not None
    return SongEvent(0, song)


def _client(source: SendspinSource) -> SendspinClient:
    assert source._client is not None
    return source._client


def _beats(source: SendspinSource) -> VisualizerGroupRole:
    return cast("VisualizerGroupRole", _client(source).group.group_role("visualizer"))


@pytest.fixture
async def source(mass: MusicAssistant) -> AsyncGenerator[SendspinSource]:
    source = SendspinSource(mass, CLIENT_ID, "Test lights")
    yield source
    await source.stop()


async def test_music_becomes_events(source: SendspinSource) -> None:
    sink = RecordingSink()
    await source.start(sink)
    group = _client(source).group
    stream = group.start_stream()
    for hz, level in ((100.0, 0.05), (4000.0, 0.8)):
        stream.prepare_audio(_tone(hz, level, 1.0), AudioFormat(RATE, 16, 2))
        await stream.commit_audio()
    assert sink.calls.count("started") == 1

    # the lights hear of the music before the speakers play it
    assert max(event.timestamp_us for event in sink.events) > source.now_us()
    loudness = sink.of(LoudnessEvent)
    assert all(0.0 <= event.level <= 1.0 for event in loudness)
    assert loudness[-3].level > loudness[3].level + 0.2
    tones = sink.of(DominantFrequencyEvent)
    assert tones[3].hz == pytest.approx(100.0, rel=0.1)
    assert tones[-3].hz == pytest.approx(4000.0, rel=0.05)
    assert sink.of(OnsetEvent)

    # the band that lights up is the one whose center is nearest to the tone
    bands = sink.of(SpectrumEvent)[-3].bands
    assert len(bands) == len(BAND_CENTERS_HZ)
    nearest = min(range(len(bands)), key=lambda index: abs(BAND_CENTERS_HZ[index] - 4000.0))
    assert abs(bands.index(max(bands)) - nearest) <= 1

    stream.clear()
    assert "cleared" in sink.calls
    await group.stop()
    assert sink.calls[-1] == "ended"


async def test_a_zone_lights_up_with_the_music(source: SendspinSource) -> None:
    driver = FakeDriver()
    zone = Zone(
        "test",
        source=source,
        pipeline=AudioPipeline([Loudness(), Palette()]),
        effect=LoudnessEffect(floor=0.0),
        drivers=[driver],
        stop_delay_s=0.05,
    )
    await zone.start()
    group = _client(source).group
    cast("ColorGroupRole", group.group_role("color")).set_color(SendspinColor(primary=(255, 0, 0)))
    stream = group.start_stream()
    stream.prepare_audio(_tone(440.0, 0.8, 2.0), AudioFormat(RATE, 16, 2))
    await stream.commit_audio()
    async with asyncio.timeout(5):
        while not any(payload[0] > 100 for payload in driver.transport.sent):  # noqa: ASYNC110
            await asyncio.sleep(0.01)
    # only the red of the cover
    assert all(payload[1:] == bytes(2) for payload in driver.transport.sent)
    await zone.stop()
    assert not driver.transport.is_open


async def test_player_is_shown_as_a_light(mass: MusicAssistant, source: SendspinSource) -> None:
    await source.start(RecordingSink())
    async with asyncio.timeout(5):
        while (player := mass.players.get_player_by_protocol(CLIENT_ID)) is None:  # noqa: ASYNC110
            await asyncio.sleep(0.01)
    assert player.type is PlayerType.LIGHT


async def test_cover_colors_arrive_and_go(source: SendspinSource) -> None:
    sink = RecordingSink()
    await source.start(sink)
    role = cast("ColorGroupRole", _client(source).group.group_role("color"))
    role.set_color(SendspinColor(primary=(255, 0, 0)))
    assert sink.of(PaletteEvent)[-1].colors == {"primary": Color(1.0)}
    role.clear()
    assert sink.of(PaletteEvent)[-1].colors == {}


async def test_beats_bring_the_song(mass: MusicAssistant) -> None:
    songs = FakeSongs(_song_event())
    source = SendspinSource(mass, CLIENT_ID, "Test lights", songs=songs)
    sink = RecordingSink()
    await source.start(sink)
    try:
        now_us = source.now_us()
        beats = [BeatTiming(now_us + 1_000_000, True), BeatTiming(now_us + 1_500_000, False)]
        _beats(source).append_beat_schedule(beats)
        assert [event.is_downbeat for event in sink.of(BeatEvent)] == [True, False]
        songs.release.set()
        await asyncio.sleep(0.01)
        assert sink.of(SongEvent) == [songs.result]
        _beats(source).clear_beat_schedule()
        assert sink.calls[-2:] == [BeatEvent, SongEvent]
    finally:
        await source.stop()


async def test_tracks_are_followed_while_music_plays(mass: MusicAssistant) -> None:
    class FakeTracks(TrackFollower):
        running = 0

        async def run(
            self,
            client: SendspinClient,
            now_us: Callable[[], int],
            report: Callable[[TrackEvent], None],
        ) -> None:
            self.running += 1
            try:
                report(TrackEvent(now_us(), client.client_id))
                await asyncio.Event().wait()
            finally:
                self.running -= 1

    tracks = FakeTracks(mass)
    source = SendspinSource(mass, CLIENT_ID, "Test lights", tracks=tracks)
    sink = RecordingSink()
    await source.start(sink)
    try:
        assert tracks.running == 0
        group = _client(source).group
        stream = group.start_stream()
        stream.prepare_audio(_tone(440.0, 0.8, 0.5), AudioFormat(RATE, 16, 2))
        await stream.commit_audio()
        await asyncio.sleep(0.01)
        assert [event.track_id for event in sink.of(TrackEvent)] == [CLIENT_ID]
        # a seek makes the lights forget the tracks, so they are told again
        stream.clear()
        await asyncio.sleep(0.01)
        assert len(sink.of(TrackEvent)) == 2
        assert tracks.running == 1
        await group.stop()
        await asyncio.sleep(0.01)
        assert tracks.running == 0
    finally:
        await source.stop()


async def test_a_song_found_after_a_seek_is_dropped(mass: MusicAssistant) -> None:
    songs = FakeSongs(_song_event())
    source = SendspinSource(mass, CLIENT_ID, "Test lights", songs=songs)
    sink = RecordingSink()
    await source.start(sink)
    try:
        _beats(source).append_beat_schedule([BeatTiming(source.now_us() + 1_000_000, True)])
        await asyncio.sleep(0.01)
        _beats(source).clear_beat_schedule()
        songs.release.set()
        await asyncio.sleep(0.01)
        assert not sink.of(SongEvent)
    finally:
        await source.stop()


async def test_a_failed_lookup_leaves_the_beats(
    mass: MusicAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    songs = FakeSongs(RuntimeError("database gone"))
    songs.release.set()
    source = SendspinSource(mass, CLIENT_ID, "Test lights", songs=songs)
    sink = RecordingSink()
    await source.start(sink)
    try:
        _beats(source).append_beat_schedule([BeatTiming(source.now_us() + 1_000_000, True)])
        await asyncio.sleep(0.01)
        assert sink.of(BeatEvent)
        assert "Could not look up the song" in caplog.text
    finally:
        await source.stop()


async def test_stop_removes_the_player_and_start_works_again(source: SendspinSource) -> None:
    await source.start(RecordingSink())
    assert source._server is not None
    server = source._server
    await source.stop()
    assert server.get_client(CLIENT_ID) is None
    with pytest.raises(SourceUnavailableError):
        source.now_us()
    await source.start(RecordingSink())
    assert server.get_client(CLIENT_ID) is not None


async def test_start_without_sendspin(
    mass: MusicAssistant, source: SendspinSource, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mass, "get_provider", lambda _: None)
    with pytest.raises(SourceUnavailableError):
        await source.start(RecordingSink())


def test_a_frame_yields_only_what_it_holds() -> None:
    assert list(events_of(ExtractedFrame(timestamp_us=5))) == []
    assert list(events_of(ExtractedFrame(timestamp_us=5, peak=255))) == [OnsetEvent(5, 1.0)]
    # silence is a measurement, not a missing one
    assert list(events_of(ExtractedFrame(timestamp_us=5, loudness=0))) == [LoudnessEvent(5, 0.0)]


def test_palette_keeps_its_moment() -> None:
    event = palette_of(ColorStatePayload(timestamp=7, accent=(0, 0, 255)))
    assert event == PaletteEvent(7, {"accent": Color(0.0, 0.0, 1.0)})
