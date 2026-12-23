"""What plays and what the lights make of it, on an MQTT topic."""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Final

from music_assistant_models.config_entries import ConfigEntry
from music_assistant_models.enums import ConfigEntryType

from ..adapters.mqtt import HassMqtt
from ..drivers.mqtt_info import MqttInfoDriver
from .base import DriverContext, Output, OutputError, OutputKind
from .forms import FieldError

if TYPE_CHECKING:
    from music_assistant.mass import MusicAssistant
    from music_assistant.models.setup_flow import SetupSession

_MAX_TOPIC_LENGTH: Final[int] = 200


@dataclass(frozen=True, slots=True)
class MqttSettings:
    """
    The topic.

    :param topic: Where to publish.
    """

    topic: str

    @property
    def title(self) -> str:
        """Return the topic."""
        return self.topic


class MqttKind(OutputKind[MqttSettings]):
    """The MQTT broker of Home Assistant."""

    name: ClassVar[str] = "mqtt"

    def load(self, data: Mapping[str, Any]) -> MqttSettings:
        """Return stored settings."""
        return MqttSettings(**data)

    async def is_available(self, mass: MusicAssistant) -> bool:
        """Return whether messages can be published."""
        return await HassMqtt(mass).is_available()

    async def configure(
        self,
        session: SetupSession,
        current: MqttSettings | None,
        others: Sequence[MqttSettings],
        known: Sequence[MqttSettings],
        zone_name: str,
    ) -> MqttSettings:
        """Ask for the topic until it can be used."""
        if others:
            raise OutputError("mqtt_in_use")
        taken = {settings.topic for settings in known if settings != current}
        topic = current.topic if current else _default_topic(zone_name)
        errors: dict[str, str] = {}
        while True:
            values = await session.form(
                [ConfigEntry(key="topic", type=ConfigEntryType.STRING, value=topic)],
                step_id="mqtt",
                errors=errors,
            )
            topic = str(values["topic"]).strip()
            try:
                _check(topic, taken)
            except FieldError as err:
                errors = {err.field: str(err)}
            else:
                return MqttSettings(topic)

    async def create_driver(
        self, outputs: Sequence[Output[MqttSettings]], context: DriverContext
    ) -> MqttInfoDriver:
        """Return a driver."""
        [mqtt] = [output.settings for output in outputs]
        return MqttInfoDriver(context.zone_name, mqtt.topic, HassMqtt(context.mass).publish)

    def leaves_behind(self, before: MqttSettings, after: MqttSettings) -> bool:
        """Return whether the topic changed, because the broker keeps the old one."""
        return before.topic != after.topic

    async def removed(self, settings: MqttSettings, context: DriverContext) -> None:
        """Remove the message that the broker keeps."""
        await HassMqtt(context.mass).publish(settings.topic, "")


def _default_topic(zone_name: str) -> str:
    """Return a topic for a zone."""
    return f"light_controller/{re.sub(r'\W+', '_', zone_name.lower()).strip('_') or 'zone'}/info"


def _check(topic: str, taken: Collection[str]) -> None:
    """
    Refuse a topic that can not be used.

    :param topic: The topic.
    :param taken: The topics of other outputs.
    :raises FieldError: With what is wrong.
    """
    if not topic or len(topic) > _MAX_TOPIC_LENGTH or not topic.isprintable():
        raise FieldError("topic", f"The topic must have 1 to {_MAX_TOPIC_LENGTH} characters")
    if topic.startswith("$") or set(topic) & {"+", "#"}:
        raise FieldError("topic", "The topic can not contain + or #, or start with $")
    if topic in taken:
        raise FieldError("topic", "Another zone already uses this topic")
