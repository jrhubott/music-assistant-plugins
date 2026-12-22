"""The MQTT message about the song and the light show."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

import pytest

from light_controller.adapters.queue_items import info_of
from light_controller.drivers.mqtt_info import MqttInfoDriver
from light_controller.engine.audio import MusicState, TrackInfo
from light_controller.engine.audio.song import (
    SongAnalysis,
    SongDrop,
    SongFacts,
    SongMap,
    SongSection,
    build_song_map,
)
from light_controller.engine.audio.state import SongState, StatePart, TrackState
from light_controller.engine.effects import (
    EFFECTS,
    AutoReport,
    PartySettings,
    ShowReport,
    ShowSettings,
    create_effect,
)
from light_controller.engine.light import Light
from light_controller.engine.outputs import OutputRunner

from .driver_contract import DriverContract
from .fakes import until

TOPIC = "light_controller/patio/info"
S = 1_000_000
SONG = SongMap(
    style="club",
    score=2.404,
    sections=(SongSection("calm", 0.0, 31.04, 0.5), SongSection("peak", 31.04, 90.0, 1.0)),
    drops=(SongDrop(50.0, 62.54, 1.0),),
    vocals=(),
    facts=SongFacts(bpm=126.04, energy=7.0, reasons={"tempo": 1.0, "loudness": 1.404}),
)
AUTO = AutoReport("club", "song", "peak", ("backbeat",), "high", "drops", 1, 2)


class FakeBroker:
    """Keeps what is published, as the broker does."""

    def __init__(self) -> None:
        self.messages: list[Any] = []
        self.is_down = False

    async def publish(self, topic: str, payload: str) -> None:
        if self.is_down:
            raise ConnectionError("gone")
        assert topic == TOPIC
        self.messages.append(json.loads(payload))


class TestContract(DriverContract):
    has_lights = False

    def make_driver(self) -> MqttInfoDriver:
        return MqttInfoDriver("Patio", TOPIC, FakeBroker().publish)


@pytest.fixture
def broker() -> FakeBroker:
    return FakeBroker()


@pytest.fixture
def driver(broker: FakeBroker) -> MqttInfoDriver:
    return MqttInfoDriver("Patio", TOPIC, broker.publish)


def _music(*parts: StatePart, at_s: int = 40) -> MusicState:
    return MusicState(at_s * S, parts)


def _track(title: str = "One", start_us: int = 0) -> TrackState:
    info = TrackInfo(title, ("Beyoncé",), "Album", 90.0, ("house",))
    return TrackState("a", info=info, next_info=TrackInfo("Two"), start_us=start_us)


async def test_the_whole_message(broker: FakeBroker, driver: MqttInfoDriver) -> None:
    await driver.start()
    song = SongState(known=True, position_s=40.0, section="peak", vocals=True, map=SONG)
    show = ShowReport("party_auto", {"awesome": True}, "shockwave", AUTO)
    driver.publish(_music(_track(), song, show))
    await until(lambda: broker.messages)
    [message] = broker.messages
    started = datetime.fromisoformat(message["song"].pop("started_at"))
    assert (datetime.now(UTC) - started).total_seconds() == pytest.approx(40, abs=3)
    assert message == {
        "zone": "Patio",
        "playing": True,
        "song": {
            "title": "One",
            "artists": ["Beyoncé"],
            "album": "Album",
            "duration": 90.0,
            "genres": ["house"],
        },
        "next_song": {
            "title": "Two",
            "artists": [],
            "album": None,
            "duration": None,
            "genres": [],
        },
        "settings": {"awesome": True},
        "auto": {
            "style": "club",
            "chosen_by": "song",
            "effects": ["backbeat"],
            "white_amount": "high",
            "strobes": "drops",
            "blackout_beats": 1,
            "colors": 2,
            "analyzed": True,
            "score": 2.4,
            "reasons": {"tempo": 1.0, "loudness": 1.4},
            "tempo": 126.0,
            "loudness": None,
            "energy": 7.0,
            "danceability": None,
            "sections": [
                {"kind": "calm", "from": 0.0, "to": 31.0},
                {"kind": "peak", "from": 31.0, "to": 90.0},
            ],
            "drops": [{"at": 62.5, "impact": 1.0}],
        },
        "now": {
            "show": "party_auto",
            "look": "shockwave",
            "phase": "peak",
            "section": "peak",
            "vocals": True,
            "building": False,
            "next_drop_at": 62.5,
        },
    }
    await driver.close()
    last = broker.messages[-1]
    assert set(last) == set(message)
    assert last["settings"] == {"awesome": True}
    assert [last[key] for key in ("playing", "song", "next_song", "auto", "now")] == [
        False,
        None,
        None,
        None,
        None,
    ]


async def test_publishes_only_changes(broker: FakeBroker, driver: MqttInfoDriver) -> None:
    await driver.start()
    for at_s in (40, 41, 42):
        driver.publish(_music(_track(), at_s=at_s))
        await until(lambda: broker.messages)
    driver.publish(_music(_track("Other", 42 * S), at_s=42))
    await until(lambda: len(broker.messages) > 1)
    assert [message["song"]["title"] for message in broker.messages] == ["One", "Other"]
    await driver.close()


async def test_a_song_that_is_not_analyzed(broker: FakeBroker, driver: MqttInfoDriver) -> None:
    await driver.start()
    # the map of the song before is still there
    driver.publish(_music(_track(), SongState(map=SONG), ShowReport("party_auto", auto=AUTO)))
    await until(lambda: broker.messages)
    [message] = broker.messages
    assert message["auto"]["analyzed"] is False
    assert not {"score", "sections", "drops"} & set(message["auto"])
    assert message["now"]["next_drop_at"] is None
    await driver.close()


async def test_sends_everything_again_after_an_outage(
    broker: FakeBroker, driver: MqttInfoDriver
) -> None:
    runner = OutputRunner(driver, first_retry_s=0.01)
    runner.start()
    await until(lambda: driver.is_ready)
    broker.is_down = True
    driver.publish(_music(_track()))
    await until(lambda: not driver.is_ready)
    broker.is_down = False
    await until(lambda: driver.is_ready)
    driver.publish(_music(_track()))
    await until(lambda: broker.messages)
    await runner.stop()


@pytest.mark.parametrize("name", EFFECTS)
def test_every_show_reports_itself(name: str) -> None:
    effect = create_effect(name)
    show = ShowReport(name, {"effect": name})
    # also before the first frame
    assert effect.report(show).name == name
    effect.render(MusicState(0), [Light("lamp")])
    report = effect.report(show)
    assert (report.name, report.settings) == (name, {"effect": name})
    assert (report.auto is not None) == (name == "party_auto")


@pytest.mark.parametrize(
    ("settings", "song", "expected"),
    [
        (ShowSettings(intensity="hard"), SongState(), ("groove", "default")),
        (ShowSettings(awesome=True), SongState(), ("club", "default")),
        (ShowSettings(style="rave", intensity="hard"), SongState(), ("rave", "setting")),
        (
            ShowSettings(intensity="hard"),
            SongState(known=True, position_s=40.0, style="club", section="peak", map=SONG),
            ("club", "song"),
        ),
    ],
)
def test_party_auto_tells_what_it_decided(
    settings: ShowSettings, song: SongState, expected: tuple[str, str]
) -> None:
    effect = create_effect("party_auto", PartySettings(show=settings))
    effect.render(_music(song), [Light("lamp")])
    auto = effect.report(ShowReport("party_auto")).auto
    assert auto is not None
    assert (auto.style, auto.chosen_by) == expected


def test_the_reasons_add_up_to_the_score() -> None:
    song = build_song_map(
        SongAnalysis(
            duration=64.0,
            downbeats=[index * 2.0 for index in range(32)],
            rms_energy=[0.5] * 1800,
            loudness_integrated=-9.0,
            bpm=126.0,
            energy_level=7.0,
            danceability=0.8,
            genres=frozenset({"Ambient"}),
        )
    )
    assert song is not None
    assert song.facts.reasons == pytest.approx(
        {"loudness": 1.0, "tempo": 1.0, "energy": 0.5, "danceability": 0.6, "genre": -1.2}
    )
    assert song.score == pytest.approx(1.9)
    assert song.facts.bpm == 126.0


def _item(**values: Any) -> Any:
    item = {"name": "Queue name", "duration": 90, "streamdetails": None, "media_item": None}
    return cast("Any", SimpleNamespace(**(item | values)))


def test_what_a_queue_item_is() -> None:
    assert info_of(_item()) == TrackInfo("Queue name", duration_s=90)
    metadata = SimpleNamespace(genres={"house", "disco"})
    media = SimpleNamespace(
        name="One",
        artists=[SimpleNamespace(name="A"), SimpleNamespace(name="B")],
        album=SimpleNamespace(name="Album"),
        metadata=metadata,
    )
    assert info_of(_item(media_item=media)) == TrackInfo(
        "One", ("A", "B"), "Album", 90, ("disco", "house")
    )
    # a radio station has no artists, and tells what it plays
    station = SimpleNamespace(name="Station", metadata=None)
    assert info_of(_item(media_item=station, duration=None)) == TrackInfo("Station")
    live = SimpleNamespace(title="Live", artist="C", album=None, duration=None)
    details = SimpleNamespace(stream_metadata=live)
    assert info_of(_item(media_item=station, streamdetails=details)) == TrackInfo("Live", ("C",))
