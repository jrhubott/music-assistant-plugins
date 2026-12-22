"""Effects, frame stages, encoders and the registry."""

from __future__ import annotations

from itertools import pairwise

import pytest

from light_controller.engine.audio.state import (
    DominantFrequencyState,
    LoudnessState,
    MusicState,
    PaletteState,
)
from light_controller.engine.color import BLACK, Color
from light_controller.engine.effects import Effect, FrequencyColorEffect, LoudnessEffect
from light_controller.engine.frames import Brightness, FlashLimit, Frame, GamutLimit
from light_controller.engine.light import Light
from light_controller.engine.outputs import (
    ColorEncoder,
    DimmerEncoder,
    DriverCapabilities,
    DriverRegistry,
    RgbEncoder,
    RgbwEncoder,
)

from .fakes import FakeDriver

LIGHTS = [Light("left", (-1.0, 0.0, 0.0)), Light("right", (1.0, 0.0, 0.0))]
WHITE = Color(1.0, 1.0, 1.0)


@pytest.mark.parametrize("effect", [LoudnessEffect(), FrequencyColorEffect()])
def test_effects_follow_loudness(effect: Effect) -> None:
    quiet = effect.render(MusicState(0), LIGHTS)
    loud = effect.render(MusicState(0, [LoudnessState(fast=1.0)]), LIGHTS)
    assert len(quiet) == len(loud) == len(LIGHTS)
    assert all(0 < q.peak < full.peak <= 1.0 for q, full in zip(quiet, loud, strict=True))


def test_loudness_effect_shows_the_palette() -> None:
    palette = PaletteState({"primary": Color(0.5), "accent": BLACK, "on_dark": Color(blue=0.2)})
    colors = LoudnessEffect().render(MusicState(0, [LoudnessState(fast=1.0), palette]), LIGHTS)
    assert list(colors) == [Color(1.0), Color(blue=1.0)]


def test_frequency_effect_goes_from_red_to_violet() -> None:
    effect = FrequencyColorEffect(spread=0.0)
    loud = LoudnessState(fast=1.0)
    low = effect.render(MusicState(0, [loud, DominantFrequencyState(position=0.0)]), LIGHTS)[0]
    high = effect.render(MusicState(0, [loud, DominantFrequencyState(position=1.0)]), LIGHTS)[0]
    assert (low.red, low.blue) == (1.0, 0.0)
    assert high.blue == 1.0
    assert high.green == 0.0


def test_brightness_and_gamut_limit() -> None:
    frame = Frame(7, (Color(1.0, 0.5, 0.0), Color(0.2, 0.0, 0.0)))
    assert Brightness(0.5).process(frame).colors[0] == Color(0.5, 0.25, 0.0)
    limited = GamutLimit(0.8).process(frame)
    assert limited.timestamp_us == 7
    assert limited.colors[0].peak == pytest.approx(0.8)
    assert limited.colors[0].green == pytest.approx(0.4)
    assert limited.colors[1] == frame.colors[1]


def _rises(levels: list[float]) -> int:
    return sum(b - a > 0.05 for a, b in pairwise(levels))


def test_flash_limit_holds_down_a_fast_strobe() -> None:
    stage = FlashLimit()
    levels = [
        stage.process(Frame(i * 50_000, (WHITE if i % 2 else BLACK,))).colors[0].luminance
        for i in range(200)
    ]
    for start in range(len(levels) - 20):
        assert _rises(levels[start : start + 21]) <= 4
    assert _rises(levels) >= 25


def test_flash_limit_leaves_slow_flashes_and_fades_alone() -> None:
    stage = FlashLimit()
    flashes = [Frame(i * 250_000, (WHITE if i % 2 else BLACK,)) for i in range(20)]
    assert [stage.process(frame) for frame in flashes] == flashes
    fade = [Frame(5_000_000 + i * 33_000, (WHITE.scaled(i / 60),)) for i in range(60)]
    assert [stage.process(frame) for frame in fade] == fade


def test_flash_limit_survives_a_reset() -> None:
    stage = FlashLimit(max_flashes=1)
    stage.process(Frame(0, (BLACK,)))
    assert stage.process(Frame(1, (WHITE,))).colors[0] == WHITE
    stage.process(Frame(2, (BLACK,)))
    stage.reset()
    assert stage.process(Frame(3, (WHITE,))).colors[0].luminance == 0.0


@pytest.mark.parametrize(
    ("encoder", "color", "expected"),
    [
        (RgbEncoder(), Color(1.0, 0.5, 0.0), bytes([255, 128, 0])),
        (RgbEncoder("grb"), Color(1.0, 0.5, 0.0), bytes([128, 255, 0])),
        (RgbEncoder(), Color(2.0, -1.0, 0.0), bytes([255, 0, 0])),
        (RgbwEncoder(), WHITE, bytes([0, 0, 0, 255])),
        (RgbwEncoder(), Color(1.0, 0.2, 0.2), bytes([204, 0, 0, 51])),
        (DimmerEncoder(), Color(blue=1.0), bytes([255])),
    ],
)
def test_encoders(encoder: ColorEncoder[bytes], color: Color, expected: bytes) -> None:
    assert encoder.encode(color) == expected


@pytest.mark.parametrize("order", ["rg", "rgg", "rgbw"])
def test_rgb_encoder_refuses_a_bad_order(order: str) -> None:
    with pytest.raises(ValueError, match="order"):
        RgbEncoder(order)


def test_registry_creates_drivers_by_kind() -> None:
    registry = DriverRegistry()
    registry.register("fake", lambda settings: FakeDriver(settings["name"]))
    assert registry.kinds == ("fake",)
    assert registry.create("fake", {"name": "stage"}).name == "stage"
    with pytest.raises(ValueError, match="already"):
        registry.register("fake", lambda settings: FakeDriver(settings["name"]))
    with pytest.raises(ValueError, match="Unknown"):
        registry.create("laser", {})


def test_capabilities_are_checked() -> None:
    with pytest.raises(ValueError, match="max_rate_hz"):
        DriverCapabilities(max_rate_hz=0)
