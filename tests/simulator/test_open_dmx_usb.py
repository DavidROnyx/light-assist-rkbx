"""Tests du transport ENTTEC Open DMX USB sans matériel."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from simulator.backend.dmx.models import DmxInterfaceConfig, DmxInterfaceType
from simulator.backend.dmx.open_dmx_usb import (
    DMX_BREAK_SECONDS,
    DMX_MARK_AFTER_BREAK_SECONDS,
    OpenDmxUsbOutput,
    list_open_dmx_usb_devices,
    require_ftdi_usb_device,
)
from simulator.backend.dmx.universe import DmxUniverse


def test_open_dmx_usb_sends_a_complete_dmx512_frame() -> None:
    port = FakeSerial()
    delays: list[float] = []
    output = OpenDmxUsbOutput(
        DmxInterfaceConfig(
            interface_type=DmxInterfaceType.OPEN_DMX_USB,
            usb_device="/dev/cu.usbserial-ENTTEC",
        ),
        serial_factory=port.open,
        sleeper=delays.append,
    )
    universe = DmxUniverse(0)
    universe.set(1, 255)
    universe.set(512, 42)

    output.connect()
    sent = output.send({0: universe})

    assert output.connected
    assert port.settings == {
        "port": "/dev/cu.usbserial-ENTTEC",
        "baudrate": 250_000,
        "bytesize": 8,
        "parity": "N",
        "stopbits": 2,
        "write_timeout": 1,
    }
    assert port.break_events == [True, False]
    assert delays == [DMX_BREAK_SECONDS, DMX_MARK_AFTER_BREAK_SECONDS]
    assert sent == 513
    assert port.frames[-1][0:2] == b"\x00\xff"
    assert port.frames[-1][-1] == 42

    output.blackout({0})
    assert port.frames[-1] == bytes(513)
    output.disconnect()
    assert not output.connected


def test_open_dmx_usb_requires_a_device_and_universe_zero() -> None:
    output = OpenDmxUsbOutput(
        DmxInterfaceConfig(interface_type=DmxInterfaceType.OPEN_DMX_USB),
        serial_factory=FakeSerial().open,
        sleeper=lambda _: None,
    )
    with pytest.raises(ValueError, match="Sélectionnez"):
        output.connect()

    output = OpenDmxUsbOutput(
        DmxInterfaceConfig(
            interface_type=DmxInterfaceType.OPEN_DMX_USB,
            usb_device="/dev/test",
        ),
        serial_factory=FakeSerial().open,
        sleeper=lambda _: None,
    )
    output.connect()
    with pytest.raises(ValueError, match="univers 0"):
        output.send({1: DmxUniverse(1)})

    with pytest.raises(ValueError, match="40 Hz"):
        DmxInterfaceConfig(
            interface_type=DmxInterfaceType.OPEN_DMX_USB,
            refresh_rate=41,
        )


def test_usb_device_discovery_prioritizes_ftdi_ports() -> None:
    ports = [
        FakePort("/dev/cu.other", "Other USB", None, 0x1234, 1),
        FakePort("/dev/cu.enttec", "ENTTEC Open DMX USB", "ABC", 0x0403, 0x6001),
    ]

    devices = list_open_dmx_usb_devices(lambda: ports)

    assert [device.device for device in devices] == [
        "/dev/cu.enttec",
        "/dev/cu.other",
    ]
    assert devices[0].ftdi is True
    assert devices[0].serial_number == "ABC"


def test_usb_device_validation_requires_the_selected_ftdi_port() -> None:
    ports = [
        FakePort("/dev/cu.other", "Other USB", None, 0x1234, 1),
        FakePort("/dev/cu.enttec", "ENTTEC", "ABC", 0x0403, 0x6001),
    ]

    assert (
        require_ftdi_usb_device("/dev/cu.enttec", lambda: ports).serial_number == "ABC"
    )
    with pytest.raises(ValueError, match="compatible FTDI"):
        require_ftdi_usb_device("/dev/cu.other", lambda: ports)
    with pytest.raises(ValueError, match="introuvable"):
        require_ftdi_usb_device("/dev/cu.missing", lambda: ports)


class FakeSerial:
    def __init__(self) -> None:
        self.is_open = False
        self.settings: dict[str, object] = {}
        self.break_events: list[bool] = []
        self.frames: list[bytes] = []

    def open(self, **settings: object) -> FakeSerial:
        self.settings = settings
        self.is_open = True
        return self

    @property
    def break_condition(self) -> bool:
        return self.break_events[-1] if self.break_events else False

    @break_condition.setter
    def break_condition(self, value: bool) -> None:
        self.break_events.append(value)

    def write(self, data: bytes) -> int:
        self.frames.append(data)
        return len(data)

    def close(self) -> None:
        self.is_open = False


@dataclass
class FakePort:
    device: str
    description: str
    serial_number: str | None
    vid: int | None
    pid: int | None
