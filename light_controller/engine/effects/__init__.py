"""Effects: how music becomes colors."""

from .base import Effect
from .catalog import EFFECTS, HUE_SHOWS, create_effect
from .frequency_color import FrequencyColorEffect
from .loudness import LoudnessEffect
from .party import PartySettings, ShowSettings

__all__ = [
    "EFFECTS",
    "HUE_SHOWS",
    "Effect",
    "FrequencyColorEffect",
    "LoudnessEffect",
    "PartySettings",
    "ShowSettings",
    "create_effect",
]
