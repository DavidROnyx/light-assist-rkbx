"""Tests du protocole série DMX USB Pro sans matériel."""

from __future__ import annotations

import pytest

from simulator.backend.dmx.enttec_dmx_usb_pro import (
    PRO_BAUD_RATE,
    PRO_END_OF_MESSAGE,
    PRO_GET_WIDGET_PARAMETERS_LABEL,
    PRO_SEND_DMX_LABEL,
    PRO_START_OF_MESSAGE,
    EnttecDmxUsbProOutput,
)
from simulator.backend.dmx.models import DmxInterfaceConfig, DmxInterfaceType
from simulator.backend.dmx.universe import DmxUniverse


def test_enttec_pro_sends_a_framed_dmx512_packet() -> None:
    port = FakeSerial()
    output = EnttecDmxUsbProOutput(
        DmxInterfaceConfig(
            interface_type=DmxInterfaceType.ENTTEC_DMX_USB_PRO,
            usb_device="/dev/cu.usbserial-ENTTEC-PRO",
        ),
        serial_factory=port.open,
    )
    universe = DmxUniverse(0)
    universe.set(1, 255)
    universe.set(512, 42)

    output.connect()
    sent = output.send({0: universe})

    assert port.settings == {
        "port": "/dev/cu.usbserial-ENTTEC-PRO",
        "baudrate": PRO_BAUD_RATE,
        "bytesize": 8,
        "parity": "N",
        "stopbits": 1,
        "timeout": 1,
        "write_timeout": 1,
    }
    frame = port.frames[-1]
    assert frame[:4] == bytes((PRO_START_OF_MESSAGE, PRO_SEND_DMX_LABEL, 0x01, 0x02))
    assert frame[4:6] == b"\x00\xff"
    assert frame[-2:] == bytes((42, PRO_END_OF_MESSAGE))
    assert len(frame) == 518
    assert sent == 518

    output.blackout({0})
    assert port.frames[-1][4:-1] == bytes(513)
    output.disconnect()
    assert not output.connected


def test_enttec_pro_verifies_the_widget_protocol_and_firmware() -> None:
    port = FakeSerial()
    port.responses.extend(
        bytes(
            (
                PRO_START_OF_MESSAGE,
                PRO_GET_WIDGET_PARAMETERS_LABEL,
                5,
                0,
                4,
                2,
                9,
                1,
                40,
                PRO_END_OF_MESSAGE,
            )
        )
    )
    output = EnttecDmxUsbProOutput(
        DmxInterfaceConfig(
            interface_type=DmxInterfaceType.ENTTEC_DMX_USB_PRO,
            usb_device="/dev/test",
        ),
        serial_factory=port.open,
    )

    output.connect()

    assert output.verify_protocol() == "2.4"
    assert port.frames[-1] == bytes(
        (
            PRO_START_OF_MESSAGE,
            PRO_GET_WIDGET_PARAMETERS_LABEL,
            2,
            0,
            0,
            0,
            PRO_END_OF_MESSAGE,
        )
    )


def test_enttec_pro_rejects_a_device_that_does_not_answer() -> None:
    output = EnttecDmxUsbProOutput(
        DmxInterfaceConfig(
            interface_type=DmxInterfaceType.ENTTEC_DMX_USB_PRO,
            usb_device="/dev/test",
        ),
        serial_factory=FakeSerial().open,
    )
    output.connect()

    with pytest.raises(RuntimeError, match="ne répond pas"):
        output.verify_protocol()


def test_enttec_pro_requires_a_port_and_only_supports_universe_zero() -> None:
    output = EnttecDmxUsbProOutput(
        DmxInterfaceConfig(interface_type=DmxInterfaceType.ENTTEC_DMX_USB_PRO),
        serial_factory=FakeSerial().open,
    )
    with pytest.raises(ValueError, match="Sélectionnez"):
        output.connect()

    output = EnttecDmxUsbProOutput(
        DmxInterfaceConfig(
            interface_type=DmxInterfaceType.ENTTEC_DMX_USB_PRO,
            usb_device="/dev/test",
        ),
        serial_factory=FakeSerial().open,
    )
    output.connect()
    with pytest.raises(ValueError, match="univers 0"):
        output.send({1: DmxUniverse(1)})

    with pytest.raises(ValueError, match="40 Hz"):
        DmxInterfaceConfig(
            interface_type=DmxInterfaceType.ENTTEC_DMX_USB_PRO,
            refresh_rate=41,
        )


class FakeSerial:
    def __init__(self) -> None:
        self.is_open = False
        self.settings: dict[str, object] = {}
        self.frames: list[bytes] = []
        self.responses = bytearray()

    def open(self, **settings: object) -> FakeSerial:
        self.settings = settings
        self.is_open = True
        return self

    def write(self, data: bytes) -> int:
        self.frames.append(data)
        return len(data)

    def read(self, size: int) -> bytes:
        result = bytes(self.responses[:size])
        del self.responses[:size]
        return result

    def close(self) -> None:
        self.is_open = False
