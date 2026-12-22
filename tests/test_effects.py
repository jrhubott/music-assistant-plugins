"""The light shows, against frames recorded from the Hue plugin they come from."""

from __future__ import annotations

import itertools

import numpy as np
import pytest

from light_controller.engine.audio.state import LoudnessState, MusicState
from light_controller.engine.color import Color
from light_controller.engine.effects import (
    EFFECTS,
    HUE_SHOWS,
    PartySettings,
    ShowSettings,
    create_effect,
)
from light_controller.engine.light import Light

from .shows import FRAMES, KEEP_EVERY, RECORDING, play, shows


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
