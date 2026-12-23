"""
House DJ Plugin Provider for Music Assistant.

State changes are announced to connected clients as PROVIDER_EVENT events with
``object_id`` set to this provider's instance_id (``house_dj``; the plugin is single
instance). Every payload is a refetch hint without state::

    {"event": "hosts_updated"}      -> refetch house_dj/hosts/list
    {"event": "stations_updated"}   -> refetch house_dj/stations/list
    {"event": "sections_updated"}   -> refetch house_dj/sections/list
    {"event": "queue_dj_updated"}   -> refetch house_dj/queue_dj/status

The status endpoints apply the caller's player access, which is why the events themselves
carry nothing.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any

from music_assistant_models.auth import Scope
from music_assistant_models.config_entries import ConfigActionResult
from music_assistant_models.enums import EventType
from music_assistant_models.errors import (
    InvalidDataError,
    MediaNotFoundError,
    SetupFailedError,
)

from music_assistant.helpers.plugin_engines import (
    EngineKind,
    EngineSetting,
    get_tts_engines,
    resolve_ai_engine_setting,
    resolve_tts_engine_setting,
)
from music_assistant.models.plugin import PluginProvider

from .compat import queue_id_for
from .constants import (
    ACTION_PLAY_SHOW,
    CONF_AI_ENGINE,
    CONF_TTS_ENGINE,
    COVER_IMAGE,
    ENGINE_DISCOVERY_TIMEOUT,
    ENGINE_RECHECK_GRACE,
    ENGINE_RETRY_DELAY,
    SUPPORTED_FEATURES,
    TRANSLATION_OWNER,
)
from .helpers import slugify
from .hosts import HouseDJHostsMixin
from .media import HouseDJMediaMixin
from .migration import (
    CONF_TAKEN_OVER,
    copy_files,
    copy_settings,
    find_ai_radio,
    is_ai_radio_on,
    is_taken_over,
    move_shows,
    remove_old_breaks,
    switch_off_ai_radio,
)
from .models import DJQueueState
from .preview import HouseDJPreviewMixin
from .queue_dj import HouseDJQueueDJMixin
from .rendering import HouseDJRenderMixin
from .runtime import HouseDJRuntimeMixin
from .storage import HouseDJStorageMixin
from .web import serve_page

if TYPE_CHECKING:
    from aiohttp import web
    from music_assistant_models.config_entries import ConfigEntry, ProviderConfig
    from music_assistant_models.event import MassEvent
    from music_assistant_models.provider import ProviderManifest

    from music_assistant.mass import MusicAssistant
    from music_assistant.models import ProviderInstanceType


async def setup(
    mass: MusicAssistant, manifest: ProviderManifest, config: ProviderConfig
) -> ProviderInstanceType:
    """Initialize provider(instance) with given configuration."""
    # the server reads the stored settings again once the plugin exists
    copy_settings(mass, config.instance_id)
    return HouseDJProvider(mass, manifest, config, SUPPORTED_FEATURES)


class HouseDJProvider(
    HouseDJRuntimeMixin,
    HouseDJRenderMixin,
    HouseDJHostsMixin,
    HouseDJPreviewMixin,
    HouseDJQueueDJMixin,
    HouseDJStorageMixin,
    HouseDJMediaMixin,
    PluginProvider,
):
    """Implementation of the House DJ plugin provider."""

    engine_settings = (
        EngineSetting(EngineKind.TEXT, CONF_AI_ENGINE, in_setup_data=True),
        EngineSetting(EngineKind.SPEECH, CONF_TTS_ENGINE, in_setup_data=True),
    )

    def __init__(
        self,
        mass: MusicAssistant,
        manifest: ProviderManifest,
        config: ProviderConfig,
        supported_features: set[Any],
    ) -> None:
        """Initialize the House DJ provider."""
        super().__init__(mass, manifest, config, supported_features)
        self._station_lock = asyncio.Lock()
        self._unregister_handles: list[Callable[[], None]] = []
        self._unloading = False
        self._engine_recheck_task: asyncio.Task[None] | None = None
        self._stations: dict[str, dict[str, Any]] = {}
        self._sections: dict[str, dict[str, Any]] = {}
        self._hosts: dict[str, dict[str, Any]] = {}
        self._dj_queues: dict[str, DJQueueState] = {}
        self._dj_lock = asyncio.Lock()
        # queue_id -> station_id for a show DJ armed this play: keeps a manual disable mid-show
        # final and, on detach, lets a replay of the ended queue re-arm cleanly
        self._armed_show_queues: dict[str, str] = {}
        self._show_library_ids: dict[str, str] = {}
        self._storage_dir = Path(self.mass.storage_path) / "house_dj" / self.instance_id
        self._stations_file = self._storage_dir / "stations.json"
        self._sections_file = self._storage_dir / "sections.json"
        self._hosts_file = self._storage_dir / "hosts.json"
        self._dj_file = self._storage_dir / "queue_dj.json"

    async def get_config_entries(self) -> tuple[ConfigEntry, ...]:
        """Return Config entries to configure this provider."""
        from .config import get_config_entries as build_config_entries  # noqa: PLC0415

        return await build_config_entries(self.mass, self.instance_id)

    async def handle_async_init(self) -> None:
        """Handle async initialization of the provider."""
        await asyncio.to_thread(self._storage_dir.mkdir, parents=True, exist_ok=True)
        taken_over = is_taken_over(self.mass, self.instance_id)
        if not taken_over and (old := find_ai_radio(self.mass)):
            copied = await asyncio.to_thread(
                copy_files, self.mass.storage_path, old, self._storage_dir
            )
            self.logger.info("Copied from AI Radio: %s", ", ".join(copied) or "nothing")
        await self._load_sections()
        await self._load_hosts()
        await self._load_stations()
        # after loading, so a v2 stations file has had its chance to migrate its own hosts
        await self._seed_preset_hosts()
        await self._refresh_preset_hosts()
        await self._load_queue_dj()
        await self._wait_for_engines()
        if taken_over:
            await self._sync_show_library_items()
        self.logger.info(
            "House DJ initialized for instance '%s' with %d stations, %d hosts and %d sections",
            self.instance_id,
            len(self._stations),
            len(self._hosts),
            len(self._sections),
        )

    @property
    def commands(self) -> dict[str, tuple[Callable[..., Any], Scope]]:
        """
        Return the API commands, each with the scope it requires.

        Playing a show takes what playing anything takes, and the shows are part of what everyone
        browses; creating and editing them configures the plugin.
        """
        browse = Scope.LIBRARY_READ
        control = Scope.QUEUES_CONTROL
        read = Scope.CONFIG_PROVIDERS_READ
        write = Scope.CONFIG_PROVIDERS_WRITE
        return {
            "house_dj/stations/list": (self.list_stations, browse),
            "house_dj/stations/get": (self.get_station, browse),
            "house_dj/stations/save": (self.save_station, write),
            "house_dj/stations/delete": (self.delete_station, write),
            "house_dj/stations/validate": (self.validate_station, read),
            "house_dj/stations/template": (self.station_template, read),
            "house_dj/sections/list": (self.list_sections, browse),
            "house_dj/sections/get": (self.get_section, browse),
            "house_dj/sections/save": (self.save_section, write),
            "house_dj/sections/delete": (self.delete_section, write),
            "house_dj/sections/template": (self.section_template, read),
            "house_dj/hosts/list": (self.list_hosts, read),
            "house_dj/hosts/get": (self.get_host, read),
            "house_dj/hosts/save": (self.save_host, write),
            "house_dj/hosts/delete": (self.delete_host, write),
            "house_dj/hosts/template": (self.host_template, read),
            "house_dj/hosts/preview": (self.preview_host, write),
            "house_dj/hosts/presets/list": (self.list_host_presets, read),
            "house_dj/engines/tts/list": (self.list_tts_engines, read),
            # who may pick the DJ of a queue must also be able to read back which one it has
            "house_dj/queue_dj/set": (self.set_queue_dj, control),
            "house_dj/queue_dj/status": (self.get_queue_dj_status, control),
        }

    async def loaded_in_mass(self) -> None:
        """Call after the provider has been loaded."""
        await self._take_over()
        for command, (handler, required_scope) in self.commands.items():
            self._unregister_handles.append(
                self.mass.register_api_command(command, handler, required_scope=required_scope)
            )
        self._unregister_handles.append(
            self.mass.subscribe(self._on_providers_updated, EventType.PROVIDERS_UPDATED)
        )
        self._unregister_handles.append(
            self.mass.subscribe(
                self._on_dj_queue_event,
                (
                    EventType.QUEUE_ADDED,
                    EventType.QUEUE_ITEMS_UPDATED,
                    EventType.QUEUE_UPDATED,
                    EventType.PLAYER_REMOVED,
                ),
            )
        )
        self._unregister_handles.append(
            self.mass.subscribe(self._on_queue_added, EventType.QUEUE_ADDED)
        )
        # a queue that registered before this subscription sends no event that moves its DJ
        await self._move_queue_djs_to_queue_ids(tuple(self._dj_queues))
        # resume injection on the queues that were armed before this (re)start, without
        # waiting for a queue event that a paused or idle queue may never send
        for queue_id in list(self._dj_queues):
            self._schedule_replan(queue_id)
        self.logger.info(
            "House DJ API routes registered (%d handlers)",
            len(self.commands),
        )

    async def _take_over(self) -> None:
        """Take over from AI Radio at the first start, now that House DJ has loaded."""
        if is_taken_over(self.mass, self.instance_id):
            return
        if await switch_off_ai_radio(self.mass):
            self.logger.info("Took over from the AI Radio plugin and switched it off")
        # each step can run again, for a server that stops before the last one
        shows = {
            station_id: await self._show_library_item(station)
            for station_id, station in self._stations.items()
        }
        await move_shows(self.mass, shows)
        await self._sync_show_library_items()
        for queue in self.mass.player_queues.all():
            self._remove_old_breaks(queue.queue_id)
        self.mass.config.set_raw_provider_config_value(
            self.instance_id, CONF_TAKEN_OVER, value=True, immediate=True
        )

    def _on_queue_added(self, event: MassEvent) -> None:
        """Clean up a queue that was away when House DJ took over."""
        if event.object_id and not is_ai_radio_on(self.mass):
            self._remove_old_breaks(event.object_id)

    def _remove_old_breaks(self, queue_id: str) -> None:
        if removed := remove_old_breaks(self.mass, queue_id):
            self.logger.debug("Removed %d break(s) of AI Radio from %s", removed, queue_id)

    async def resolve_image(self, path: str) -> str | bytes | None:
        """
        Return the cover that comes with House DJ.

        :param path: The path of the image; House DJ has only one.
        """
        if path != COVER_IMAGE:
            return None
        return await asyncio.to_thread(Path(__file__).with_name(COVER_IMAGE).read_bytes)

    async def handle_page_request(self, request: web.Request, path: str) -> web.StreamResponse:
        """
        Serve the page where shows, hosts and DJs are set up.

        :param request: The request.
        :param path: The path below the address of the page.
        """
        return await serve_page(self, request, path)

    async def handle_menu_action(
        self, action_id: str, uri: str, player_id: str | None
    ) -> ConfigActionResult | None:
        """
        Play a playlist as a show, which is created the first time.

        :param action_id: The menu action.
        :param uri: The playlist.
        :param player_id: The player to play on.
        """
        if action_id != ACTION_PLAY_SHOW or player_id is None:
            return await super().handle_menu_action(action_id, uri, player_id)
        playlist = await self.mass.music.get_item_by_uri(uri)
        station = next(
            (
                station
                for station in self._stations.values()
                if station["source_playlist_id"] == playlist.item_id
                and station["source_playlist_provider"] == playlist.provider
            ),
            None,
        )
        if station is None:
            station = await self._create_show(playlist.item_id, playlist.provider, playlist.name)
        await self.play_show(station["id"], player_id)
        return ConfigActionResult(
            message=f"Playing {station['name']}",
            translation_key="playing_show",
            translation_args=[station["name"]],
        )

    async def _create_show(self, item_id: str, provider: str, name: str) -> dict[str, Any]:
        """Create a show for a playlist, with the first host."""
        hosts = await self.list_hosts()
        if not hosts:
            raise InvalidDataError(
                "Create a host on the House DJ page first",
                translation_key="house_dj_no_host",
                translation_owner=TRANSLATION_OWNER,
            )
        show_id = base = slugify(name)
        number = 1
        while show_id in self._stations:
            number += 1
            show_id = f"{base}_{number}"
        return await self.save_station(
            {
                "id": show_id,
                "name": f"{hosts[0]['name']} — {name}",
                "source_playlist_id": item_id,
                "source_playlist_provider": provider,
                "host_id": hosts[0]["id"],
            }
        )

    async def play_show(self, station_id: str, player_id: str) -> None:
        """
        Play a show.

        :param station_id: The show.
        :param player_id: The player to play it on.
        """
        if station_id not in self._stations:
            raise MediaNotFoundError(f"House DJ show {station_id} not found")
        await self.mass.player_queues.play_media(
            queue_id_for(self.mass, player_id), f"{self.instance_id}://radio/{station_id}"
        )

    async def stop_show(self, station_id: str) -> None:
        """
        Clear the queues that play a show, of the players the user may use.

        :param station_id: The show.
        """
        status = await self.get_queue_dj_status()
        for player_id, dj in status.items():
            if dj["station_id"] == station_id:
                self.mass.player_queues.clear(queue_id_for(self.mass, player_id))

    async def unload(self, is_removed: bool = False) -> None:
        """Handle close/cleanup of the provider."""
        self._unloading = True
        if self._engine_recheck_task and not self._engine_recheck_task.done():
            self._engine_recheck_task.cancel()
        for queue_id, state in self._dj_queues.items():
            if state.task and not state.task.done():
                state.task.cancel()
            self.mass.streams.set_boundary_mix_required(queue_id, self.instance_id, False)
        self._cancel_renders_ahead()
        for handle in self._unregister_handles:
            handle()
        self._unregister_handles.clear()
        if is_removed:
            # the config controller only sweeps music providers' library rows, so the show
            # rows this plugin mirrored into the library are removed here
            await self._remove_show_library_items()
        self.logger.info("House DJ unloaded (removed=%s)", is_removed)
        await super().unload(is_removed)

    async def list_stations(self) -> list[dict[str, Any]]:
        """Return all configured House DJ stations."""
        return sorted(
            (deepcopy(station) for station in self._stations.values()),
            key=lambda station: station["name"],
        )

    async def get_station(self, station_id: str) -> dict[str, Any]:
        """Return one station by id."""
        if station_id not in self._stations:
            raise KeyError(f"Unknown station id: {station_id}")
        return deepcopy(self._stations[station_id])

    async def save_station(self, station: dict[str, Any]) -> dict[str, Any]:
        """Create or update a station."""
        station_payload = deepcopy(station)
        async with self._station_lock:
            normalized = self._normalize_station(station_payload)
            self._stations[normalized["id"]] = normalized
            await self._write_stations()
            # under the lock, so a concurrent save or delete cannot interleave with the
            # reconcile and leave the library out of step with the stations
            await self._sync_show_library_items()
        self.logger.info("House DJ station saved: %s (%s)", normalized["id"], normalized["name"])
        return deepcopy(normalized)

    async def delete_station(self, station_id: str) -> None:
        """Delete a station."""
        async with self._station_lock:
            if station_id not in self._stations:
                raise KeyError(f"Unknown station id: {station_id}")
            self._stations.pop(station_id)
            await self._write_stations()
            await self._sync_show_library_items()
        self.logger.info("House DJ station deleted: %s", station_id)

    async def validate_station(self, station: dict[str, Any]) -> dict[str, Any]:
        """Validate station payload and return the normalized profile."""
        return self._normalize_station(deepcopy(station))

    async def station_template(self) -> dict[str, Any]:
        """Return a default station template."""
        return self._default_station_template()

    async def list_sections(self) -> list[dict[str, Any]]:
        """Return all shared section definitions."""
        return sorted(
            (deepcopy(section) for section in self._sections.values()),
            key=lambda section: section["id"].lower(),
        )

    async def get_section(self, section_id: str) -> dict[str, Any]:
        """Return one shared section by id."""
        if section_id not in self._sections:
            raise KeyError(f"Unknown section id: {section_id}")
        return deepcopy(self._sections[section_id])

    async def save_section(self, section: dict[str, Any]) -> dict[str, Any]:
        """Create or update a shared section."""
        async with self._station_lock:
            normalized = self._normalize_section(section)
            self._sections[normalized["id"]] = normalized
            await self._write_sections()
        self.logger.info("House DJ section saved: %s", normalized["id"])
        return deepcopy(normalized)

    async def delete_section(self, section_id: str) -> None:
        """Delete a shared section when no host uses it."""
        async with self._station_lock:
            if section_id not in self._sections:
                raise KeyError(f"Unknown section id: {section_id}")
            used_by = sorted(
                host["id"]
                for host in self._hosts.values()
                if section_id in host.get("section_ids", [])
            )
            if used_by:
                used_list = ", ".join(used_by)
                raise InvalidDataError(
                    f"Section '{section_id}' is used by hosts: {used_list}. "
                    "Remove it from those hosts first."
                )
            self._sections.pop(section_id)
            await self._write_sections()
        self.logger.info("House DJ section deleted: %s", section_id)

    async def section_template(self) -> dict[str, Any]:
        """Return default section template."""
        defaults = self._default_sections_template()
        return deepcopy(defaults[0])

    async def list_hosts(self) -> list[dict[str, Any]]:
        """Return all configured House DJ hosts."""
        return sorted(
            (deepcopy(host) for host in self._hosts.values()),
            key=lambda host: host["name"],
        )

    async def get_host(self, host_id: str) -> dict[str, Any]:
        """Return one host by id."""
        if host_id not in self._hosts:
            raise KeyError(f"Unknown host id: {host_id}")
        return deepcopy(self._hosts[host_id])

    async def save_host(self, host: dict[str, Any]) -> dict[str, Any]:
        """Create or update a host."""
        async with self._station_lock:
            normalized = self._normalize_host(deepcopy(host))
            self._resolve_preset_tag(normalized)
            self._hosts[normalized["id"]] = normalized
            await self._write_hosts()
        self.logger.info("House DJ host saved: %s (%s)", normalized["id"], normalized["name"])
        return deepcopy(normalized)

    async def delete_host(self, host_id: str) -> None:
        """Delete a host when no station uses it and it is not the active DJ on a queue."""
        async with self._station_lock:
            if host_id not in self._hosts:
                raise KeyError(f"Unknown host id: {host_id}")
            used_by = [
                station["id"]
                for station in self._stations.values()
                if station.get("host_id") == host_id
            ]
            if used_by:
                used_list = ", ".join(sorted(used_by))
                raise InvalidDataError(
                    f"Host '{host_id}' is used by stations: {used_list}. "
                    "Remove it from those stations first."
                )
            dj_users = sorted(
                queue_id for queue_id, state in self._dj_queues.items() if state.host_id == host_id
            )
            if dj_users:
                raise InvalidDataError(
                    f"Host '{host_id}' is the active DJ on queues: {', '.join(dj_users)}. "
                    "Disable the DJ there first."
                )
            self._hosts.pop(host_id)
            await self._write_hosts()
        self.logger.info("House DJ host deleted: %s", host_id)

    async def host_template(self) -> dict[str, Any]:
        """Return a default host template."""
        return self._default_host_template()

    async def list_host_presets(self) -> list[dict[str, Any]]:
        """Return the bundled preset hosts as templates a client can add from."""
        return [
            {"host": deepcopy(host), "sections": deepcopy(sections)}
            for host, sections in self._default_preset_hosts()
        ]

    async def list_tts_engines(self) -> list[dict[str, str]]:
        """Return the available TTS engines for host voice selection."""
        engines = await get_tts_engines(self.mass)
        return [{"uid": engine.uid, "name": engine.name} for engine in engines]

    async def _wait_for_engines(self, timeout: float | None = None) -> None:
        """
        Wait (bounded) until the AI and TTS engine of this instance are available.

        :param timeout: How long to wait, defaulting to the engine discovery timeout.
        :raises SetupFailedError: When either engine is still unavailable at the deadline.
        """
        engines_changed = asyncio.Event()
        unsubscribe = self.mass.subscribe(
            lambda _event: engines_changed.set(), EventType.PROVIDERS_UPDATED
        )
        try:
            async with asyncio.timeout(ENGINE_DISCOVERY_TIMEOUT if timeout is None else timeout):
                while (error := await self._engine_selection_error()) is not None:
                    await engines_changed.wait()
                    # clearing only after the wait keeps an update that lands during the
                    # probe above signalled, so that wakeup is never lost
                    engines_changed.clear()
        except TimeoutError:
            error = await self._engine_selection_error()
        finally:
            unsubscribe()
        if error is not None:
            raise error

    async def _engine_selection_error(self) -> SetupFailedError | None:
        """
        Return the error for the first engine of this instance that is not available.

        :return: The error for the AI or TTS engine that does not resolve, or None when
            both engines are available.
        """
        config = self.mass.config
        ai_engine = config.get_provider_setup_value(self.instance_id, CONF_AI_ENGINE)
        if await resolve_ai_engine_setting(self.mass, ai_engine) is None:
            return SetupFailedError(
                "House DJ has no AI engine available",
                translation_key="house_dj_no_ai_engine",
                translation_owner=TRANSLATION_OWNER,
            )
        tts_engine = config.get_provider_setup_value(self.instance_id, CONF_TTS_ENGINE)
        if await resolve_tts_engine_setting(self.mass, tts_engine) is None:
            return SetupFailedError(
                "House DJ has no text-to-speech engine available",
                translation_key="house_dj_no_tts_engine",
                translation_owner=TRANSLATION_OWNER,
            )
        return None

    async def _on_providers_updated(self, _event: MassEvent) -> None:
        """Re-check the engine selection whenever the set of loaded providers changes."""
        # nothing to watch when this instance, or the whole server, is shutting down anyway
        if self._unloading or self.mass.closing:
            return
        if self._engine_recheck_task and not self._engine_recheck_task.done():
            return
        if await self._engine_selection_error() is None:
            return
        self._engine_recheck_task = self.mass.create_task(self._unload_when_engines_stay_missing())

    async def _unload_when_engines_stay_missing(self) -> None:
        """Unload with an error when a vanished engine does not come back in time."""
        # a plugin reload or a Home Assistant restart takes its engines with it for a
        # while, so wait that out instead of tearing the provider down right away
        try:
            await self._wait_for_engines(ENGINE_RECHECK_GRACE)
        except SetupFailedError as err:
            # a shutdown (or our own unload) landing during the wait can surface as the
            # timeout instead of a cancellation, and needs no error for the user
            if self._unloading or self.mass.closing:
                return
            self.logger.warning("%s - unloading the provider", err)
            self.unload_with_error(err)
            # unloading records the error but arms no retry of its own, so schedule the
            # reload that picks the provider back up once the engines return. Armed under
            # the load path's task id, so any (re)load starting before it fires cancels it.
            self.mass.call_later(
                ENGINE_RETRY_DELAY,
                self.mass.load_provider,
                self.instance_id,
                allow_retry=True,
                task_id=f"load_provider_{self.instance_id}",
            )
