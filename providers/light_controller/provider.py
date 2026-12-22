"""The plugin: each instance is a zone that shows up as one light player."""

from __future__ import annotations

import asyncio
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
from .engine.zone import Zone
from .options import latency_entries, look_entries, read_latency_us, read_options
from .outputs import DriverContext, Output, clean_up, driver_plans, dump_outputs, load_outputs

if TYPE_CHECKING:
    from collections.abc import Sequence

    from music_assistant_models.config_entries import ConfigEntry, ProviderConfig
    from zeroconf.asyncio import AsyncServiceInfo

    from .engine.outputs import Driver
    from .outputs.catalog import DriverPlan

# What the setup flow stores.
CONF_ZONE_NAME: Final[str] = "zone_name"
CONF_OUTPUTS: Final[str] = "outputs"


class LightControllerProvider(PluginProvider):
    """Runs the lights of one zone."""

    _zone: Zone | None = None
    # what the running zone was made of; the stored outputs are gone once the user removes it
    _running: Sequence[Output[Any]] = ()
    _brightness: Brightness
    _drivers: list[tuple[DriverPlan, Driver]]

    @property
    def instance_name_postfix(self) -> str | None:
        """Return the name of the zone."""
        return str(self.get_setup_value(CONF_ZONE_NAME) or "") or None

    @property
    def outputs(self) -> list[Output[Any]]:
        """Return the outputs the user set up."""
        return load_outputs(str(self.get_setup_value(CONF_OUTPUTS) or ""))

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
        self._running = self.outputs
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
        self.mass.call_later(
            1,
            self.mass.load_provider_config,
            self.config,
            task_id=f"load_provider_{self.instance_id}",
        )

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
