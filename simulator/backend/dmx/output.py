"""Contrats de sortie DMX et transport Art-Net UDP."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Mapping
from typing import Protocol

from simulator.backend.dmx.artnet import encode_artdmx
from simulator.backend.dmx.models import DmxInterfaceConfig
from simulator.backend.dmx.universe import DmxUniverse


class DatagramSocket(Protocol):
    def setsockopt(self, level: int, option: int, value: int) -> None: ...

    def sendto(self, data: bytes, address: tuple[str, int]) -> int: ...

    def close(self) -> None: ...


class ArtNetOutput:
    """Émet explicitement les univers en ArtDmx unicast ou broadcast."""

    def __init__(
        self,
        config: DmxInterfaceConfig,
        socket_factory: Callable[[], DatagramSocket] | None = None,
    ) -> None:
        self.config = config
        self._socket_factory = socket_factory or _udp_socket
        self._socket: DatagramSocket | None = None
        self._sequence = 0

    @property
    def connected(self) -> bool:
        return self._socket is not None

    def connect(self) -> None:
        if self.connected:
            return
        _validate_destination(self.config.artnet_host, self.config.artnet_broadcast)
        transport = self._socket_factory()
        if self.config.artnet_broadcast:
            transport.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self._socket = transport

    def send(self, universes: Mapping[int, DmxUniverse]) -> int:
        if self._socket is None:
            raise RuntimeError("La sortie Art-Net n'est pas connectée")
        self._sequence = self._sequence % 255 + 1
        sent = 0
        base_address = (
            self.config.artnet_net << 8
            | self.config.artnet_subnet << 4
            | self.config.artnet_universe
        )
        for universe_number, universe in sorted(universes.items()):
            port_address = base_address + universe_number
            packet = encode_artdmx(
                universe.snapshot(),
                port_address=port_address,
                sequence=self._sequence,
            )
            sent += self._socket.sendto(
                packet,
                (self.config.artnet_host, self.config.artnet_port),
            )
        return sent

    def blackout(self, universe_numbers: set[int]) -> int:
        universes = {number: DmxUniverse(number) for number in universe_numbers}
        return self.send(universes)

    def disconnect(self) -> None:
        if self._socket is not None:
            self._socket.close()
            self._socket = None


def _udp_socket() -> socket.socket:
    return socket.socket(socket.AF_INET, socket.SOCK_DGRAM)


def _validate_destination(host: str, broadcast: bool) -> None:
    try:
        address = ipaddress.ip_address(host)
    except ValueError as error:
        raise ValueError("L'adresse Art-Net doit être une adresse IPv4") from error
    if address.version != 4:
        raise ValueError("Art-Net IPv6 n'est pas pris en charge")
    if address.is_unspecified:
        raise ValueError("L'adresse Art-Net ne peut pas être 0.0.0.0")
    if broadcast and not (
        str(address) == "255.255.255.255" or str(address).endswith(".255")
    ):
        raise ValueError(
            "Le mode broadcast exige une adresse de diffusion se terminant par .255"
        )
