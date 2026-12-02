"""Transport DMX512 pour l'interface ENTTEC Open DMX USB."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from time import sleep
from typing import Any, Protocol, cast

from simulator.backend.dmx.models import DmxInterfaceConfig
from simulator.backend.dmx.universe import DmxUniverse

DMX_BAUD_RATE = 250_000
DMX_BREAK_SECONDS = 100e-6
DMX_MARK_AFTER_BREAK_SECONDS = 12e-6
FTDI_VENDOR_ID = 0x0403


class SerialPort(Protocol):
    break_condition: bool

    @property
    def is_open(self) -> bool: ...

    def write(self, data: bytes) -> int: ...

    def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class OpenDmxUsbDevice:
    device: str
    description: str
    serial_number: str | None
    vendor_id: int | None
    product_id: int | None
    ftdi: bool

    def payload(self) -> dict[str, object]:
        return asdict(self)


class OpenDmxUsbOutput:
    """Émet un univers DMX via le convertisseur FTDI de l'Open DMX USB."""

    def __init__(
        self,
        config: DmxInterfaceConfig,
        serial_factory: Callable[..., SerialPort] | None = None,
        sleeper: Callable[[float], None] = sleep,
    ) -> None:
        self.config = config
        self._serial_factory = serial_factory or _serial_port
        self._sleep = sleeper
        self._serial: SerialPort | None = None

    @property
    def connected(self) -> bool:
        return self._serial is not None and self._serial.is_open

    def connect(self) -> None:
        if self.connected:
            return
        if not self.config.usb_device:
            raise ValueError("Sélectionnez une interface Open DMX USB")
        try:
            self._serial = self._serial_factory(
                port=self.config.usb_device,
                baudrate=DMX_BAUD_RATE,
                bytesize=8,
                parity="N",
                stopbits=2,
                write_timeout=1,
            )
        except (OSError, RuntimeError) as error:
            raise OSError(
                f"Impossible d'ouvrir l'interface Open DMX USB "
                f"« {self.config.usb_device} » : {error}"
            ) from error

    def send(self, universes: Mapping[int, DmxUniverse]) -> int:
        if not self.connected or self._serial is None:
            raise RuntimeError("La sortie Open DMX USB n'est pas connectée")
        unsupported = set(universes) - {0}
        if unsupported:
            raise ValueError("Open DMX USB ne prend en charge que l'univers 0")
        universe = universes.get(0, DmxUniverse(0))
        self._serial.break_condition = True
        self._sleep(DMX_BREAK_SECONDS)
        self._serial.break_condition = False
        self._sleep(DMX_MARK_AFTER_BREAK_SECONDS)
        return self._serial.write(b"\x00" + universe.snapshot())

    def blackout(self, universe_numbers: set[int]) -> int:
        if universe_numbers - {0}:
            raise ValueError("Open DMX USB ne prend en charge que l'univers 0")
        return self.send({0: DmxUniverse(0)})

    def disconnect(self) -> None:
        if self._serial is not None:
            self._serial.close()
            self._serial = None


def list_open_dmx_usb_devices(
    port_provider: Callable[[], Iterable[Any]] | None = None,
) -> list[OpenDmxUsbDevice]:
    """Liste les ports série, avec les interfaces FTDI en premier."""

    if port_provider is None:
        from serial.tools.list_ports import comports  # type: ignore[import-untyped]

        port_provider = comports
    devices = [
        OpenDmxUsbDevice(
            device=port.device,
            description=port.description or port.device,
            serial_number=port.serial_number,
            vendor_id=port.vid,
            product_id=port.pid,
            ftdi=port.vid == FTDI_VENDOR_ID,
        )
        for port in port_provider()
    ]
    return sorted(devices, key=lambda item: (not item.ftdi, item.device))


def require_ftdi_usb_device(
    device_path: str,
    port_provider: Callable[[], Iterable[Any]] | None = None,
) -> OpenDmxUsbDevice:
    """Vérifie que le port sélectionné existe et repose sur une puce FTDI."""

    device = next(
        (
            item
            for item in list_open_dmx_usb_devices(port_provider)
            if item.device == device_path
        ),
        None,
    )
    if device is None:
        raise ValueError(f"Le périphérique USB « {device_path} » est introuvable")
    if not device.ftdi:
        raise ValueError(
            f"Le périphérique « {device.description} » n'est pas compatible FTDI"
        )
    return device


def _serial_port(**settings: object) -> SerialPort:
    try:
        from serial import Serial  # type: ignore[import-untyped]
    except ImportError as error:
        raise RuntimeError(
            "Le pilote logiciel Open DMX USB (pyserial) n'est pas installé"
        ) from error
    return cast(SerialPort, Serial(**settings))
