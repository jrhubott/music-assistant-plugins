"""The plugin: each instance is a zone that shows up as one light player."""

from __future__ import annotations

import asyncio
from http import HTTPStatus
from typing import TYPE_CHECKING, Any, Final

from zeroconf import ServiceStateChange

from music_assistant.models.plugin import PluginProvider

from .adapters.sendspin import BAND_CENTERS_HZ, SendspinSource
from .adapters.songs import SongLookup
from .adapters.tracks import TrackFollower
from .engine.audio import AudioPipeline
from .engine.audio.stages import (
    BeatClock,
    DominantFrequency,
    Loudness,
    Onset,
    Palette,
    SongStructure,
    Spectrum,
    Tracks,
)
from .engine.frames import Brightness
from .engine.light import Light, Position
from .engine.zone import Zone, is_same_lights
from .options import latency_entries, look_entries, read_latency_us, read_options
from .outputs import DriverContext, Output, clean_up, driver_plans, dump_outputs, load_outputs
from .positions import dump_positions, load_positions
from .web import PAGE_SCOPE, serve_page

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from aiohttp import web
    from music_assistant_models.auth import User
    from music_assistant_models.config_entries import ConfigEntry, ProviderConfig
    from zeroconf.asyncio import AsyncServiceInfo

    from .engine.outputs import Driver
    from .outputs.catalog import DriverPlan

# What the setup flow stores.
CONF_ZONE_NAME: Final[str] = "zone_name"
CONF_OUTPUTS: Final[str] = "outputs"
# What the page stores: only the lights that the user moved. It has a place of its own, because the
# setup flow stores the others again when the user changes the zone.
CONF_POSITIONS: Final[str] = "positions"
# Reading the outputs again when music starts is not needed for every song.
_REFRESH_PAUSE_S: Final[float] = 60.0


class LightControllerProvider(PluginProvider):
    """Runs the lights of one zone."""

    _zone: Zone | None = None
    # what the running zone was made of; the stored outputs are gone once the user removes it
    _running: Sequence[Output[Any]] = ()
    _brightness: Brightness
    _drivers: list[tuple[DriverPlan, Driver]]
    # whether an output has other lights by now than the running zone
    has_other_lights: bool = False
    # the outputs that did not tell their lights the last time, by id
    silent_outputs: frozenset[str] = frozenset()
    _refreshed_s: float = 0.0

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Initialize the plugin."""
        super().__init__(*args, **kwargs)
        self._listeners: set[Callable[[str], None]] = set()
        self._page_opened = asyncio.Event()

    @property
    def instance_name_postfix(self) -> str | None:
        """Return the name of the zone."""
        return str(self.get_setup_value(CONF_ZONE_NAME) or "") or None

    @property
    def outputs(self) -> list[Output[Any]]:
        """Return the outputs the user set up."""
        return load_outputs(str(self.get_setup_value(CONF_OUTPUTS) or ""))

    @property
    def positions(self) -> dict[str, Position]:
        """Return where the user moved lights to, by the key of the light."""
        return load_positions(str(self.get_setup_value(CONF_POSITIONS, "") or ""))

    @property
    def zone(self) -> Zone | None:
        """Return the zone while it runs."""
        return self._zone

    @property
    def light_groups(self) -> list[tuple[Output[Any], list[int]]]:
        """Return the outputs that have lights, each with the places of its lights in the zone."""
        if self._zone is None:
            return []
        lights = self._zone.default_lights
        groups = []
        first = 0
        for plan, driver in self._drivers:
            last = first + len(driver.lights)
            for output in plan.outputs:
                own = [
                    index
                    for index in range(first, last)
                    if len(plan.outputs) == 1 or lights[index].key.startswith(output.key_prefix)
                ]
                if own:
                    groups.append((output, own))
            first = last
        return groups

    @property
    def _context(self) -> DriverContext:
        """Return what the outputs can use of the zone."""
        name = self.instance_name_postfix or self.name
        return DriverContext.of(self.mass, self.instance_id, name)

    async def get_config_entries(self) -> tuple[ConfigEntry, ...]:
        """Return the settings that can change while music plays."""
        return (*look_entries(), *latency_entries(driver_plans(self.outputs)))

    async def loaded_in_mass(self) -> None:
        """Create the zone and its light player."""
        self._running = await self._read_outputs()
        plans = driver_plans(self._running)
        if not plans:
            self.logger.warning("Nothing is set up")
            self.available = False
            return
        context = self._context
        drivers = await asyncio.gather(*(plan.create(context) for plan in plans))
        self._drivers = list(zip(plans, drivers, strict=True))
        options = read_options(self.config)
        self._brightness = Brightness(options.brightness)
        name = context.zone_name
        client_id = f"light-controller-{self.instance_id}"
        zone = Zone(
            name,
            source=SendspinSource(
                self.mass,
                client_id,
                name,
                songs=SongLookup(self.mass, client_id),
                tracks=TrackFollower(self.mass),
            ),
            pipeline=_create_pipeline(),
            effect=options.create_effect(),
            drivers=drivers,
            frame_stages=[self._brightness],
            show=options.report(),
            moved=self.positions,
            on_session=self._on_session,
        )
        self._apply_latencies(self.config)
        # known before it starts, so that an unload in the meantime stops it
        self._zone = zone
        await zone.start()
        self.available = True
        self.logger.info("'%s' has %d lights on %d outputs", name, len(zone.lights), len(plans))

    async def unload(self, is_removed: bool = False) -> None:  # noqa: FBT001, FBT002
        """Give the lights back and remove the light player."""
        zone, self._zone = self._zone, None
        if zone is not None:
            await zone.stop()
        if is_removed:
            await clean_up(self._running, self._context)

    async def handle_page_request(self, request: web.Request, path: str) -> web.StreamResponse:
        """
        Serve the page where the user places the lights.

        :param request: The request.
        :param path: The path below the address of the page.
        """
        response = await serve_page(self, request, path)
        if not path and response.status == HTTPStatus.OK:
            self._page_opened.set()
        return response

    def create_page_address(self, user: User) -> str:
        """
        Return a new address of the page where the user places the lights.

        The manifest declares no page, because the app would list that in its main menu.

        :param user: Who may open it.
        """
        path = self.mass.webserver.provider_pages.create_address(user.user_id, self, PAGE_SCOPE)
        return f"{self.mass.webserver.base_url.rstrip('/')}/{path}"

    async def wait_for_page(self) -> None:
        """Wait until somebody opens the page."""
        self._page_opened.clear()
        await self._page_opened.wait()

    def subscribe(self, listener: Callable[[str], None]) -> Callable[[], None]:
        """
        Tell a page about changes of the positions.

        :param listener: Gets the name of who made the change, empty for the server itself.
        :return: Stops it.
        """
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    def move_lights(self, changes: Mapping[str, Position | None], source: str = "") -> None:
        """
        Store and show new places of lights, also while music plays.

        :param changes: The new places by the key of the light; None for the one of its output.
        :param source: Who makes the change.
        """
        # those of lights that are away for now are kept, those of outputs that are gone are not
        prefixes = tuple(output.key_prefix for output in self.outputs)
        before = self.positions
        moved = {
            key: position
            for key, position in {**before, **changes}.items()
            if position is not None and key.startswith(prefixes)
        }
        if moved != before:
            self._update_setup_data(CONF_POSITIONS, dump_positions(moved))
        self._place(source=source)

    async def refresh_outputs(self) -> None:
        """Follow what changed at the outputs, such as the places set in the Hue app."""
        outputs = await self._read_outputs()
        if self._zone is None:
            return
        plans = driver_plans(outputs)
        context = self._context
        # these are only asked for their lights
        drivers = await asyncio.gather(*(plan.create(context) for plan in plans))
        defaults = [light for driver in drivers for light in driver.lights]
        self.has_other_lights = not is_same_lights(self._zone.default_lights, defaults)
        if self.has_other_lights:
            self.logger.info("'%s' has other lights now; reload it to use them", self.name)
            # those that it already has can still follow
            found = {light.key: light for light in defaults if light.key}
            defaults = [found.get(light.key, light) for light in self._zone.default_lights]
        if self.has_other_lights or defaults != list(self._zone.default_lights):
            self._place(defaults)

    def reload(self) -> None:
        """Start the zone again, soon."""
        self.mass.call_later(
            1,
            self.mass.load_provider_config,
            self.config,
            task_id=f"load_provider_{self.instance_id}",
        )

    async def update_config(self, config: ProviderConfig, changed_keys: set[str]) -> None:
        """Apply changed settings without interrupting the lights."""
        live = {f"values/{entry.key}" for entry in await self.get_config_entries()}
        if self._zone is None or not changed_keys or not changed_keys <= live:
            await super().update_config(config, changed_keys)
            return
        before, options = read_options(self.config), read_options(config)
        self.config = config
        self._brightness.level = options.brightness
        if (options.effect, options.party) != (before.effect, before.party):
            self._zone.effect = options.create_effect()
        self._zone.show = options.report()
        self._apply_latencies(config)

    async def on_mdns_service_state_change(
        self, name: str, state_change: ServiceStateChange, info: AsyncServiceInfo | None
    ) -> None:
        """Follow devices that got a new address."""
        if info is None or state_change is ServiceStateChange.Removed:
            return
        outputs = self.outputs
        found = [
            Output(o.output_id, o.kind, o.kind.rediscovered(o.settings, info)) for o in outputs
        ]
        if found == outputs:
            return
        self.logger.info("A device of '%s' has a new address", self.name)
        self._update_setup_data(CONF_OUTPUTS, dump_outputs(found))
        self.reload()

    async def _read_outputs(self) -> list[Output[Any]]:
        """Return the outputs as they are now, and store that for when they do not answer."""
        stored = self.outputs
        context = self._context
        self._refreshed_s = self.mass.loop.time()

        async def read(output: Output[Any]) -> Output[Any] | None:
            try:
                settings = await output.kind.refreshed(output.settings, context)
            except Exception as err:  # noqa: BLE001 - what is known from last time still holds
                self.logger.warning(
                    "'%s' does not tell its lights: %s",
                    output.settings.title,
                    str(err) or type(err).__name__,
                )
                return None
            return Output(output.output_id, output.kind, settings)

        read_outputs = await asyncio.gather(*(read(output) for output in stored))
        self.silent_outputs = frozenset(
            output.output_id
            for output, now in zip(stored, read_outputs, strict=True)
            if now is None
        )
        outputs = [now or output for output, now in zip(stored, read_outputs, strict=True)]
        # something else may have stored them in the meantime
        if outputs != stored and self.outputs == stored:
            self._update_setup_data(CONF_OUTPUTS, dump_outputs(outputs))
        return outputs

    def _on_session(self) -> None:
        """Look for changes when music starts, next to the lights."""
        if self.mass.loop.time() - self._refreshed_s > _REFRESH_PAUSE_S:
            self.mass.create_task(self.refresh_outputs())

    def _place(self, defaults: Sequence[Light] | None = None, *, source: str = "") -> None:
        """Give the running zone the places of its lights."""
        if self._zone is not None:
            self._zone.place(self.positions, defaults)
        self._tell(source)

    def _tell(self, source: str) -> None:
        """Tell the open pages to load the lights again."""
        for listener in list(self._listeners):
            listener(source)

    def _apply_latencies(self, config: ProviderConfig) -> None:
        """Set the delay of every driver."""
        for plan, driver in self._drivers:
            driver.set_latency(read_latency_us(config, plan))


def _create_pipeline() -> AudioPipeline:
    """Return a pipeline that measures everything a light show can ask for."""
    return AudioPipeline(
        [
            BeatClock(),
            DominantFrequency(),
            Loudness(),
            Onset(),
            Palette(),
            SongStructure(),
            Spectrum(BAND_CENTERS_HZ),
            Tracks(),
        ]
    )
