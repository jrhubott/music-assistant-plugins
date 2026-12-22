"""The checks every output driver must pass; subclass this in the tests of a driver."""

from __future__ import annotations

from abc import ABC, abstractmethod

from light_controller.engine.color import Color
from light_controller.engine.frames import Frame
from light_controller.engine.outputs import Driver


class DriverContract(ABC):
    """What a zone relies on, whatever the protocol."""

    has_lights = True

    @abstractmethod
    def make_driver(self) -> Driver:
        """Return a new driver whose device answers."""

    async def test_not_ready_before_start(self) -> None:
        assert not self.make_driver().is_ready

    async def test_lights_and_capabilities_known_before_start(self) -> None:
        driver = self.make_driver()
        assert driver.name
        assert bool(driver.lights) is self.has_lights
        assert list(driver.lights) == list(driver.lights)
        assert driver.capabilities.max_rate_hz > 0

    async def test_send_when_not_ready_does_nothing(self) -> None:
        driver = self.make_driver()
        driver.show(Frame(0, (Color(),) * len(driver.lights)))
        assert not driver.is_ready

    async def test_start_send_close(self) -> None:
        driver = self.make_driver()
        await driver.start()
        assert driver.is_ready
        driver.show(Frame(0, (Color(1.0, 0.5, 0.0),) * len(driver.lights)))
        await driver.close()
        assert not driver.is_ready

    async def test_close_is_repeatable(self) -> None:
        driver = self.make_driver()
        await driver.close()
        await driver.start()
        await driver.close()
        await driver.close()
        assert not driver.is_ready

    async def test_starts_again_after_close(self) -> None:
        driver = self.make_driver()
        await driver.start()
        await driver.close()
        await driver.start()
        assert driver.is_ready
        await driver.close()
