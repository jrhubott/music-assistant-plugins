"""A zone: lights on any number of outputs that follow the same music."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from typing import Final

from .audio.events import FeatureEvent
from .audio.pipeline import AudioPipeline
from .audio.source import AudioSource
from .effects.base import Effect
from .effects.report import ShowReport
from .frames.frame import Frame
from .frames.stage import FrameStage
from .identify import Flash, LightsBusyError, LightsUnreachableError, resting
from .light import Light, Position, place_lights
from .outputs.driver import Driver
from .outputs.runner import OutputRunner

LOGGER = logging.getLogger(__name__)

# How long lights may take to answer before they flash.
_IDENTIFY_TIMEOUT_S: Final[float] = 10.0
# Without music, the lights stay taken for this long after a flash, so that the next is at once.
_IDENTIFY_LINGER_S: Final[float] = 4.0


class Zone:
    """Joins an audio source, an effect and the outputs, and renders while music plays."""

    def __init__(  # noqa: PLR0913 - the parts a zone is made of
        self,
        name: str,
        *,
        source: AudioSource,
        pipeline: AudioPipeline,
        effect: Effect,
        drivers: Sequence[Driver],
        frame_stages: Sequence[FrameStage] = (),
        show: ShowReport | None = None,
        render_rate_hz: float = 30.0,
        stop_delay_s: float = 2.0,
        moved: Mapping[str, Position] | None = None,
        on_session: Callable[[], None] | None = None,
    ) -> None:
        """
        Initialize the zone; nothing runs until it is started.

        :param name: Display name, for logs.
        :param source: Where the music features come from.
        :param pipeline: Turns the features into the state of the music.
        :param effect: Turns the state into colors.
        :param drivers: The outputs, each with its own lights, if any.
        :param frame_stages: Adjustments to every frame, in order.
        :param show: What the outputs are told about the effect; it adds what it decides itself.
        :param render_rate_hz: Frames to render per second.
        :param stop_delay_s: How long the lights stay on after the music ends, so that a next
            track does not switch them off and on.
        :param moved: The places the user chose for lights, by their key.
        :param on_session: Called each time the lights are taken over for music.
        """
        self.name = name
        # the lights where their outputs place them, and as the effect sees them
        self.default_lights = tuple(light for driver in drivers for light in driver.lights)
        self.lights = self.default_lights
        self.show = show or ShowReport()
        self._stage: tuple[Light, ...] = ()
        self.place(moved or {})
        self._source = source
        self._pipeline = pipeline
        self._effect = effect
        self._frame_stages = tuple(frame_stages)
        self._runners = [OutputRunner(driver) for driver in drivers]
        self._period_s = 1.0 / render_rate_hz
        self._stop_delay_s = stop_delay_s
        self._stop_timer: asyncio.TimerHandle | None = None
        self._session: asyncio.Task[None] | None = None
        # ended sessions that are still giving their lights back
        self._closing: set[asyncio.Task[None]] = set()
        self._rendered_us: int | None = None
        self._render_failed = False
        self._on_session = on_session
        self._flash: Flash | None = None
        # the drivers that run without music, only for flashes
        self._trial: asyncio.Task[None] | None = None
        self._trial_runners: list[OutputRunner] = []
        self._trial_until_s = 0.0

    @property
    def is_active(self) -> bool:
        """Return whether the zone has its lights taken over."""
        return self._session is not None and not self._session.done()

    @property
    def effect(self) -> Effect:
        """Return the effect; it can be replaced while music plays."""
        return self._effect

    @effect.setter
    def effect(self, effect: Effect) -> None:
        self._effect = effect

    def place(self, moved: Mapping[str, Position], defaults: Sequence[Light] | None = None) -> None:
        """
        Change where the lights are, also while music plays.

        :param moved: The places the user chose, by the key of the light.
        :param defaults: The same lights in the same order, where their outputs place them now.
        :raises ValueError: When these are not the same lights.
        """
        if defaults is not None:
            if not is_same_lights(self.default_lights, defaults):
                raise ValueError("The lights of a zone can not change while it exists")
            self.default_lights = tuple(defaults)
        self.lights = place_lights(self.default_lights, moved)
        # an effect needs a light to decide anything, also when it is only reported
        self._stage = self.lights or (Light("none"),)

    async def identify(self, keys: Collection[str]) -> None:
        """
        Make lights flash, on top of the show when there is one.

        Never takes lights away from another show.

        :param keys: The keys of the lights.
        :raises LightsBusyError: When another show has them.
        :raises LightsUnreachableError: When they do not answer.
        """
        indexes = [index for index, light in enumerate(self.lights) if light.key in keys]
        runners = self._runners_of(indexes)
        if not self.is_active:
            await self._start_trial(runners)
        try:
            async with asyncio.timeout(_IDENTIFY_TIMEOUT_S):
                while not all(runner.driver.is_ready for runner in runners):  # noqa: ASYNC110
                    await asyncio.sleep(0.05)
        except TimeoutError as err:
            raise LightsUnreachableError from err
        self._flash = Flash(indexes)

    async def start(self) -> None:
        """Start following the source."""
        await self._source.start(self)

    async def stop(self) -> None:
        """Stop following the source and give the lights back."""
        await self._source.stop()
        self._end_session()
        self._end_trial()
        if self._closing:
            await asyncio.wait(set(self._closing))

    def on_started(self) -> None:
        """Take the lights over, or keep them for the next track."""
        self._cancel_stop_timer()
        if not self.is_active:
            self._end_trial()
            self._session = asyncio.create_task(self._run_session(set(self._closing)))
            if self._on_session is not None:
                self._on_session()

    def on_event(self, event: FeatureEvent) -> None:
        """Hand a music feature to the pipeline."""
        self._pipeline.push(event)

    def on_cleared(self, event_type: type[FeatureEvent] | None = None) -> None:
        """Forget what is no longer true."""
        if event_type is not None:
            self._pipeline.clear_type(event_type)
            return
        self._pipeline.clear()
        self._rendered_us = None
        self._effect.reset()
        for stage in self._frame_stages:
            stage.reset()
        for runner in self._runners:
            runner.clear()

    def on_ended(self) -> None:
        """Give the lights back, unless more music follows soon."""
        self._cancel_stop_timer()
        if self._session is not None:
            self._stop_timer = asyncio.get_running_loop().call_later(
                self._stop_delay_s, self._end_session
            )

    def tick(self, now_us: int) -> None:
        """
        Render the next frame and let each output send what is due.

        :param now_us: The moment that is heard now.
        """
        # Rendered early enough for the slowest output; the runners hold it back for the others.
        lead_us = max((r.driver.capabilities.latency_us for r in self._runners), default=0)
        show_us = now_us + lead_us
        if self._rendered_us is None or show_us > self._rendered_us:
            self._rendered_us = show_us
            self._render(show_us)
        for runner in self._runners:
            runner.tick(now_us)

    def _render(self, show_us: int) -> None:
        """Render a frame and hand each output its part."""
        try:
            frame = self._build_frame(show_us)
        except Exception:
            # logged once per run of failures, not for every frame
            if not self._render_failed:
                LOGGER.exception("Zone '%s' failed to render", self.name)
            self._render_failed = True
            return
        self._render_failed = False
        first = 0
        for runner in self._runners:
            last = first + len(runner.driver.lights)
            runner.offer(Frame(show_us, frame.colors[first:last], frame.music))
            first = last

    def _build_frame(self, show_us: int) -> Frame:
        """Return the frame for a moment."""
        state = self._pipeline.state_at(show_us)
        frame = Frame(show_us, tuple(self._effect.render(state, self._stage)))
        for stage in self._frame_stages:
            frame = stage.process(frame)
        if len(frame.colors) != len(self._stage):
            raise ValueError(f"{len(frame.colors)} colors for {len(self._stage)} lights")
        colors = frame.colors
        if self._flash is not None:
            if self._flash.is_over(show_us):
                self._flash = None
            else:
                colors = self._flash.apply(show_us, colors)
        return Frame(
            show_us,
            colors if self.lights else (),
            state.with_part(self._effect.report(self.show)),
        )

    async def _run_session(self, previous: set[asyncio.Task[None]]) -> None:
        """Run the outputs and render until cancelled, then give the lights back."""
        if previous:
            # those sessions must give the lights back before they are taken again
            await asyncio.wait(previous)
        try:
            for runner in self._runners:
                runner.start()
            while True:
                self.tick(self._source.now_us())
                await asyncio.sleep(self._period_s)
        except Exception:
            LOGGER.exception("Zone '%s' stopped", self.name)
        finally:
            await asyncio.gather(*(runner.stop() for runner in self._runners))

    def _runners_of(self, indexes: Collection[int]) -> list[OutputRunner]:
        """Return what runs the lights at these places."""
        return [runner for runner, part in self._parts() if any(index in part for index in indexes)]

    def _parts(self) -> Iterator[tuple[OutputRunner, range]]:
        """Yield what runs each output, with the places of its lights in the zone."""
        first = 0
        for runner in self._runners:
            last = first + len(runner.driver.lights)
            yield runner, range(first, last)
            first = last

    async def _start_trial(self, runners: Sequence[OutputRunner]) -> None:
        """Take the lights of some outputs over without music."""
        if self._closing:
            await asyncio.wait(set(self._closing))
        new = [runner for runner in runners if runner not in self._trial_runners]
        for runner in new:
            try:
                async with asyncio.timeout(_IDENTIFY_TIMEOUT_S):
                    is_free = await runner.driver.is_free()
            except Exception as err:
                raise LightsUnreachableError from err
            if not is_free:
                raise LightsBusyError
        if self.is_active:
            # music started in the meantime, and with it the lights
            return
        # a start may take as long as `identify` waits for it
        now_s = asyncio.get_running_loop().time()
        self._trial_until_s = now_s + _IDENTIFY_TIMEOUT_S + _IDENTIFY_LINGER_S
        self._trial_runners.extend(r for r in new if r not in self._trial_runners)
        if self._trial is None:
            self._trial = asyncio.create_task(self._run_trial(self._trial_runners))

    async def _run_trial(self, runners: list[OutputRunner]) -> None:
        """Show the flashes until there were none for a while, then give the lights back."""
        loop = asyncio.get_running_loop()
        try:
            while loop.time() < self._trial_until_s:
                now_us = int(loop.time() * 1_000_000)
                colors = resting(len(self.lights))
                if self._flash is not None:
                    self._trial_until_s = loop.time() + _IDENTIFY_LINGER_S
                    if self._flash.is_over(now_us):
                        self._flash = None
                    else:
                        colors = self._flash.apply(now_us, colors)
                for runner, part in self._parts():
                    if runner in runners:
                        runner.start()
                        lead_us = runner.driver.capabilities.latency_us
                        runner.offer(Frame(now_us + lead_us, colors[part.start : part.stop]))
                        runner.tick(now_us)
                await asyncio.sleep(self._period_s)
        finally:
            if self._trial_runners is runners:
                self._leave_trial()
            await asyncio.gather(*(runner.stop() for runner in runners))

    def _leave_trial(self) -> None:
        """Let the lights go; whoever wants them next waits until they are given back."""
        trial, self._trial = self._trial, None
        self._trial_runners = []
        self._flash = None
        if trial is not None:
            self._closing.add(trial)
            trial.add_done_callback(self._closing.discard)

    def _end_trial(self) -> None:
        """Stop the flashes that run without music."""
        trial = self._trial
        if trial is not None:
            self._leave_trial()
            trial.cancel()

    def _end_session(self) -> None:
        """Forget the music and start giving the lights back."""
        self._cancel_stop_timer()
        self.on_cleared()
        session, self._session = self._session, None
        if session is not None:
            self._closing.add(session)
            session.add_done_callback(self._closing.discard)
            session.cancel()

    def _cancel_stop_timer(self) -> None:
        """Keep the lights."""
        if self._stop_timer is not None:
            self._stop_timer.cancel()
            self._stop_timer = None


def is_same_lights(before: Sequence[Light], after: Sequence[Light]) -> bool:
    """
    Return whether two lists hold the same lights in the same order, wherever they are.

    :param before: The lights until now; one without a key counts as the one that has its place.
    :param after: The lights as they are now.
    """
    return len(before) == len(after) and all(
        old.key in ("", new.key) for old, new in zip(before, after, strict=True)
    )
