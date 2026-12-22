"""The audio pipeline."""

from __future__ import annotations

import pytest

from light_controller.engine.audio import (
    AudioPipeline,
    BeatEvent,
    DominantFrequencyEvent,
    LoudnessEvent,
    MusicState,
    OnsetEvent,
    PaletteEvent,
    SongEvent,
    SpectrumEvent,
    TrackEvent,
    UpcomingTrack,
)
from light_controller.engine.audio.smoothing import Smoother
from light_controller.engine.audio.song import SongAnalysis, SongMap, build_song_map
from light_controller.engine.audio.stages import (
    BeatClock,
    DominantFrequency,
    Loudness,
    Onset,
    Palette,
    SongStructure,
    Spectrum,
    Tracks,
    mel_band_centers,
)
from light_controller.engine.audio.state import BeatState
from light_controller.engine.color import Color

S = 1_000_000


def test_events_wait_until_heard() -> None:
    pipeline = AudioPipeline([Loudness()])
    pipeline.push(LoudnessEvent(2 * S, 0.8))
    assert pipeline.state_at(S).loudness.fast == 0.0
    assert pipeline.state_at(2 * S).loudness.fast == pytest.approx(0.8)


def test_events_may_arrive_out_of_order() -> None:
    pipeline = AudioPipeline([DominantFrequency()])
    pipeline.push(DominantFrequencyEvent(2 * S, 880.0, 0.9))
    pipeline.push(DominantFrequencyEvent(S, 110.0, 0.9))
    assert pipeline.state_at(S).dominant_frequency.hz == 110.0
    assert pipeline.state_at(2 * S).dominant_frequency.hz == 880.0


def test_state_without_stages_is_silent() -> None:
    state = MusicState(0)
    assert state.loudness.fast == 0.0
    assert not state.beat.locked
    assert state.palette.colors == {}


def test_seek_keeps_the_palette_and_drops_the_rest() -> None:
    pipeline = AudioPipeline([Loudness(), Palette(), BeatClock()])
    red = Color(1.0)
    pipeline.push(PaletteEvent(0, {"primary": red}))
    pipeline.push(LoudnessEvent(0, 0.5))
    pipeline.push(LoudnessEvent(5 * S, 0.9))
    for index in range(20):
        pipeline.push(BeatEvent(index * S // 2))
    assert pipeline.state_at(S).beat.locked
    pipeline.clear()
    state = pipeline.state_at(6 * S)
    assert state.loudness.fast == 0.0
    assert not state.beat.locked
    assert state.palette.colors == {"primary": red}


def test_clear_type_only_touches_that_type() -> None:
    pipeline = AudioPipeline([Loudness(), BeatClock()])
    pipeline.push(LoudnessEvent(0, 0.5))
    pipeline.push(BeatEvent(0))
    pipeline.push(BeatEvent(S))
    pipeline.clear_type(BeatEvent)
    state = pipeline.state_at(S // 2)
    assert not state.beat.locked
    assert state.loudness.fast == pytest.approx(0.5)


def test_loudness_trend_follows_builds_and_fades() -> None:
    pipeline = AudioPipeline([Loudness()])
    for index in range(200):
        pipeline.push(LoudnessEvent(index * S // 20, 0.2 if index < 100 else 0.8))
    before = pipeline.state_at(5 * S - 1).loudness
    build = pipeline.state_at(7 * S).loudness
    assert before.trend == pytest.approx(0.0)
    assert build.trend > 0.5
    assert build.fast > build.slow
    for index in range(200, 260):
        pipeline.push(LoudnessEvent(index * S // 20, 0.0))
    assert pipeline.state_at(13 * S).loudness.trend < 0


def test_smoothing_does_not_depend_on_the_rate() -> None:
    coarse, fine = Smoother(0.5), Smoother(0.5)
    coarse.update(0.0, 0.0)
    fine.update(0.0, 0.0)
    coarse.update(1.0, 0.4)
    for _ in range(40):
        fine.update(1.0, 0.01)
    assert coarse.value == pytest.approx(fine.value)


def test_dominant_frequency_has_equal_steps_per_octave() -> None:
    positions = []
    for hz in (100.0, 200.0, 400.0, 800.0, 1600.0):
        stage = DominantFrequency(low_hz=100.0, high_hz=1600.0)
        stage.consume(DominantFrequencyEvent(0, hz, 1.0))
        positions.append(stage.snapshot(0).position)
    assert positions == pytest.approx([0.0, 0.25, 0.5, 0.75, 1.0])


@pytest.mark.parametrize(("hz", "strength"), [(3000.0, 0.1), (0.0, 0.0), (0.0, 1.0)])
def test_weak_frequency_readings_are_not_followed(hz: float, strength: float) -> None:
    stage = DominantFrequency()
    stage.consume(DominantFrequencyEvent(0, 440.0, 0.8))
    before = stage.snapshot(0)
    stage.consume(DominantFrequencyEvent(S, hz, strength))
    after = stage.snapshot(S)
    assert before.clear
    assert not after.clear
    assert (after.hz, after.position) == (before.hz, before.position)


def test_spectrum_groups_bands() -> None:
    stage = Spectrum([100.0, 1000.0, 2000.0, 8000.0])
    stage.consume(SpectrumEvent(0, (1.0, 0.2, 0.4, 0.6)))
    state = stage.snapshot(0)
    assert state.bass == pytest.approx(1.0)
    assert state.mid == pytest.approx(0.3)
    assert state.treble == pytest.approx(0.6)


def test_spectrum_refuses_another_number_of_bands() -> None:
    with pytest.raises(ValueError, match="zip"):
        Spectrum([100.0, 200.0]).consume(SpectrumEvent(0, (1.0,)))


def test_mel_bands_cover_every_group() -> None:
    centers = mel_band_centers(17, 20.0, 20_000.0)
    assert list(centers) == sorted(centers)
    assert 20 < centers[0] < 300
    assert 4000 < centers[-1] < 20_000


def test_onset_fades_and_ignores_weak_hits() -> None:
    stage = Onset(fade_us=200_000)
    stage.consume(OnsetEvent(0, 0.1))
    assert stage.snapshot(0).level == 0.0
    stage.consume(OnsetEvent(0, 0.8))
    assert stage.snapshot(0).level == pytest.approx(0.8)
    assert stage.snapshot(100_000).level == pytest.approx(0.4)
    assert stage.snapshot(300_000).level == 0.0


def _schedule(beats: int, beats_per_bar: int) -> BeatClock:
    clock = BeatClock()
    for index in range(beats):
        clock.consume(BeatEvent(index * S // 2, is_downbeat=index % beats_per_bar == 0))
    return clock


@pytest.mark.parametrize("beats_per_bar", [3, 4])
def test_beat_clock_finds_beat_and_bar(beats_per_bar: int) -> None:
    state = _schedule(12, beats_per_bar).snapshot(S + S // 4)
    assert state.locked
    assert state.bpm == pytest.approx(120.0)
    assert state.beat_phase == pytest.approx(0.5)
    assert state.beat_in_bar == 2
    assert state.bar_phase == pytest.approx(2.5 / beats_per_bar)


def test_beat_clock_ignores_repeated_beats() -> None:
    clock = _schedule(8, 4)
    for index in range(8):
        clock.consume(BeatEvent(index * S // 2, is_downbeat=index % 4 == 0))
    assert clock.snapshot(S).bpm == pytest.approx(120.0)


def test_beat_clock_is_not_locked_outside_the_schedule() -> None:
    clock = BeatClock()
    clock.consume(BeatEvent(S))
    clock.consume(BeatEvent(2 * S))
    clock.consume(BeatEvent(20 * S))
    clock.consume(BeatEvent(21 * S))
    assert not clock.snapshot(0).locked
    assert clock.snapshot(S).locked
    assert not clock.snapshot(10 * S).locked
    assert not clock.snapshot(22 * S).locked


def test_beat_clock_keeps_the_bar_over_a_long_track() -> None:
    clock = _schedule(1200, 4)
    for beat in range(1199):
        state = clock.snapshot(beat * S // 2)
        assert (state.locked, state.beat_in_bar) == (True, beat % 4)
    assert len(clock._times) < 100


def test_palette_waits_for_its_moment() -> None:
    stage = Palette()
    red, blue = {"primary": Color(1.0)}, {"primary": Color(blue=1.0)}
    stage.consume(PaletteEvent(0, red))
    stage.consume(PaletteEvent(10, blue))
    assert stage.snapshot(9).colors == red
    assert stage.snapshot(10).colors == blue


def test_a_new_palette_cancels_a_scheduled_one() -> None:
    stage = Palette()
    red, blue = {"primary": Color(1.0)}, {"primary": Color(blue=1.0)}
    stage.consume(PaletteEvent(10, red))
    stage.consume(PaletteEvent(5, blue))
    assert stage.snapshot(20).colors == blue


def _song() -> SongMap:
    # 32 bars of 2 seconds: loud, then a breakdown from 32 s, then a drop at 48 s
    bars = [index * 2.0 for index in range(32)]
    energy = [0.8] * 32 + [0.1] * 16 + [1.0] * 16
    song = build_song_map(
        SongAnalysis(
            duration=64.0,
            downbeats=bars,
            rms_energy=energy,
            vocal_activity=[0.0] * 10 + [1.0] * 10 + [0.0] * 44,
            genres=frozenset({"Techno"}),
        )
    )
    assert song is not None
    return song


def test_song_structure_knows_where_the_song_is() -> None:
    pipeline = AudioPipeline([SongStructure()])
    assert not pipeline.state_at(0).song.known
    # the song started before the lights joined
    pipeline.push(SongEvent(-4 * S, _song()))
    singing = pipeline.state_at(10 * S).song
    assert singing.position_s == pytest.approx(14.0)
    assert singing.vocals
    assert singing.drop_in_s == pytest.approx(34.0)
    assert not singing.building
    quiet = pipeline.state_at(43 * S).song
    assert quiet.section == "breakdown"
    assert quiet.building
    assert quiet.drop_impact == 1.0
    after = pipeline.state_at(50 * S).song
    assert after.section == "peak"
    assert after.drop_in_s is None


def test_song_structure_ends_with_the_song() -> None:
    pipeline = AudioPipeline([SongStructure()])
    pipeline.push(SongEvent(0, _song()))
    assert pipeline.state_at(63 * S).song.known
    assert not pipeline.state_at(70 * S).song.known


def test_a_song_with_too_little_analysis_has_no_map() -> None:
    assert build_song_map(SongAnalysis(duration=60.0, downbeats=[0.0, 2.0])) is None


def test_effects_can_see_every_event_and_what_is_ahead() -> None:
    pipeline = AudioPipeline([Loudness()])
    events = [LoudnessEvent(second * S, 0.5) for second in range(1, 5)]
    for event in (events[2], events[0], events[3], events[1]):
        pipeline.push(event)
    pipeline.push(OnsetEvent(2 * S, 1.0))
    state = pipeline.state_at(2 * S)
    assert state.heard(LoudnessEvent) == events[:2]
    assert state.heard(OnsetEvent) == [OnsetEvent(2 * S, 1.0)]
    assert state.ahead(LoudnessEvent) == events[2:]
    # each event is new only once
    assert pipeline.state_at(2 * S).heard(LoudnessEvent) == []


def test_beat_clock_counts_beats_and_schedules() -> None:
    clock = _schedule(beats=200, beats_per_bar=4)
    first = clock.snapshot(-S)
    assert first.first_us == 0
    assert first.beat_us is None
    # far enough for the first beats to be forgotten
    state = clock.snapshot(80 * S)
    assert state.beat_us is not None
    assert state.next_us is not None
    assert state.index == 160
    assert state.is_downbeat
    assert not state.next_is_downbeat
    clock.reset()
    assert clock.snapshot(0) == BeatState(schedule=1)


def test_beat_clock_knows_the_beats_around_a_break() -> None:
    clock = BeatClock()
    for second in (0, 1, 9):
        clock.consume(BeatEvent(second * S, is_downbeat=False))
    state = clock.snapshot(5 * S)
    assert not state.locked
    assert (state.beat_us, state.next_us) == (S, 9 * S)


def test_track_news_counts_at_once_until_a_seek() -> None:
    pipeline = AudioPipeline([Tracks()])
    upcoming = UpcomingTrack("b", 60 * S, 6 * S)
    pipeline.push(TrackEvent(50 * S, "a", upcoming))
    track = pipeline.state_at(0).track
    assert (track.track_id, track.upcoming) == ("a", upcoming)
    pipeline.clear()
    assert pipeline.state_at(0).track.track_id is None
