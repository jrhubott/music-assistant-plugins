"""A zone: lights on any number of outputs that follow the same music."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence

from .audio.events import FeatureEvent
from .audio.pipeline import AudioPipeline
from .audio.source import AudioSource
from .effects.base import Effect
from .effects.report import ShowReport
from .frames.frame import Frame
from .frames.stage import FrameStage
from .light import Light
from .outputs.driver import Driver
from .outputs.runner import OutputRunner

LOGGER = logging.getLogger(__name__)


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
        """
        self.name = name
        self.lights = tuple(light for driver in drivers for light in driver.lights)
        self.show = show or ShowReport()
        # an effect needs a light to decide anything, also when it is only reported
        self._stage = self.lights or (Light("none"),)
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

    async def start(self) -> None:
        """Start following the source."""
        await self._source.start(self)

    async def stop(self) -> None:
        """Stop following the source and give the lights back."""
        await self._source.stop()
        self._end_session()
        if self._closing:
            await asyncio.wait(set(self._closing))

    def on_started(self) -> None:
        """Take the lights over, or keep them for the next track."""
        self._cancel_stop_timer()
        if not self.is_active:
            self._session = asyncio.create_task(self._run_session(set(self._closing)))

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
        return Frame(
            show_us,
            frame.colors if self.lights else (),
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
