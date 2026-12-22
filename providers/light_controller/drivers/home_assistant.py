"""The music as a device with sensors in Home Assistant, announced over MQTT."""

from __future__ import annotations

import json
from typing import Any, Final

from ..engine.audio import MusicState
from ..engine.audio.song import BREAKDOWN, CALM, GROOVE, PEAK, STYLES
from ..engine.color import Color
from ..engine.outputs import DriverCapabilities, MusicDriver
from .retained import Publish, RetainedTopic

# Every change of a sensor is stored by Home Assistant, so this is no place for beats.
_MAX_RATE_HZ: Final[float] = 2.0
# Smaller changes are not worth storing.
_LOUDNESS_STEP: Final[int] = 5
_TEMPO_STEP: Final[int] = 3
# Home Assistant accepts nothing else from a sensor with fixed options.
_NONE: Final[str] = "none"

_SENSORS: Final[dict[str, dict[str, Any]]] = {
    "playing": {"name": "Playing", "device_class": "running"},
    "loudness": {
        "name": "Loudness",
        "icon": "mdi:volume-high",
        "unit_of_measurement": "%",
        "state_class": "measurement",
    },
    "tempo": {
        "name": "Tempo",
        "icon": "mdi:metronome",
        "unit_of_measurement": "BPM",
        "state_class": "measurement",
    },
    "section": {
        "name": "Section",
        "icon": "mdi:waveform",
        "device_class": "enum",
        "options": [_NONE, BREAKDOWN, CALM, GROOVE, PEAK],
    },
    "style": {
        "name": "Style",
        "icon": "mdi:music",
        "device_class": "enum",
        "options": [_NONE, *STYLES],
    },
    "vocals": {"name": "Vocals", "icon": "mdi:microphone"},
    "building": {"name": "Build-up", "icon": "mdi:trending-up"},
    "primary_color": {"name": "Primary color", "icon": "mdi:palette"},
    "accent_color": {"name": "Accent color", "icon": "mdi:palette-outline"},
}
_SWITCHING: Final[frozenset[str]] = frozenset({"playing", "vocals", "building"})
_IDLE: Final[dict[str, Any]] = {
    "playing": "OFF",
    "loudness": 0,
    "tempo": None,
    "section": _NONE,
    "style": _NONE,
    "vocals": "OFF",
    "building": "OFF",
    "primary_color": _NONE,
    "accent_color": _NONE,
}


class HomeAssistantDriver(MusicDriver):
    """Publishes what changes slowly enough for automations."""

    def __init__(self, name: str, device_id: str, publish: Publish) -> None:
        """
        Initialize the driver.

        :param name: The name of the device.
        :param device_id: Identifies the device; keep it the same across restarts.
        :param publish: Publishes a message, raising when it does not get through.
        """
        super().__init__(DriverCapabilities(_MAX_RATE_HZ))
        self._name = name
        self._device_id = device_id
        self._publish = publish
        self._topic = RetainedTopic(_state_topic(device_id), publish)
        self._state = _IDLE

    @property
    def name(self) -> str:
        """Return the display name."""
        return self._name

    @property
    def is_ready(self) -> bool:
        """Return whether changes get through."""
        return self._topic.is_open

    async def start(self) -> None:
        """Announce the device and start publishing."""
        if self.is_ready:
            return
        await self._publish(_config_topic(self._device_id), self._announcement())
        self._state = _IDLE
        self._topic.open(_IDLE)

    def publish(self, music: MusicState) -> None:
        """Take in the music, to be published when it changed."""
        if self.is_ready:
            self._state = self._describe(music)
            self._topic.update(self._state)

    async def close(self) -> None:
        """Tell that nothing plays and stop publishing."""
        await self._topic.close(_IDLE)

    def _describe(self, music: MusicState) -> dict[str, Any]:
        """Return the values of all sensors."""
        song, colors = music.song, music.palette.colors
        tempo = None
        if music.beat.locked:
            tempo = _steady(self._state["tempo"], music.beat.bpm, _TEMPO_STEP)
        return {
            "playing": "ON",
            "loudness": _steady(self._state["loudness"], music.loudness.slow * 100, _LOUDNESS_STEP),
            "tempo": tempo,
            "section": song.section or _NONE,
            "style": song.style or _NONE,
            "vocals": _on_off(song.vocals),
            "building": _on_off(song.building),
            "primary_color": _hex(colors.get("primary")),
            "accent_color": _hex(colors.get("accent")),
        }

    def _announcement(self) -> str:
        """Return the device and its sensors, as Home Assistant discovers them."""
        return json.dumps(
            {
                "device": {
                    "identifiers": [self._device_id],
                    "name": self._name,
                    "manufacturer": "Music Assistant",
                    "model": "Light Controller",
                },
                "origin": {"name": "Light Controller"},
                "components": {
                    key: {
                        "platform": "binary_sensor" if key in _SWITCHING else "sensor",
                        "unique_id": f"{self._device_id}_{key}",
                        "state_topic": _state_topic(self._device_id),
                        "value_template": f"{{{{ value_json.{key} }}}}",
                        **sensor,
                    }
                    for key, sensor in _SENSORS.items()
                },
            }
        )


async def remove_device(device_id: str, publish: Publish) -> None:
    """
    Take a device out of Home Assistant.

    :param device_id: The device.
    :param publish: Publishes a message.
    """
    await publish(_config_topic(device_id), "")
    await publish(_state_topic(device_id), "")


def _config_topic(device_id: str) -> str:
    """Return where Home Assistant looks for new devices."""
    return f"homeassistant/device/{device_id}/config"


def _state_topic(device_id: str) -> str:
    """Return where the values of a device go."""
    return f"light_controller/{device_id}/state"


def _steady(before: int | None, value: float, step: int) -> int:
    """Return the value from before unless the new one is at least a step away."""
    return before if before is not None and abs(value - before) < step else round(value)


def _on_off(value: bool) -> str:  # noqa: FBT001 - the value itself
    """Return the state of a binary sensor."""
    return "ON" if value else "OFF"


def _hex(color: Color | None) -> str:
    """Return a color as in "#ff8000"."""
    if color is None:
        return _NONE
    parts = (round(part * 255) for part in (color.red, color.green, color.blue))
    return "#" + "".join(f"{part:02x}" for part in parts)
