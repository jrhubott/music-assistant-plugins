"""Hue lamps on ZHA."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Final, cast

from hue_entertainment import ZigguratError
from hue_entertainment.zigbee import read_segment_counts
from music_assistant_models.config_entries import ConfigEntry, ConfigValueOption
from music_assistant_models.enums import ConfigEntryType

from music_assistant.models.setup_flow import StepExpiredError

from ..adapters.zha import ZhaLamp, ZhaNetwork, ZhaUnavailableError
from ..drivers.hue_zigbee import HueLamp, HueZigbeeDriver
from .base import DriverContext, Output, OutputError, OutputKind

if TYPE_CHECKING:
    from music_assistant.mass import MusicAssistant
    from music_assistant.models.setup_flow import SetupSession

# Finding Ziggurat and asking every lamp for its parts.
_CHECK_TIMEOUT_S: Final[float] = 30.0
_MAX_ZONES: Final[int] = 3


@dataclass(frozen=True, slots=True)
class HueZigbeeSettings:
    """
    The lamps of a stream.

    :param name: Display name.
    :param lamps: The lamps, at least one.
    """

    name: str
    lamps: tuple[HueLamp, ...]

    @property
    def title(self) -> str:
        """Return the name."""
        return self.name


class HueZigbeeKind(OutputKind[HueZigbeeSettings]):
    """Hue lamps on ZHA, when that runs on Ziggurat."""

    name: ClassVar[str] = "hue_zigbee"
    default_latency_ms: ClassVar[int] = 20

    def load(self, data: Mapping[str, Any]) -> HueZigbeeSettings:
        """Return stored settings."""
        return HueZigbeeSettings(data["name"], tuple(HueLamp(**lamp) for lamp in data["lamps"]))

    async def is_available(self, mass: MusicAssistant) -> bool:
        """Return whether there is a network to stream over."""
        return await ZhaNetwork(mass).is_available()

    async def configure(
        self,
        session: SetupSession,
        current: HueZigbeeSettings | None,
        others: Sequence[HueZigbeeSettings],
        known: Sequence[HueZigbeeSettings],
        zone_name: str,
    ) -> HueZigbeeSettings:
        """Ask for the lamps and check them on the network."""
        if others:
            # the network takes one stream at a time
            raise OutputError("zigbee_in_use")
        network = ZhaNetwork(session.mass)
        try:
            lamps = await network.lamps()
        except Exception as err:
            raise OutputError("zha_unavailable") from err
        if not lamps:
            raise OutputError("no_zigbee_lamps")
        chosen = {lamp.ieee for lamp in current.lamps} if current else set()
        name = current.name if current else ""
        errors: dict[str, str] = {}
        while True:
            values = await session.form(
                _entries(name, lamps, chosen), step_id="hue_zigbee", errors=errors
            )
            chosen = set(cast("list[str]", values["lamps"] or []))
            name = str(values["name"] or "").strip()
            selected = [lamp for lamp in lamps if lamp.ieee in chosen]
            if not selected:
                errors = {"lamps": "required"}
                continue
            try:
                zones = await session.progress_until(
                    _read_zones(network, selected),
                    step_id="hue_zigbee_check",
                    text="checking",
                    expires_in=_CHECK_TIMEOUT_S,
                )
            except ZhaUnavailableError:
                errors = {"base": "zha_unavailable"}
            except ZigguratError, StepExpiredError, TimeoutError:
                errors = {"base": "ziggurat_unreachable"}
            else:
                return HueZigbeeSettings(
                    # without a name it is that of the rooms
                    name or " & ".join(dict.fromkeys(lamp.area or lamp.name for lamp in selected)),
                    tuple(HueLamp(lamp.ieee, lamp.name, zones[lamp.ieee]) for lamp in selected),
                )

    async def create_driver(
        self, outputs: Sequence[Output[HueZigbeeSettings]], context: DriverContext
    ) -> HueZigbeeDriver:
        """Return a driver, which looks the network up when it starts."""
        [output] = outputs
        stream = output.settings
        return HueZigbeeDriver(
            stream.name,
            stream.lamps,
            ZhaNetwork(context.mass).find,
            key_prefix=output.key_prefix,
        )


def _entries(name: str, lamps: Sequence[ZhaLamp], chosen: set[str]) -> list[ConfigEntry]:
    """Return the form for the lamps."""
    return [
        ConfigEntry(key="zigbee_note", type=ConfigEntryType.ALERT),
        ConfigEntry(
            key="name",
            type=ConfigEntryType.STRING,
            required=False,
            value=name or None,
            translation_key="zigbee_name",
        ),
        ConfigEntry(
            key="lamps",
            type=ConfigEntryType.STRING,
            multi_value=True,
            value=[lamp.ieee for lamp in lamps if lamp.ieee in chosen],
            options=[
                ConfigValueOption(
                    lamp.ieee, title=f"{lamp.area} · {lamp.name}" if lamp.area else lamp.name
                )
                for lamp in lamps
            ],
        ),
    ]


async def _read_zones(network: ZhaNetwork, lamps: Sequence[ZhaLamp]) -> dict[str, int]:
    """Return how many colors each lamp shows at once."""
    found = await network.find()
    nwks = {lamp.ieee: found.devices[lamp.ieee].nwk for lamp in lamps if lamp.ieee in found.devices}
    segments = await read_segment_counts(found.url, nwks.values())
    # a lamp that does not answer is taken for a plain one
    return {lamp.ieee: min(_MAX_ZONES, segments.get(nwks.get(lamp.ieee, -1), 1)) for lamp in lamps}
