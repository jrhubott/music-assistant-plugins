"""What a light show tells about itself."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ..audio.state import StatePart


@dataclass(frozen=True, slots=True)
class AutoReport:
    """
    What Party Auto runs for the current song.

    :param style: Its style: chill, groove, club or rave.
    :param chosen_by: Where that comes from: the song, the setting, or the default for a song
        that is not analyzed.
    :param phase: What it plays now: a section of the song, or a build, dip or drop.
    :param effects: The effects that may come up.
    :param white_amount: How often it hits with white: low, medium, high or max, or off for never.
    :param strobes: When it strobes: off, big_drops, drops or peaks.
    :param blackout_beats: Beats of darkness before a drop.
    :param colors: Colors per song, None for the whole palette.
    """

    style: str
    chosen_by: str
    phase: str
    effects: tuple[str, ...]
    white_amount: str
    strobes: str
    blackout_beats: int
    colors: int | None


@dataclass(frozen=True, slots=True)
class ShowReport(StatePart):
    """
    The light show, as a part of the `MusicState` that music drivers get.

    :param name: The show that runs, one of `EFFECTS`.
    :param settings: What the user chose, by name; it holds nothing secret.
    :param look: The look of the party modes that is on now, empty for other shows.
    :param auto: What Party Auto decided, None for other shows.
    """

    name: str = ""
    settings: Mapping[str, Any] = field(default_factory=dict)
    look: str = ""
    auto: AutoReport | None = None
