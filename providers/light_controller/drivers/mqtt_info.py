"""What plays, what the user set and what Party Auto found, as one MQTT message per zone."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from ..engine.audio import MusicState
from ..engine.audio.events import TrackInfo
from ..engine.audio.song import SongMap
from ..engine.audio.state import SongState, TrackState
from ..engine.effects import AutoReport, ShowReport
from ..engine.outputs import DriverCapabilities, MusicDriver
from .retained import Publish, RetainedTopic

_MAX_RATE_HZ: Final[float] = 2.0


class MqttInfoDriver(MusicDriver):
    """Keeps a topic up to date. The README lists its fields: only add to them."""

    def __init__(self, zone_name: str, topic: str, publish: Publish) -> None:
        """
        Initialize the driver.

        :param zone_name: The name of the zone.
        :param topic: Where to publish.
        :param publish: Publishes a message, raising when it does not get through.
        """
        super().__init__(DriverCapabilities(_MAX_RATE_HZ))
        self._zone_name = zone_name
        self._name = topic
        self._topic = RetainedTopic(topic, publish)
        self._settings: Mapping[str, Any] = {}
        # the start of the track on the clock of the audio source, and in UTC
        self._started: tuple[int, str] | None = None

    @property
    def name(self) -> str:
        """Return the topic."""
        return self._name

    @property
    def is_ready(self) -> bool:
        """Return whether changes get through."""
        return self._topic.is_open

    async def start(self) -> None:
        """Start publishing."""
        if not self.is_ready:
            self._topic.open()

    def publish(self, music: MusicState) -> None:
        """Take in the music, to be published when something changed."""
        if not self.is_ready:
            return
        track, song, show = music.part(TrackState), music.song, music.part(ShowReport)
        self._settings = show.settings
        # outside its own time the map can still be that of the song before
        song_map = song.map if song.known else None
        info = None
        if track.info is not None:
            info = {**_track(track.info), "started_at": self._started_at(music, track.start_us)}
        self._topic.update(
            self._message(
                playing=True,
                song=info,
                next_song=None if track.next_info is None else _track(track.next_info),
                auto=None if show.auto is None else _auto(show.auto, song_map),
                now=_now(show, song, song_map),
            )
        )

    async def close(self) -> None:
        """Tell that nothing plays and stop publishing."""
        self._started = None
        await self._topic.close(self._message(playing=False))

    def _message(
        self,
        *,
        playing: bool,
        song: Mapping[str, Any] | None = None,
        next_song: Mapping[str, Any] | None = None,
        auto: Mapping[str, Any] | None = None,
        now: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Return the message, always with the same fields."""
        return {
            "zone": self._zone_name,
            "playing": playing,
            "song": song,
            "next_song": next_song,
            "settings": self._settings,
            "auto": auto,
            "now": now,
        }

    def _started_at(self, music: MusicState, start_us: int | None) -> str | None:
        """Return when the track started, worked out once so that it does not jitter."""
        if start_us is None:
            return None
        if self._started is None or self._started[0] != start_us:
            ago_us = music.timestamp_us - self.capabilities.latency_us - start_us
            started = datetime.now(UTC) - timedelta(microseconds=ago_us)
            self._started = start_us, started.strftime("%Y-%m-%dT%H:%M:%SZ")
        return self._started[1]


def _track(info: TrackInfo) -> dict[str, Any]:
    """Return what a track is."""
    return {
        "title": info.title,
        "artists": list(info.artists),
        "album": info.album or None,
        "duration": info.duration_s,
        "genres": list(info.genres),
    }


def _auto(auto: AutoReport, song: SongMap | None) -> dict[str, Any]:
    """Return what Party Auto runs, and what it knows about the song."""
    decided = {
        "style": auto.style,
        "chosen_by": auto.chosen_by,
        "effects": list(auto.effects),
        "white_amount": auto.white_amount,
        "strobes": auto.strobes,
        "blackout_beats": auto.blackout_beats,
        "colors": auto.colors,
        "analyzed": song is not None,
    }
    if song is None:
        return decided
    facts = song.facts
    return {
        **decided,
        "score": round(song.score, 2),
        "reasons": {name: round(score, 2) for name, score in facts.reasons.items()},
        "tempo": _rounded(facts.bpm),
        "loudness": _rounded(facts.loudness),
        "energy": _rounded(facts.energy),
        "danceability": _rounded(facts.danceability, 2),
        "sections": [
            {"kind": part.kind, "from": round(part.start_s, 1), "to": round(part.end_s, 1)}
            for part in song.sections
        ],
        "drops": [
            {"at": round(drop.at_s, 1), "impact": round(drop.impact, 2)} for drop in song.drops
        ],
    }


def _now(show: ShowReport, song: SongState, song_map: SongMap | None) -> dict[str, Any]:
    """Return what goes on at the moment."""
    drop = song_map.next_drop(song.position_s) if song_map else None
    return {
        "show": show.name,
        "look": show.look or None,
        "phase": show.auto.phase if show.auto else None,
        "section": song.section or None,
        "vocals": song.vocals,
        "building": song.building,
        "next_drop_at": None if drop is None else round(drop.at_s, 1),
    }


def _rounded(value: float | None, digits: int = 1) -> float | None:
    """Return a measurement without its noise."""
    return None if value is None else round(value, digits)
