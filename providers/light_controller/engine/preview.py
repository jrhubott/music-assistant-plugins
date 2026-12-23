"""Plays a light show to made-up music, to see how it moves through a room."""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from .audio import AudioPipeline
from .audio.events import (
    BeatEvent,
    DominantFrequencyEvent,
    FeatureEvent,
    LoudnessEvent,
    OnsetEvent,
    PaletteEvent,
    SpectrumEvent,
)
from .audio.stage import AnalysisStage
from .audio.stages import (
    BeatClock,
    DominantFrequency,
    Loudness,
    Onset,
    Palette,
    Spectrum,
    mel_band_centers,
)
from .color import Color
from .effects import create_effect
from .light import Light

# The shows that depend on where the lights are.
PREVIEWS: Final[tuple[str, ...]] = (
    "chase",
    "shockwave",
    "two_tone",
    "rhythm_section",
    "warm_up",
    "smooth",
    "frequency",
)
RATE_HZ: Final[int] = 15
_BEAT_US: Final[int] = 500_000
# The clock of the made-up music; some stages take zero for no time at all.
_START_US: Final[int] = 1_000_000
_SHORTEST_BEATS: Final[int] = 32
_LONGEST_FRAMES: Final[int] = 20 * RATE_HZ
_BANDS: Final[int] = 17
_COLORS: Final[dict[str, Color]] = {
    "primary": Color(0.9, 0.15, 0.3),
    "accent": Color(0.1, 0.45, 0.95),
}


@dataclass(frozen=True, slots=True)
class Preview:
    """
    A stretch of a light show that can be repeated.

    :param frames: The red, green and blue of each light in turn, one byte each, per frame.
    :param speed: How many times faster than the music it runs when played at `RATE_HZ`.
    """

    frames: tuple[bytes, ...]
    speed: float


def render_preview(name: str, lights: Sequence[Light]) -> Preview:
    """
    Return a preview of a show.

    :param name: One of `PREVIEWS`.
    :param lights: The lights, at least one.
    :raises ValueError: When there is no preview of that show.
    """
    if name not in PREVIEWS:
        raise ValueError(f"There is no preview of '{name}'")
    # A chase over a long strip takes minutes, so that is shown faster.
    beats = _SHORTEST_BEATS
    if name == "chase":
        beats = max(beats, len(lights) - 1)
    beats += -beats % 4
    length_us = beats * _BEAT_US
    count = min(length_us * RATE_HZ // 1_000_000, _LONGEST_FRAMES)
    pipeline = AudioPipeline(_stages())
    for event in _music(beats):
        pipeline.push(event)
    effect = create_effect(name, seed=1)
    frames = []
    for number in range(count):
        state = pipeline.state_at(_START_US + number * length_us // count)
        frames.append(
            bytes(
                round(255 * part)
                for color in effect.render(state, lights)
                for part in (color.red, color.green, color.blue)
            )
        )
    return Preview(tuple(frames), length_us * RATE_HZ / 1_000_000 / count)


def _stages() -> list[AnalysisStage[Any, Any]]:
    """Return what listens to the made-up music."""
    return [
        BeatClock(),
        DominantFrequency(),
        Loudness(),
        Onset(),
        Palette(),
        Spectrum(mel_band_centers(_BANDS, 20, 20_000)),
    ]


def _music(beats: int) -> list[FeatureEvent]:
    """Return a kick on every beat, a snare on every other and hi-hats in between."""
    rng = random.Random(1)  # noqa: S311
    events: list[FeatureEvent] = [PaletteEvent(0, _COLORS)]
    # one more beat, because a beat only counts when the next one is known
    events += [
        BeatEvent(_START_US + beat * _BEAT_US, is_downbeat=beat % 4 == 0)
        for beat in range(beats + 1)
    ]
    # a long preview is of a chase, which follows only the beats
    stride = 1 if beats <= _SHORTEST_BEATS else 5
    for step in range(0, beats * 10, stride):
        at_us = _START_US + step * _BEAT_US // 10
        beat, part = divmod(step, 10)
        fall = 1.0 - part / 10
        kick, snare = fall, fall if beat % 2 else 0.0
        hat = 1.0 - (part % 5) / 5
        levels = (kick,) * 5 + (snare,) * 6 + (hat,) * 6
        events.append(
            SpectrumEvent(
                at_us, tuple(0.15 + 0.6 * level + rng.uniform(0.0, 0.05) for level in levels)
            )
        )
        events.append(LoudnessEvent(at_us, 0.55 + 0.3 * fall))
        events.append(DominantFrequencyEvent(at_us, 90.0 * 2.0 ** (beat % 8 / 2), 0.8))
        if part == 0:
            events.append(OnsetEvent(at_us, 0.9))
    return events
