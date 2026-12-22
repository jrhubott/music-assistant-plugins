"""The light shows by name, as a user picks them."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Final

from ..audio.state import MusicState
from ..color import Color
from ..frames import FlashLimit, Frame, FrameStage, GamutLimit
from ..light import Light
from .base import Effect
from .classic import AMBIENT, ENERGETIC, FLASHING, SMOOTH, CoverEffect, Motion, VividHopEffect
from .frequency_color import FrequencyColorEffect
from .loudness import LoudnessEffect
from .party import LookEffect, PartyAutoEffect, PartySettings
from .party.looks import (
    Chase,
    ColorSlam,
    Confetti,
    Look,
    RhythmSection,
    Shockwave,
    TwoTone,
    WarmUp,
)

type EffectFactory = Callable[[PartySettings, int | None], Effect]


def _cover(motion: Motion) -> EffectFactory:
    """Return the factory of a mode that moves the cover colors."""
    return lambda settings, seed: CoverEffect(motion, ceiling=settings.ceiling, seed=seed)


def _look(look: Look) -> EffectFactory:
    """Return the factory of a mode that shows one look."""
    return lambda settings, seed: LookEffect(look, settings, seed=seed)


class LimitedEffect(Effect):
    """Runs frame stages on another effect, for effects that do not limit themselves."""

    def __init__(self, effect: Effect, stages: Sequence[FrameStage]) -> None:
        """
        Initialize the effect.

        :param effect: The effect to limit.
        :param stages: The limits, in order.
        """
        self._effect = effect
        self._stages = tuple(stages)

    def render(self, state: MusicState, lights: Sequence[Light]) -> Sequence[Color]:
        """Return the limited colors."""
        frame = Frame(state.timestamp_us, tuple(self._effect.render(state, lights)))
        for stage in self._stages:
            frame = stage.process(frame)
        return list(frame.colors)

    def reset(self) -> None:
        """Reset the effect and the limits."""
        self._effect.reset()
        for stage in self._stages:
            stage.reset()


def _limited(make: Callable[[], Effect]) -> EffectFactory:
    """Return the factory of an effect that needs the limits of the party modes."""

    def create(settings: PartySettings, _seed: int | None) -> Effect:
        stages: list[FrameStage] = [GamutLimit(settings.ceiling)]
        if settings.show.flash_limit:
            stages.append(FlashLimit())
        return LimitedEffect(make(), stages)

    return create


# The shows of the Hue plugin, under its names.
HUE_SHOWS: Final[dict[str, EffectFactory]] = {
    "smooth": _cover(SMOOTH),
    "ambient": _cover(AMBIENT),
    "flashing": _cover(FLASHING),
    "energetic": _cover(ENERGETIC),
    "party": lambda settings, seed: VividHopEffect(ceiling=settings.ceiling, seed=seed),
    "party_auto": lambda settings, seed: PartyAutoEffect(settings, seed=seed),
    "chase": _look(Chase()),
    "shockwave": _look(Shockwave()),
    "color_slam": _look(ColorSlam()),
    "two_tone": _look(TwoTone()),
    "rhythm_section": _look(RhythmSection()),
    "confetti": _look(Confetti()),
    "warm_up": _look(WarmUp()),
}
EFFECTS: Final[dict[str, EffectFactory]] = {
    **HUE_SHOWS,
    "loudness": _limited(LoudnessEffect),
    "frequency": _limited(FrequencyColorEffect),
}


def create_effect(
    name: str, settings: PartySettings | None = None, *, seed: int | None = None
) -> Effect:
    """
    Return a light show.

    :param name: One of `EFFECTS`.
    :param settings: What the user set; the calmer modes only use its ceiling.
    :param seed: Makes the random choices repeatable.
    :raises ValueError: When there is no show of that name.
    """
    if name not in EFFECTS:
        raise ValueError(f"Unknown effect '{name}'")
    return EFFECTS[name](settings or PartySettings(), seed)
