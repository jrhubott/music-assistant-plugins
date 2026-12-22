"""The light shows by name, as a user picks them."""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from .base import Effect
from .classic import AMBIENT, ENERGETIC, FLASHING, SMOOTH, CoverEffect, Motion, VividHopEffect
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


# The names are those of the Hue plugin.
EFFECTS: Final[dict[str, EffectFactory]] = {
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
