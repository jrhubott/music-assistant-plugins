"""Output runners and zones."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

import pytest

from light_controller.engine.audio import (
    AudioPipeline,
    LoudnessEvent,
    MusicState,
    ReplaySource,
)
from light_controller.engine.audio.stages import Loudness
from light_controller.engine.color import Color
from light_controller.engine.effects import Effect
from light_controller.engine.frames import Frame
from light_controller.engine.identify import LightsBusyError
from light_controller.engine.light import Light
from light_controller.engine.outputs import (
    Driver,
    DriverCapabilities,
    MusicDriver,
    OutputDriver,
    OutputRunner,
)
from light_controller.engine.zone import Zone

from .driver_contract import DriverContract
from .fakes import FakeDriver, until

MS = 1000


class TestFakeDriver(DriverContract):
    """The shared driver checks, on the transport driver base."""

    def make_driver(self) -> OutputDriver:
        return FakeDriver(lights=3)


class LevelEffect(Effect):
    """Shows the loudness as red."""

    def render(self, state: MusicState, lights: Sequence[Light]) -> Sequence[Color]:
        return [Color(state.loudness.fast)] * len(lights)


def _frame(timestamp_us: int, red: int) -> Frame:
    return Frame(timestamp_us, (Color(red / 255),))


def _zone(source: ReplaySource, drivers: Sequence[Driver], effect: Effect | None = None) -> Zone:
    zone = Zone(
        "test",
        source=source,
        pipeline=AudioPipeline([Loudness()]),
        effect=effect or LevelEffect(),
        drivers=drivers,
        render_rate_hz=500.0,
        stop_delay_s=0.05,
    )
    for runner in zone._runners:
        runner._first_retry_s = 0.01
    return zone


async def test_runner_sends_frames_when_the_lights_need_them() -> None:
    driver = FakeDriver(latency_us=20 * MS)
    await driver.start()
    runner = OutputRunner(driver)
    for index in range(1, 5):
        runner.offer(_frame(index * 20 * MS, index))
    runner.tick(-1)
    assert driver.transport.sent == []
    runner.tick(0)
    runner.tick(1)
    assert [sent[0] for sent in driver.transport.sent] == [1]
    # two frames came due since: only the newest one matters
    runner.tick(45 * MS)
    assert [sent[0] for sent in driver.transport.sent] == [1, 3]


async def test_runner_keeps_the_average_rate() -> None:
    driver = FakeDriver(max_rate_hz=25.0)
    await driver.start()
    runner = OutputRunner(driver)
    for index in range(300):
        now_us = index * 33_333
        runner.offer(_frame(now_us, 1))
        runner.tick(now_us)
    assert 248 <= len(driver.transport.sent) <= 251


async def test_runner_retries_a_failed_start() -> None:
    driver = FakeDriver()
    driver.transport.open_failures = 2
    runner = OutputRunner(driver, first_retry_s=0.01)
    runner.start()
    await until(lambda: driver.is_ready)
    await runner.stop()
    assert not driver.is_ready


async def test_runner_logs_a_lasting_problem_once(caplog: pytest.LogCaptureFixture) -> None:
    driver = FakeDriver()
    driver.transport.open_failures = 3
    runner = OutputRunner(driver, first_retry_s=0.001)
    runner.start()
    await until(lambda: driver.is_ready)
    await runner.stop()
    assert len(caplog.records) == 1


async def test_waiting_is_no_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    driver = FakeDriver()
    calls = 0

    async def open_later() -> None:
        nonlocal calls
        calls += 1
        driver.transport._open = calls == 10

    monkeypatch.setattr(driver.transport, "open", open_later)
    runner = OutputRunner(driver, first_retry_s=0.01)
    runner.start()
    # waits that doubled would take ten seconds
    await until(lambda: driver.is_ready)
    assert driver.transport.closed == 0
    await runner.stop()


async def test_runner_restarts_after_a_failed_send_without_spinning() -> None:
    driver = FakeDriver()
    runner = OutputRunner(driver, first_retry_s=0.05)
    runner.start()
    await until(lambda: driver.is_ready)
    driver.transport.fail_sends = True
    now_us = 0
    async with asyncio.timeout(5):
        for _ in range(100):
            now_us += 10 * MS
            runner.offer(_frame(now_us, 1))
            runner.tick(now_us)
            await asyncio.sleep(0.002)
    assert 1 < driver.transport.opened <= 4
    driver.transport.fail_sends = False
    await until(lambda: driver.is_ready)
    await runner.stop()


async def test_mixed_outputs_show_the_same_moment_together() -> None:
    source = ReplaySource([LoudnessEvent(0, 0.0), LoudnessEvent(500 * MS, 1.0)])
    slow, fast = FakeDriver("slow", 2, latency_us=100 * MS), FakeDriver("fast", 1)
    zone = _zone(source, [slow, fast])
    assert [light.name for light in zone.lights] == ["slow 0", "slow 1", "fast 0"]
    await slow.start()
    await fast.start()
    first_lit: dict[str, int] = {}
    source._sink = zone
    for now_us in range(0, 700 * MS, 10 * MS):
        source.advance_to(now_us)
        zone.tick(now_us)
        for driver in (slow, fast):
            if driver.transport.sent and driver.transport.sent[-1][0] > 0:
                first_lit.setdefault(driver.name, now_us + driver.capabilities.latency_us)
    assert first_lit == {"slow": 500 * MS, "fast": 500 * MS}
    assert {len(sent) for sent in slow.transport.sent} == {6}
    assert {len(sent) for sent in fast.transport.sent} == {3}


async def test_a_dead_output_does_not_stop_the_others() -> None:
    source = ReplaySource([LoudnessEvent(0, 0.5)])
    dead, alive = FakeDriver("dead"), FakeDriver("alive")
    dead.transport.open_failures = 1_000_000
    zone = _zone(source, [dead, alive])
    await zone.start()
    for step in range(1, 10_000):
        if alive.transport.sent:
            break
        source.advance_to(step * MS)
        await asyncio.sleep(0.002)
    assert alive.transport.sent
    assert not dead.transport.sent
    await zone.stop()


async def test_zone_gives_the_lights_back_when_music_ends() -> None:
    source = ReplaySource([])
    driver = FakeDriver()
    zone = _zone(source, [driver])
    await zone.start()
    await until(lambda: driver.is_ready)
    source.end()
    active_after_end = zone.is_active
    await until(lambda: driver.transport.closed)
    assert active_after_end
    assert not zone.is_active
    zone.on_started()
    await until(lambda: driver.transport.opened == 2)
    await zone.stop()
    assert not driver.is_ready


async def test_a_next_track_keeps_the_lights() -> None:
    source = ReplaySource([])
    driver = FakeDriver()
    zone = _zone(source, [driver])
    await zone.start()
    await until(lambda: driver.is_ready)
    source.end()
    zone.on_started()
    await asyncio.sleep(0.15)
    assert (driver.transport.opened, driver.transport.closed) == (1, 0)
    await zone.stop()


async def test_stop_right_after_a_restart_waits_for_the_lights() -> None:
    class SlowToClose(FakeDriver):
        async def close(self) -> None:
            await asyncio.sleep(0.05)
            await super().close()

    driver = SlowToClose()
    zone = _zone(ReplaySource([]), [driver])
    await zone.start()
    await until(lambda: driver.is_ready)
    zone._end_session()
    await asyncio.sleep(0)
    zone.on_started()
    await zone.stop()
    assert not driver.is_ready
    assert driver.transport.closed == 1


async def test_restart_waits_until_the_lights_are_given_back() -> None:
    log: list[str] = []

    class Logged(FakeDriver):
        async def start(self) -> None:
            log.append("start")
            await super().start()

        async def close(self) -> None:
            log.append("closing")
            # like a real light: the stream ends first, restoring the lamp takes longer
            await super().close()
            await asyncio.sleep(0.05)
            log.append("closed")

    driver = Logged()
    zone = _zone(ReplaySource([]), [driver])
    await zone.start()
    await until(lambda: driver.is_ready)
    zone._end_session()
    await until(lambda: "closing" in log)
    zone.on_started()
    await until(lambda: log.count("start") == 2)
    assert log == ["start", "closing", "closed", "start"]
    await zone.stop()


async def test_a_failing_effect_is_logged_once(caplog: pytest.LogCaptureFixture) -> None:
    class Broken(Effect):
        def render(self, state: MusicState, lights: Sequence[Light]) -> Sequence[Color]:
            return []

    zone = _zone(ReplaySource([]), [FakeDriver()], Broken())
    for now_us in range(5):
        zone.tick(now_us)
    assert caplog.text.count("failed to render") == 1
    zone.effect = LevelEffect()
    zone.tick(10)
    zone.effect = Broken()
    zone.tick(11)
    assert caplog.text.count("failed to render") == 2


async def test_seek_forgets_the_music_before_it() -> None:
    source = ReplaySource([LoudnessEvent(0, 1.0)])
    driver = FakeDriver()
    await driver.start()
    zone = _zone(source, [driver])
    source._sink = zone
    source.advance_to(0)
    zone.tick(0)
    zone.on_cleared()
    zone.tick(10 * MS)
    assert [sent[0] for sent in driver.transport.sent] == [255, 0]


async def test_the_next_session_starts_without_the_old_music() -> None:
    source = ReplaySource([])
    driver = FakeDriver()
    zone = _zone(source, [driver])
    await zone.start()
    await until(lambda: driver.is_ready)
    zone.on_event(LoudnessEvent(10 * MS, 1.0))
    source.advance_to(10 * MS)
    await until(lambda: any(sent[0] for sent in driver.transport.sent))
    source.end()
    await until(lambda: driver.transport.closed)
    driver.transport.sent.clear()
    zone.on_started()
    await until(lambda: driver.is_ready)
    source.advance_to(20 * MS)
    await until(lambda: driver.transport.sent)
    assert not any(sent[0] for sent in driver.transport.sent)
    await zone.stop()


class FakeMusicDriver(MusicDriver):
    """Remembers the loudness it was given."""

    def __init__(self) -> None:
        super().__init__(DriverCapabilities(1000.0))
        self.levels: list[float] = []
        self._started = False

    @property
    def name(self) -> str:
        return "music"

    @property
    def is_ready(self) -> bool:
        return self._started

    async def start(self) -> None:
        self._started = True

    def publish(self, music: MusicState) -> None:
        self.levels.append(music.loudness.fast)

    async def close(self) -> None:
        self._started = False


@pytest.mark.parametrize("with_lights", [True, False])
async def test_music_drivers_get_the_music(with_lights: bool) -> None:
    lights, music = FakeDriver(lights=2), FakeMusicDriver()
    source = ReplaySource([LoudnessEvent(index * 10 * MS, 1.0) for index in range(20)])
    zone = _zone(source, [music, lights] if with_lights else [music])
    await zone.start()
    await until(lambda: music.is_ready)
    source.advance_to(200 * MS)
    await until(lambda: music.levels and music.levels[-1] > 0.5)
    if with_lights:
        await until(lambda: any(any(sent) for sent in lights.transport.sent))
        assert {len(sent) for sent in lights.transport.sent} == {6}
    await zone.stop()
    assert not music.is_ready


class Keyed(FakeDriver):
    """A driver whose lights can be told apart, and that another show may hold."""

    is_taken = False

    def __init__(self, name: str, lights: int = 2) -> None:
        super().__init__(name, lights)
        self._lights = tuple(Light(f"{name} {n}", key=f"{name}/{n}") for n in range(lights))

    async def is_free(self) -> bool:
        return not self.is_taken


async def test_moved_lights_are_seen_by_the_effect() -> None:
    seen: list[tuple[float, float, float]] = []

    class Watcher(Effect):
        def render(self, state: MusicState, lights: Sequence[Light]) -> Sequence[Color]:
            seen.append(lights[0].position)
            return [Color()] * len(lights)

    source = ReplaySource([LoudnessEvent(at * MS, 0.5) for at in range(2000)])
    zone = _zone(source, [Keyed("a")], Watcher())
    await zone.start()
    source.advance_to(0)
    await until(lambda: seen)
    zone.place({"a/0": (0.0, 1.0, 0.0), "gone/1": (1.0, 1.0, 1.0)})
    source.advance_to(100 * MS)
    await until(lambda: seen[-1] == (0.0, 1.0, 0.0))
    defaults = [Light("new name", (0.5, 0.5, 0.5), "a/0"), Light("a 1", (0.2, 0.0, 0.0), "a/1")]
    zone.place({}, defaults)
    assert zone.lights == tuple(defaults)
    with pytest.raises(ValueError, match="can not change"):
        zone.place({}, defaults[::-1])
    await zone.stop()


async def test_flashes_take_nothing_from_another_show() -> None:
    first, second = Keyed("a"), Keyed("b")
    zone = _zone(ReplaySource([]), [first, second])
    second.is_taken = True
    with pytest.raises(LightsBusyError):
        await zone.identify({"a/0", "b/1"})
    assert not first.transport.opened
    await zone.identify({"a/1"})
    await until(lambda: b"\x00\x00\x00" in {sent[3:] for sent in first.transport.sent})
    assert b"\xff\xff\xff" in {sent[3:] for sent in first.transport.sent}
    # the light next to it stays dim
    assert max(max(sent[:3]) for sent in first.transport.sent) < 30
    assert not second.transport.opened
    await zone.stop()
    assert (first.transport.opened, first.transport.closed) == (1, 1)


async def test_flashes_give_the_lights_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("light_controller.engine.zone._IDENTIFY_LINGER_S", 0.05)
    monkeypatch.setattr("light_controller.engine.identify.DURATION_US", 50 * MS)
    driver = Keyed("a")
    zone = _zone(ReplaySource([]), [driver])
    await zone.identify({"a/0"})
    await until(lambda: driver.transport.closed)
    await zone.identify({"a/0"})
    assert driver.transport.opened == 2
    await zone.stop()


async def test_flashes_on_top_of_a_show() -> None:
    source = ReplaySource([LoudnessEvent(at * MS, 0.5) for at in range(4000)])
    driver = Keyed("a")
    driver.is_taken = True  # by this zone, so that nobody has to be asked
    zone = _zone(source, [driver])
    await zone.start()
    await until(lambda: driver.is_ready)
    source.advance_to(10 * MS)
    await until(lambda: driver.transport.sent)
    await zone.identify({"a/1"})
    for at in range(20, 120, 20):
        source.advance_to(at * MS)
        await asyncio.sleep(0.01)
    assert driver.transport.sent[-1][3:] == b"\xff\xff\xff"
    assert driver.transport.sent[-1][1:3] == b"\x00\x00"
    source.advance_to(3000 * MS)
    await until(lambda: driver.transport.sent[-1][4:] == b"\x00\x00")
    assert driver.transport.opened == 1
    await zone.stop()


async def test_music_waits_until_flashes_gave_the_lights_back() -> None:
    source = ReplaySource([LoudnessEvent(at * MS, 0.5) for at in range(2000)])
    driver = Keyed("a")
    zone = _zone(source, [driver])
    await zone.identify({"a/0"})
    await zone.start()
    source.advance_to(0)
    await until(lambda: driver.transport.opened == 2)
    assert driver.transport.closed == 1
    assert zone.is_active
    await zone.stop()
    assert driver.transport.closed == 2
