"""The light shows, against frames recorded from the Hue plugin they come from."""

from __future__ import annotations

import itertools
from dataclasses import replace

import numpy as np
import pytest

from light_controller.engine.audio import AudioPipeline
from light_controller.engine.audio.state import LoudnessState, MusicState
from light_controller.engine.color import Color
from light_controller.engine.effects import (
    EFFECTS,
    HUE_SHOWS,
    PartySettings,
    ShowSettings,
    create_effect,
)
from light_controller.engine.effects.party.show import PARTY_EFFECTS
from light_controller.engine.light import Light, row_positions
from light_controller.engine.preview import PREVIEWS, _music, _stages, render_preview

from .scenario import ROOMS, Scenario
from .shows import FRAMES, KEEP_EVERY, RECORDING, UINT16_MAX, play, shows


@pytest.mark.parametrize("name", shows())
def test_shows_look_like_the_hue_plugin(name: str) -> None:
    with np.load(RECORDING) as recording:
        expected = recording[name].astype(int)
    frames = np.array(list(itertools.islice(play(shows()[name]), 0, FRAMES, KEEP_EVERY)))
    assert frames.shape == expected.shape
    # other processors round a little differently
    assert np.abs(frames - expected).max() <= 1
    assert len(np.unique(frames.reshape(len(frames), -1), axis=0)) > len(frames) / 3


@pytest.mark.parametrize("name", EFFECTS)
def test_shows_start_without_any_music(name: str) -> None:
    effect = create_effect(name)
    assert effect.render(MusicState(1), []) == []
    colors = effect.render(MusicState(1), [Light("one"), Light("two")])
    assert len(colors) == 2
    assert all(isinstance(color, Color) for color in colors)
    effect.reset()


@pytest.mark.parametrize("awesome", [True, False])
@pytest.mark.parametrize("style", ["chill", "groove", "club", "rave"])
def test_party_auto_can_do_without_white(style: str, awesome: bool) -> None:
    show = ShowSettings(
        style=style,
        intensity="brutal",
        white_amount="max",
        strobes="peaks",
        effects=dict.fromkeys(PARTY_EFFECTS, "always"),
        awesome=awesome,
    )
    scenario = Scenario(seed=21, lights=ROOMS["walls"])

    def shows_white(show: ShowSettings) -> bool:
        """Return whether it matters which white the hits have, so whether there are any."""
        normal, full = (
            list(play(("party_auto", scenario, PartySettings(full_white=full, show=show))))
            for full in (False, True)
        )
        assert max(max(color) for frame in normal for color in frame) > UINT16_MAX / 2
        return normal != full

    assert shows_white(show)
    assert not shows_white(replace(show, white_flashes=False))


def test_unknown_shows_are_refused() -> None:
    with pytest.raises(ValueError, match="Unknown effect 'disco'"):
        create_effect("disco")


@pytest.mark.parametrize("name", sorted(set(EFFECTS) - set(HUE_SHOWS)))
def test_other_shows_keep_colors_below_the_ceiling(name: str) -> None:
    [color] = create_effect(name).render(MusicState(1, [LoudnessState(fast=1.0)]), [Light("one")])
    assert 0.5 < color.peak <= PartySettings().ceiling + 1e-9


def test_other_shows_limit_flashes_unless_told_not_to() -> None:
    def flashes(*, flash_limit: bool) -> int:
        """Return how often the light jumps up during two seconds of ten hits per second."""
        effect = create_effect(
            "loudness", PartySettings(show=ShowSettings(flash_limit=flash_limit))
        )
        peaks = [
            effect.render(
                MusicState(frame * 50_000, [LoudnessState(fast=float(frame % 2))]), [Light("one")]
            )[0].peak
            for frame in range(40)
        ]
        return sum(after - before > 0.3 for before, after in itertools.pairwise(peaks))

    assert flashes(flash_limit=False) == 20
    assert flashes(flash_limit=True) <= 6


@pytest.mark.parametrize("name", EFFECTS)
def test_shows_go_on_when_lights_move(name: str) -> None:
    before = [Light(str(x), (x / 3 - 1, 0.0, 0.0)) for x in range(7)]
    mirrored = [Light(light.name, (-light.position[0], 0.0, 0.0)) for light in before]

    def play_(then: list[Light]) -> list[list[Color]]:
        """Return the frames after the first seconds, when the lights may have moved."""
        pipeline = AudioPipeline(_stages())
        for event in _music(16):
            pipeline.push(event)
        effect = create_effect(name, seed=1)
        return [
            list(
                effect.render(pipeline.state_at(1_000_000 + n * 50_000), before if n < 60 else then)
            )
            for n in range(120)
        ][60:]

    stayed = play_(before)
    # another list with the same places changes nothing: the show does not start again
    assert play_(list(before)) == stayed
    if name in PREVIEWS and name not in {"shockwave", "two_tone"}:
        assert play_(mirrored) != stayed


@pytest.mark.parametrize("name", PREVIEWS)
@pytest.mark.parametrize("count", [1, 7, 512])
def test_previews(name: str, count: int) -> None:
    lights = [Light(str(n), place) for n, place in enumerate(row_positions(count))]
    preview = render_preview(name, lights)
    assert all(len(frame) == count * 3 for frame in preview.frames)
    assert len(set(preview.frames)) > 5
    if name == "chase":
        # it reaches both ends, also of a long strip, where it skips some lights
        for part in (slice(12), slice(-12, None)):
            assert max(max(frame[part]) for frame in preview.frames) > 100
