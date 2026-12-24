"""The settings of a zone that can change while it plays."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from music_assistant_models.config_entries import ConfigEntry, ConfigValueOption
from music_assistant_models.enums import ConfigEntryType

from .engine.effects import (
    EFFECTS,
    Effect,
    PartySettings,
    ShowReport,
    ShowSettings,
    create_effect,
)
from .engine.effects.party.settings import LIGHT_RANGES
from .engine.effects.party.show import (
    DEFAULT_PARTY_BLACKOUTS,
    DEFAULT_PARTY_COLORS,
    DEFAULT_PARTY_EFFECT,
    DEFAULT_PARTY_HANDOFF,
    DEFAULT_PARTY_STROBES,
    DEFAULT_PARTY_STYLE,
    DEFAULT_PARTY_WHITE_AMOUNT,
    PARTY_BLACKOUTS,
    PARTY_COLORS,
    PARTY_EFFECT_CHOICES,
    PARTY_EFFECTS,
    PARTY_INTENSITIES,
    PARTY_STROBES,
    PARTY_STYLES,
    PARTY_WHITE_AMOUNTS,
)

if TYPE_CHECKING:
    from music_assistant_models.config_entries import ProviderConfig

    from .outputs.catalog import DriverPlan

_AWESOME: Final[str] = "awesome"
_NO_WHITE_FLASHES: Final[str] = "no_white_flashes"
_BRIGHTNESS: Final[str] = "brightness"
_EFFECT: Final[str] = "effect"
_PARTY_AUTO: Final[str] = "party_auto"
_MAX_LATENCY_MS: Final[int] = 3000


@dataclass(frozen=True, slots=True)
class ZoneOptions:
    """
    How a zone looks.

    :param effect: The light show, one of `EFFECTS`.
    :param party: The settings of the party modes.
    :param brightness: 0.0 to 1.0.
    :param chosen: What the user chose, by name, also where awesome mode overrides it.
    """

    effect: str
    party: PartySettings
    brightness: float
    chosen: Mapping[str, Any]

    def create_effect(self) -> Effect:
        """Return the light show."""
        return create_effect(self.effect, self.party)

    def report(self) -> ShowReport:
        """Return what outputs are told about the light show."""
        return ShowReport(self.effect, self.chosen)


def look_entries() -> list[ConfigEntry]:
    """Return the settings for how a zone looks."""
    return [
        _switch(_AWESOME, default=False),
        _switch(_NO_WHITE_FLASHES, default=False),
        ConfigEntry(
            key=_BRIGHTNESS,
            type=ConfigEntryType.INTEGER,
            default_value=100,
            range=(0, 100),
            immediate_apply=True,
            depends_on=_AWESOME,
            depends_on_value_not=True,
            category="settings",
        ),
        ConfigEntry(
            key=_EFFECT,
            type=ConfigEntryType.STRING,
            default_value="smooth",
            options=[ConfigValueOption(effect) for effect in EFFECTS],
            depends_on=_AWESOME,
            depends_on_value_not=True,
            category="settings",
        ),
        _choice("party_style", PARTY_STYLES, DEFAULT_PARTY_STYLE, always=True),
        _choice("party_intensity", PARTY_INTENSITIES, "hard"),
        _choice("party_white_amount", PARTY_WHITE_AMOUNTS, DEFAULT_PARTY_WHITE_AMOUNT),
        _choice("party_strobes", PARTY_STROBES, DEFAULT_PARTY_STROBES),
        _choice("party_blackouts", PARTY_BLACKOUTS, DEFAULT_PARTY_BLACKOUTS),
        _choice("party_colors", PARTY_COLORS, DEFAULT_PARTY_COLORS),
        _choice("party_light_range", tuple(LIGHT_RANGES), "balanced"),
        _switch("party_handoff", default=DEFAULT_PARTY_HANDOFF, party=True),
        _switch("party_full_white", default=False, party=True),
        _switch("party_vivid_colors", default=False),
        _switch("party_color_hop", default=False, party=True),
        *(
            _choice(_effect_key(effect), PARTY_EFFECT_CHOICES, DEFAULT_PARTY_EFFECT, advanced=True)
            for effect in PARTY_EFFECTS
        ),
        _switch("no_flash_limit", default=False, advanced=True),
    ]


def latency_entries(plans: Iterable[DriverPlan]) -> list[ConfigEntry]:
    """
    Return a setting for the delay of each driver.

    :param plans: The drivers of the zone.
    """
    return [
        ConfigEntry(
            key=latency_key(plan),
            type=ConfigEntryType.INTEGER,
            default_value=plan.kind.default_latency_ms,
            range=(0, _MAX_LATENCY_MS),
            immediate_apply=True,
            translation_key="latency",
            translation_params=[plan.title],
            category="settings",
        )
        for plan in plans
    ]


def latency_key(plan: DriverPlan) -> str:
    """
    Return the key of the setting for the delay of a driver.

    :param plan: The driver.
    """
    return f"latency_{plan.key}"


def read_latency_us(config: ProviderConfig, plan: DriverPlan) -> int:
    """
    Return the delay of a driver.

    :param config: The settings of the zone.
    :param plan: The driver.
    """
    value = config.get_value(latency_key(plan))
    latency_ms = plan.kind.default_latency_ms if value is None else int(float(str(value)))
    return max(0, min(_MAX_LATENCY_MS, latency_ms)) * 1000


def read_options(config: ProviderConfig) -> ZoneOptions:
    """
    Return how a zone looks.

    :param config: The settings of the zone.
    """
    values = {entry.key: _stored(config, entry) for entry in look_entries()}
    awesome = values[_AWESOME]
    show = ShowSettings(
        style=values["party_style"],
        intensity=values["party_intensity"],
        white_amount=values["party_white_amount"],
        strobes=values["party_strobes"],
        blackouts=values["party_blackouts"],
        colors=values["party_colors"],
        effects={effect: values[_effect_key(effect)] for effect in PARTY_EFFECTS},
        handoff=values["party_handoff"],
        awesome=awesome,
        flash_limit=not values["no_flash_limit"],
        white_flashes=not values[_NO_WHITE_FLASHES],
    )
    # awesome mode overrides everything but the style, the vivid colors, the white flashes
    # and the flash limit
    return ZoneOptions(
        effect=_PARTY_AUTO if awesome else values[_EFFECT],
        party=PartySettings(
            light_range="bright" if awesome else values["party_light_range"],
            full_white=awesome or values["party_full_white"],
            vivid_colors=values["party_vivid_colors"],
            color_hop=awesome or values["party_color_hop"],
            show=show,
        ),
        brightness=1.0 if awesome else max(0, min(100, values[_BRIGHTNESS])) / 100,
        chosen=_chosen(values),
    )


def _chosen(values: Mapping[str, Any]) -> dict[str, Any]:
    """Return the settings under the names that are published; only add to them."""
    effect_keys = {_effect_key(effect) for effect in PARTY_EFFECTS}
    return {
        **{
            key.removeprefix("party_"): value
            for key, value in values.items()
            if key not in effect_keys and key not in {"no_flash_limit", _NO_WHITE_FLASHES}
        },
        "effects": {effect: values[_effect_key(effect)] for effect in PARTY_EFFECTS},
        "flash_limit": not values["no_flash_limit"],
        "white_flashes": not values[_NO_WHITE_FLASHES],
    }


def _effect_key(effect: str) -> str:
    """Return the key of the setting for an effect of Party Auto."""
    return f"party_effect_{effect}"


def _stored(config: ProviderConfig, entry: ConfigEntry) -> Any:
    """Return the value of a setting, or its default when it is missing or no longer offered."""
    value = config.get_value(entry.key)
    if value is None or (entry.options and value not in {option.value for option in entry.options}):
        return entry.default_value
    return value


def _choice(
    key: str,
    values: Sequence[str],
    default: str,
    *,
    always: bool = False,
    advanced: bool = False,
) -> ConfigEntry:
    """Return a setting of Party Auto with a few values; `always` offers it in every mode."""
    return ConfigEntry(
        key=key,
        type=ConfigEntryType.STRING,
        default_value=default,
        options=[ConfigValueOption(value) for value in values],
        depends_on=None if always else _EFFECT,
        depends_on_value=None if always else _PARTY_AUTO,
        category="settings",
        advanced=advanced,
    )


def _switch(key: str, *, default: bool, party: bool = False, advanced: bool = False) -> ConfigEntry:
    """Return a switch; `party` offers it only with Party Auto."""
    return ConfigEntry(
        key=key,
        type=ConfigEntryType.BOOLEAN,
        default_value=default,
        depends_on=_EFFECT if party else None,
        depends_on_value=_PARTY_AUTO if party else None,
        category="settings",
        advanced=advanced,
    )
