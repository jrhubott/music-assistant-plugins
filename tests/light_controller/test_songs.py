"""Finding the song that plays."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, Mock

from light_controller.adapters.queue_items import genres_of
from light_controller.adapters.songs import SongLookup, song_start_us
from light_controller.engine.audio import BeatEvent
from music_assistant.models.audio_analysis import AudioAnalysisData

START_US = 90_000_000
BEATS = [index * 0.5 for index in range(128)]


def _analysis(offset_s: float = 0.0) -> AudioAnalysisData:
    return AudioAnalysisData(
        duration=64.0,
        beats=[offset_s + beat * (1.0 + offset_s) for beat in BEATS],
        downbeats=BEATS[::4],
        rms_energy=[0.5] * 1800,
    )


def _ahead(count: int) -> list[BeatEvent]:
    return [
        BeatEvent(START_US + int(beat * 1_000_000), index % 4 == 0)
        for index, beat in enumerate(BEATS)
    ][-count:]


def _item(item_id: str) -> SimpleNamespace:
    details = SimpleNamespace(item_id=item_id, provider="test", media_type="track")
    return SimpleNamespace(queue_item_id=item_id, streamdetails=details, media_item=None)


def _lookup(
    analyses: dict[str, AudioAnalysisData], current: object, upcoming: object = None
) -> tuple[SongLookup, AsyncMock]:
    async def load(item_id: str, _: str, **_kwargs: object) -> AudioAnalysisData | None:
        return analyses.get(item_id)

    get = AsyncMock(side_effect=load)
    queue = SimpleNamespace(current_item=current, next_item=upcoming)
    mass = SimpleNamespace(
        players=SimpleNamespace(
            get_player_by_protocol=Mock(), get_active_queue=Mock(return_value=queue)
        ),
        streams=SimpleNamespace(audio_analysis=SimpleNamespace(get_audio_analysis=get)),
    )
    return SongLookup(cast("Any", mass), "lights"), get


async def test_finds_the_song_and_its_start_when_joining_midway() -> None:
    lookup, get = _lookup({"a": _analysis()}, _item("a"))
    event = await lookup.find(_ahead(40))
    assert event is not None
    assert event.timestamp_us == START_US
    # a seek asks again; the song is still known
    assert await lookup.find(_ahead(10)) == event
    assert get.await_count == 1


async def test_takes_the_next_song_when_the_queue_is_behind() -> None:
    lookup, _ = _lookup({"old": _analysis(0.1), "new": _analysis()}, _item("old"), _item("new"))
    event = await lookup.find(_ahead(40))
    assert event is not None
    assert event.timestamp_us == START_US


async def test_no_song_without_a_match() -> None:
    lookup, _ = _lookup({"other": _analysis(0.1)}, _item("other"))
    assert await lookup.find(_ahead(40)) is None
    lookup, _ = _lookup({}, _item("a"))
    assert await lookup.find(_ahead(40)) is None
    lookup, _ = _lookup({}, None)
    assert await lookup.find(_ahead(40)) is None


def test_start_needs_beats_that_fit() -> None:
    assert song_start_us(BEATS, []) is None
    assert song_start_us(BEATS[:3], _ahead(4)) is None


def test_genres_come_from_track_album_and_artists() -> None:
    def media(*genres: str, **more: object) -> SimpleNamespace:
        return SimpleNamespace(metadata=SimpleNamespace(genres=set(genres)), **more)

    track = media("Pop", album=media("Rock"), artists=[media("Jazz")])
    item = SimpleNamespace(media_item=track)
    assert genres_of(cast("Any", item)) == {"Pop", "Rock", "Jazz"}
    assert genres_of(cast("Any", SimpleNamespace(media_item=None))) == frozenset()
