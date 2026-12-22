"""The shows whose frames were recorded from the Hue plugin."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from light_controller.engine.effects import HUE_SHOWS, PartySettings, ShowSettings, create_effect

from .scenario import FRAME_US, ROOMS, START_US, Scenario, deliver, pipeline

RECORDING = Path(__file__).with_name("hue_plugin_frames.npz")
SEED = 7
FRAMES = 3600
# every light of every n-th frame is kept
KEEP_EVERY = 24
UINT16_MAX = 65535

type Show = tuple[str, Scenario, PartySettings]


def shows() -> dict[str, Show]:
    """Return the recorded shows by name."""
    base = Scenario(seed=21, lights=ROOMS["walls"], covers=("two hues", "many hues"))
    result: dict[str, Show] = {effect: (effect, base, PartySettings()) for effect in HUE_SHOWS}
    awesome = PartySettings(show=ShowSettings(awesome=True))
    unmapped = Scenario(seed=22, mapped=False, layouts=1, covers=("grey", "one hue"))
    result["awesome"] = ("party_auto", base, awesome)
    result["awesome without a song map"] = ("party_auto", unmapped, awesome)
    result["party without beats"] = ("party", Scenario(seed=23, has_beats=False), PartySettings())
    return result


def play(show: Show, *, seed: int = SEED) -> Iterator[list[tuple[int, int, int]]]:
    """Yield the frames of a show, to the end of its scenario."""
    name, scenario, settings = show
    audio = pipeline()
    effect = create_effect(name, settings, seed=seed)
    arrivals = scenario.arrivals()
    arrivals.reverse()
    for now_us in range(START_US, scenario.end_us(), FRAME_US):
        while arrivals and arrivals[-1].at_us <= now_us:
            arrival = arrivals.pop()
            deliver(audio, arrival)
            if arrival.event is None:
                effect.reset()
        yield [
            (int(c.red * UINT16_MAX), int(c.green * UINT16_MAX), int(c.blue * UINT16_MAX))
            for c in effect.render(audio.state_at(now_us), scenario.lights)
        ]
