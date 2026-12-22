"""The audio source for music that Music Assistant plays, through Sendspin."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator
from typing import TYPE_CHECKING, Final, cast

from aiosendspin.models.color import ColorStatePayload
from aiosendspin.models.core import ClientHelloPayload, DeviceInfo
from aiosendspin.models.visualizer import (
    ClientHelloVisualizerSupport,
    VisualizerSpectrum,
    VisualizerStatePayload,
)
from music_assistant_models.enums import PlayerType

from music_assistant.providers.sendspin.bridge_role import (
    COLOR_BRIDGE_ROLE_ID,
    VISUALIZER_BRIDGE_ROLE_ID,
    BridgeColorRole,
    BridgeVisualizerRole,
)

from ..engine.audio.events import (
    BeatEvent,
    DominantFrequencyEvent,
    FeatureEvent,
    LoudnessEvent,
    OnsetEvent,
    PaletteEvent,
    SongEvent,
    SpectrumEvent,
)
from ..engine.audio.source import AudioSource, FeatureSink, SourceUnavailableError
from ..engine.audio.stages import mel_band_centers
from .colors import colors_of

if TYPE_CHECKING:
    from aiosendspin.models.core import ServerStatePayload
    from aiosendspin.models.visualizer import BeatTiming
    from aiosendspin.server import ExternalStreamStartRequest, SendspinClient, SendspinServer
    from aiosendspin.server.roles.visualizer.features import ExtractedFrame

    from music_assistant.mass import MusicAssistant
    from music_assistant.providers.sendspin.provider import SendspinProvider

    from .songs import SongLookup
    from .tracks import TrackFollower

LOGGER = logging.getLogger(__name__)

_BANDS: Final[int] = 17
_LOW_HZ: Final[int] = 20
_HIGH_HZ: Final[int] = 20_000
# The center of each band in a `SpectrumEvent` of this source.
BAND_CENTERS_HZ: Final[tuple[float, ...]] = mel_band_centers(_BANDS, _LOW_HZ, _HIGH_HZ)

_FEATURE_RATE_HZ: Final[int] = 20
_BUFFER_BYTES: Final[int] = 2048
_UINT16_MAX: Final[float] = 65535.0
_UINT8_MAX: Final[float] = 255.0


class SendspinSource(AudioSource):
    """Joins Sendspin as a light player and reports the music its group plays."""

    def __init__(
        self,
        mass: MusicAssistant,
        client_id: str,
        name: str,
        *,
        songs: SongLookup | None = None,
        tracks: TrackFollower | None = None,
    ) -> None:
        """
        Initialize the source; nothing is registered until it is started.

        :param mass: The Music Assistant server.
        :param client_id: Stable Sendspin client id of the light player.
        :param name: Display name of the light player.
        :param songs: Finds the analysis of whole songs; without it only live features are
            reported.
        :param tracks: Tells which track plays and which one follows, for colors that change
            with a crossfade.
        """
        self._mass = mass
        self._client_id = client_id
        self._name = name
        self._songs = songs
        self._tracks = tracks
        self._server: SendspinServer | None = None
        self._client: SendspinClient | None = None
        self._sink: FeatureSink | None = None
        self._song_task: asyncio.Task[None] | None = None
        self._tracks_task: asyncio.Task[None] | None = None

    def now_us(self) -> int:
        """
        Return the current time of the Sendspin server clock.

        :raises SourceUnavailableError: When the source is not started.
        """
        if self._server is None:
            raise SourceUnavailableError("The Sendspin source is not started")
        return self._server.clock.now_us()

    async def start(self, sink: FeatureSink) -> None:
        """Register the light player."""
        await self.stop()
        sendspin = cast("SendspinProvider | None", self._mass.get_provider("sendspin"))
        if sendspin is None:
            raise SourceUnavailableError("The Sendspin provider is not available")
        self._sink = sink
        self._server = sendspin.server_api
        sendspin.register_bridge_player_type(self._client_id, PlayerType.LIGHT)
        self._client = self._server.register_external_player(
            ClientHelloPayload(
                client_id=self._client_id,
                name=self._name,
                version=1,
                supported_roles=[VISUALIZER_BRIDGE_ROLE_ID, COLOR_BRIDGE_ROLE_ID],
                device_info=DeviceInfo(manufacturer="Light Controller", product_name="Light zone"),
                visualizer_support=ClientHelloVisualizerSupport(buffer_capacity=_BUFFER_BYTES),
            ),
            on_stream_start=self._on_dialed,
        )
        self._connect_roles(self._client)

    async def stop(self) -> None:
        """Remove the light player."""
        self._cancel_song()
        self._stop_following()
        self._sink = None
        client, self._client = self._client, None
        server, self._server = self._server, None
        if client is not None and server is not None:
            await server.remove_client(client.client_id)

    def _connect_roles(self, client: SendspinClient) -> None:
        """Subscribe to the features and colors of the group the client is in."""
        visualizer = cast("BridgeVisualizerRole", client.roles_by_family("visualizer")[0])
        visualizer.set_callbacks(
            on_frame=self._on_frame,
            on_beats=self._on_beats,
            on_beats_clear=self._on_beats_clear,
            on_stream_start=self._on_stream_start,
            on_stream_clear=self._on_stream_clear,
            on_stream_end=self._on_stream_end,
        )
        visualizer.setup_visualizer(
            VisualizerStatePayload(
                types=["loudness", "f_peak", "spectrum", "peak", "beat"],
                rate_max=_FEATURE_RATE_HZ,
                spectrum=VisualizerSpectrum(
                    n_disp_bins=_BANDS, scale="mel", f_min=_LOW_HZ, f_max=_HIGH_HZ
                ),
            )
        )
        color = cast("BridgeColorRole", client.roles_by_family("color")[0])
        color.set_callbacks(on_color=self._on_color)
        client.attach_preinitialized_roles()

    def _on_dialed(self, request: ExternalStreamStartRequest) -> None:
        """Do nothing when playback calls the client: it is always connected."""

    def _on_stream_start(self) -> None:
        """Report the start of playback."""
        if self._sink is not None:
            self._sink.on_started()
            self._follow_tracks(self._sink)

    def _on_stream_end(self) -> None:
        """Report the end of playback."""
        self._stop_following()
        if self._sink is not None:
            self._sink.on_ended()

    def _on_stream_clear(self) -> None:
        """Report a seek."""
        self._cancel_song()
        if self._sink is not None:
            self._sink.on_cleared()
            self._follow_tracks(self._sink)

    def _on_frame(self, frame: ExtractedFrame) -> None:
        """Report the features of a moment."""
        if self._sink is not None:
            for event in events_of(frame):
                self._sink.on_event(event)

    def _on_beats(self, beats: list[BeatTiming]) -> None:
        """Report scheduled beats and look up the song they belong to."""
        if self._sink is None:
            return
        events = [BeatEvent(beat.timestamp_us, beat.is_downbeat) for beat in beats]
        for event in events:
            self._sink.on_event(event)
        if self._songs is not None:
            self._cancel_song()
            self._song_task = asyncio.create_task(self._report_song(self._songs, events))

    def _on_beats_clear(self) -> None:
        """Report that the beats, and with them the place in the song, are no longer true."""
        self._cancel_song()
        if self._sink is not None:
            self._sink.on_cleared(BeatEvent)
            self._sink.on_cleared(SongEvent)

    def _on_color(self, payload: ServerStatePayload) -> None:
        """Report new cover colors."""
        if self._sink is not None and isinstance(payload.color, ColorStatePayload):
            self._sink.on_event(palette_of(payload.color))

    async def _report_song(self, songs: SongLookup, beats: list[BeatEvent]) -> None:
        """Look up the song and report it; the lights do without when that fails."""
        try:
            event = await songs.find(beats)
        except Exception:
            LOGGER.exception("Could not look up the song for '%s'", self._name)
            return
        if event is not None and self._sink is not None:
            self._sink.on_event(event)

    def _follow_tracks(self, sink: FeatureSink) -> None:
        """Start following the tracks, reporting them anew."""
        self._stop_following()
        if self._tracks is not None and self._client is not None:
            self._tracks_task = asyncio.create_task(
                self._tracks.run(self._client, self.now_us, sink.on_event)
            )

    def _stop_following(self) -> None:
        """Stop following the tracks."""
        if self._tracks_task is not None:
            self._tracks_task.cancel()
            self._tracks_task = None

    def _cancel_song(self) -> None:
        """Stop looking up a song."""
        if self._song_task is not None:
            self._song_task.cancel()
            self._song_task = None


def events_of(frame: ExtractedFrame) -> Iterator[FeatureEvent]:
    """
    Yield the events in a Sendspin feature frame.

    :param frame: The frame; it holds only some of the features.
    """
    at_us = frame.timestamp_us
    if frame.loudness is not None:
        yield LoudnessEvent(at_us, frame.loudness / _UINT16_MAX)
    if frame.f_peak_freq is not None and frame.f_peak_amp is not None:
        yield DominantFrequencyEvent(
            at_us, float(frame.f_peak_freq), frame.f_peak_amp / _UINT16_MAX
        )
    if frame.spectrum is not None:
        yield SpectrumEvent(at_us, tuple((frame.spectrum / _UINT16_MAX).tolist()))
    if frame.peak is not None:
        yield OnsetEvent(at_us, frame.peak / _UINT8_MAX)


def palette_of(colors: ColorStatePayload) -> PaletteEvent:
    """
    Return the event for a Sendspin palette.

    :param colors: The palette; colors it does not hold are None.
    """
    return PaletteEvent(colors.timestamp, colors_of(colors))
