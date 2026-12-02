"""Tests de l'encodage Art-Net sans accès réseau."""

from __future__ import annotations

import pytest

from simulator.backend.dmx.artnet import encode_artdmx
from simulator.backend.dmx.models import DmxInterfaceConfig, DmxInterfaceType
from simulator.backend.dmx.output import ArtNetOutput
from simulator.backend.dmx.universe import DmxUniverse


def test_encodes_an_artdmx_packet_with_linear_port_address() -> None:
    packet = encode_artdmx(
        bytes((1, 2, 3, 4)),
        port_address=0x1234,
        sequence=7,
    )

    assert packet[:8] == b"Art-Net\x00"
    assert packet[8:10] == b"\x00\x50"
    assert packet[10:12] == b"\x00\x0e"
    assert packet[12:18] == bytes((7, 0, 0x34, 0x12, 0, 4))
    assert packet[18:] == bytes((1, 2, 3, 4))


def test_artdmx_pads_an_odd_payload_and_validates_limits() -> None:
    packet = encode_artdmx(bytes((1, 2, 3)), port_address=0)
    assert packet[16:18] == b"\x00\x04"
    assert packet[18:] == bytes((1, 2, 3, 0))

    with pytest.raises(ValueError):
        encode_artdmx(b"\x00", port_address=0)
    with pytest.raises(ValueError):
        encode_artdmx(bytes(514), port_address=0)


def test_dmx_universe_addresses_channels_from_one_to_512() -> None:
    universe = DmxUniverse(0)
    universe.set(1, 12)
    universe.set(512, 240)

    assert universe.get(1) == 12
    assert universe.get(512) == 240
    assert len(universe.snapshot()) == 512

    universe.blackout()
    assert not any(universe.snapshot())


def test_artnet_output_sends_universes_in_order_and_can_blackout() -> None:
    transport = FakeSocket()
    output = ArtNetOutput(
        DmxInterfaceConfig(
            interface_type=DmxInterfaceType.ARTNET,
            artnet_host="192.168.1.50",
            artnet_port=6454,
            artnet_net=1,
            artnet_subnet=2,
            artnet_universe=3,
        ),
        socket_factory=lambda: transport,
    )
    first = DmxUniverse(0)
    first.set(1, 255)
    second = DmxUniverse(1)
    second.set(2, 128)

    output.connect()
    output.send({1: second, 0: first})

    assert output.connected
    assert len(transport.datagrams) == 2
    assert transport.datagrams[0][0][14:16] == bytes((0x23, 0x01))
    assert transport.datagrams[0][0][18] == 255
    assert transport.datagrams[1][0][14:16] == bytes((0x24, 0x01))
    assert transport.datagrams[1][0][19] == 128
    assert transport.datagrams[0][1] == ("192.168.1.50", 6454)

    output.blackout({0, 1})
    assert not any(transport.datagrams[-1][0][18:])
    output.disconnect()
    assert transport.closed
    assert not output.connected


def test_artnet_broadcast_requires_a_broadcast_destination() -> None:
    output = ArtNetOutput(
        DmxInterfaceConfig(
            interface_type=DmxInterfaceType.ARTNET,
            artnet_host="192.168.1.20",
            artnet_broadcast=True,
        ),
        socket_factory=FakeSocket,
    )

    with pytest.raises(ValueError, match="broadcast"):
        output.connect()


class FakeSocket:
    def __init__(self) -> None:
        self.datagrams: list[tuple[bytes, tuple[str, int]]] = []
        self.options: list[tuple[int, int, int]] = []
        self.closed = False

    def setsockopt(self, level: int, option: int, value: int) -> None:
        self.options.append((level, option, value))

    def sendto(self, data: bytes, address: tuple[str, int]) -> int:
        self.datagrams.append((data, address))
        return len(data)

    def close(self) -> None:
        self.closed = True
