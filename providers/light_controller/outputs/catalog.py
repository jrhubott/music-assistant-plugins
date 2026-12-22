"""The kinds of output by name, and the outputs of a zone as they are stored."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from typing import Any, Final

from ..engine.outputs import Driver
from .base import DriverContext, Output, OutputKind
from .e131 import E131Kind
from .e131_music import E131MusicKind
from .home_assistant import HomeAssistantKind
from .hue_bridge import HueBridgeKind
from .hue_zigbee import HueZigbeeKind
from .mqtt import MqttKind

LOGGER = logging.getLogger(__name__)

OUTPUT_KINDS: Final[dict[str, OutputKind[Any]]] = {
    kind.name: kind
    for kind in (
        HueBridgeKind(),
        HueZigbeeKind(),
        E131Kind(),
        E131MusicKind(),
        HomeAssistantKind(),
        MqttKind(),
    )
}


@dataclass(frozen=True, slots=True)
class DriverPlan:
    """
    A driver that a zone needs.

    :param outputs: The outputs that share it, at least one and all of one kind.
    """

    outputs: tuple[Output[Any], ...]

    @property
    def key(self) -> str:
        """Return what identifies the driver, the same after a restart."""
        return self.outputs[0].output_id

    @property
    def title(self) -> str:
        """Return the names of its outputs."""
        return ", ".join(output.settings.title for output in self.outputs)

    @property
    def kind(self) -> OutputKind[Any]:
        """Return the kind of its outputs."""
        return self.outputs[0].kind

    async def create(self, context: DriverContext) -> Driver:
        """
        Return the driver.

        :param context: The zone it is for.
        """
        return await self.kind.create_driver([output.settings for output in self.outputs], context)


def driver_plans(outputs: Iterable[Output[Any]]) -> list[DriverPlan]:
    """
    Return the drivers for a zone, in the order of its outputs.

    :param outputs: The outputs of the zone.
    """
    groups: dict[object, list[Output[Any]]] = {}
    for output in outputs:
        groups.setdefault((output.kind.name, output.kind.driver_key(output)), []).append(output)
    return [DriverPlan(tuple(group)) for group in groups.values()]


async def clean_up(outputs: Iterable[Output[Any]], context: DriverContext) -> None:
    """
    Clean up after outputs that the user took away; never raises.

    :param outputs: The outputs that are gone.
    :param context: The zone they were for.
    """
    for output in outputs:
        try:
            await output.kind.removed(output.settings, context)
        except Exception as err:  # noqa: BLE001 - what is left behind does no harm
            LOGGER.warning("Could not clean up after '%s': %s", output.settings.title, err)


def dump_outputs(outputs: Sequence[Output[Any]]) -> str:
    """
    Return outputs as text; it holds keys of devices, so it must be stored encrypted.

    :param outputs: The outputs of a zone.
    """
    return json.dumps(
        [
            {
                "id": output.output_id,
                "kind": output.kind.name,
                "settings": asdict(output.settings),
            }
            for output in outputs
        ]
    )


def load_outputs(text: str) -> list[Output[Any]]:
    """
    Return the outputs in a text of `dump_outputs`.

    :param text: The text, empty for no outputs.
    """
    outputs = []
    for entry in json.loads(text or "[]"):
        kind = OUTPUT_KINDS[entry["kind"]]
        outputs.append(Output(entry["id"], kind, kind.load(entry["settings"])))
    return outputs
