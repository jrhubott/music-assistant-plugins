"""The music as DMX values."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from light_controller.adapters.sendspin import BAND_CENTERS_HZ
from light_controller.drivers import e131
from light_controller.drivers.e131_music import MAX_ADDRESS, E131MusicDriver
from light_controller.engine.audio import MusicState
from light_controller.engine.audio.song import SongDrop, SongMap, SongSection
from light_controller.engine.audio.state import (
    BeatState,
    DominantFrequencyState,
    LoudnessState,
    OnsetState,
    PaletteState,
    SongState,
    SpectrumState,
    StatePart,
)
from light_controller.engine.color import Color
from light_controller.engine.signals import SIGNALS

from .driver_contract import DriverContract
from .test_e131 import SOURCE_ID, Receiver

SONG = SongMap(
    style="club",
    score=2.0,
    sections=(SongSection("groove", 0.0, 60.0, 0.8),),
    drops=(SongDrop(10.0, 20.0, 1.0), SongDrop(30.0, 40.0, 0.5)),
    vocals=(),
)


def _read(*parts: StatePart) -> dict[str, int]:
    """Return the value of every signal by name."""
    state = MusicState(0, parts)
    return {signal.name: signal.read(state) for signal in SIGNALS}


def test_places_never_move() -> None:
    assert [signal.name for signal in SIGNALS] == [
        "Playing",
        "Loudness",
        "Energy",
        "Trend",
        "Bass",
        "Mid",
        "Treble",
        "Hit",
        "Beat",
        "Bar",
        "Beat progress",
        "Bar progress",
        "Beat number",
        "Tempo",
        "Dominant frequency",
        "Dominant frequency strength",
        "Section",
        "Vocals",
        "Build-up",
        "Drop",
        "Cover primary red",
        "Cover primary green",
        "Cover primary blue",
        "Cover accent red",
        "Cover accent green",
        "Cover accent blue",
        *(f"Band {number}" for number in range(1, len(BAND_CENTERS_HZ) + 1)),
    ]


def test_silence() -> None:
    values = _read()
    assert {name for name, value in values.items() if value} == {"Playing", "Trend"}
    assert values["Trend"] == 128


def test_levels() -> None:
    values = _read(
        LoudnessState(fast=1.0, slow=0.5, trend=-1.0),
        SpectrumState(bands=(0.0, 1.0), bass=1.0, mid=0.2, treble=2.0),
        OnsetState(level=0.4),
        DominantFrequencyState(position=0.6, strength=0.8),
        PaletteState({"primary": Color(1.0, 0.5, 0.0)}),
    )
    assert [values[name] for name in ("Loudness", "Energy", "Trend")] == [255, 128, 0]
    assert [values[name] for name in ("Bass", "Mid", "Treble", "Hit")] == [255, 51, 255, 102]
    assert (values["Dominant frequency"], values["Dominant frequency strength"]) == (153, 204)
    assert [values[f"Cover primary {part}"] for part in ("red", "green", "blue")] == [255, 128, 0]
    assert values["Cover accent red"] == 0
    assert [values[f"Band {number}"] for number in (1, 2, 3)] == [0, 255, 0]


def test_beats() -> None:
    beat = BeatState(locked=True, bpm=128.4, beat_phase=0.2, bar_phase=0.3, beat_in_bar=1)
    values = _read(beat)
    assert [values[name] for name in ("Beat", "Bar", "Beat number", "Tempo")] == [204, 0, 2, 128]
    assert (values["Beat progress"], values["Bar progress"]) == (51, 76)
    assert _read(BeatState(locked=True, is_downbeat=True))["Bar"] == 255


@pytest.mark.parametrize(
    ("position_s", "building", "build", "drop"),
    [
        (5.0, False, 0, 0),
        (15.0, True, 128, 0),
        (20.0, False, 0, 255),
        (20.5, False, 0, 128),
        (25.0, False, 0, 0),
        (40.2, False, 0, 204),
    ],
)
def test_builds_and_drops(position_s: float, building: bool, build: int, drop: int) -> None:
    values = _read(
        SongState(known=True, position_s=position_s, section="groove", building=building, map=SONG)
    )
    assert (values["Build-up"], values["Drop"]) == (build, drop)
    assert values["Section"] == 150


@pytest.fixture
def receiver(monkeypatch: pytest.MonkeyPatch) -> Iterator[Receiver]:
    node = Receiver()
    monkeypatch.setattr(e131, "PORT", node.port)
    yield node
    node.close()


def _driver(address: int = 1, universe: int = 7) -> E131MusicDriver:
    return E131MusicDriver(
        "Console", universe=universe, address=address, source_id=SOURCE_ID, host="127.0.0.1"
    )


@pytest.mark.usefixtures("receiver")
class TestContract(DriverContract):
    has_lights = False

    def make_driver(self) -> E131MusicDriver:
        return _driver()


async def test_sends_the_signals_at_their_address(receiver: Receiver) -> None:
    driver = _driver(address=MAX_ADDRESS)
    await driver.start()
    driver.publish(MusicState(0, [SpectrumState(bands=(0.0,) * 16 + (1.0,))]))
    [packet] = await receiver.packets(1)
    assert (packet.universe, packet.source_id) == (7, SOURCE_ID)
    assert packet.slots[MAX_ADDRESS - 1] == 255
    assert packet.slots[511] == 255
    assert not any(packet.slots[: MAX_ADDRESS - 1])

    await driver.close()
    last = await receiver.packets(4)
    assert [packet.is_last for packet in last] == [False, True, True, True]
    assert not any(any(packet.slots) for packet in last)


@pytest.mark.parametrize("values", [{"universe": 0}, {"address": 0}, {"address": MAX_ADDRESS + 1}])
def test_impossible_places(values: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="must be 1 to"):
        _driver(**values)
