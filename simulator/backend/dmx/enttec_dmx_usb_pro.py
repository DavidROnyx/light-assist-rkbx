"""Transport DMX512 pour l'interface DMX USB Pro."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Protocol, cast

from simulator.backend.dmx.models import DmxInterfaceConfig
from simulator.backend.dmx.universe import DmxUniverse

PRO_BAUD_RATE = 57_600
PRO_START_OF_MESSAGE = 0x7E
PRO_GET_WIDGET_PARAMETERS_LABEL = 3
PRO_SEND_DMX_LABEL = 6
PRO_END_OF_MESSAGE = 0xE7


class SerialPort(Protocol):
    @property
    def is_open(self) -> bool: ...

    def write(self, data: bytes) -> int: ...

    def read(self, size: int) -> bytes: ...

    def close(self) -> None: ...


class EnttecDmxUsbProOutput:
    """Émet l'univers zéro avec le protocole série encadré ENTTEC."""

    def __init__(
        self,
        config: DmxInterfaceConfig,
        serial_factory: Callable[..., SerialPort] | None = None,
    ) -> None:
        self.config = config
        self._serial_factory = serial_factory or _serial_port
        self._serial: SerialPort | None = None

    @property
    def connected(self) -> bool:
        return self._serial is not None and self._serial.is_open

    def connect(self) -> None:
        if self.connected:
            return
        if not self.config.usb_device:
            raise ValueError("Sélectionnez une interface DMX USB Pro")
        try:
            self._serial = self._serial_factory(
                port=self.config.usb_device,
                baudrate=PRO_BAUD_RATE,
                bytesize=8,
                parity="N",
                stopbits=1,
                timeout=1,
                write_timeout=1,
            )
        except (OSError, RuntimeError) as error:
            raise OSError(
                "Impossible d'ouvrir l'interface DMX USB Pro "
                f"« {self.config.usb_device} » : {error}"
            ) from error

    def verify_protocol(self) -> str:
        """Interroge le widget et retourne sa version de firmware."""

        if not self.connected or self._serial is None:
            raise RuntimeError("La sortie DMX USB Pro n'est pas connectée")
        request = bytes(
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
        self._serial.write(request)
        header = self._read_exactly(4)
        if (
            len(header) != 4
            or header[0] != PRO_START_OF_MESSAGE
            or header[1] != PRO_GET_WIDGET_PARAMETERS_LABEL
        ):
            raise RuntimeError(
                "Le périphérique ne répond pas comme une interface DMX USB Pro"
            )
        payload_size = header[2] | header[3] << 8
        payload = self._read_exactly(payload_size)
        end = self._read_exactly(1)
        if len(payload) < 5 or end != bytes((PRO_END_OF_MESSAGE,)):
            raise RuntimeError("La réponse du périphérique DMX USB Pro est incomplète")
        return f"{payload[1]}.{payload[0]}"

    def _read_exactly(self, size: int) -> bytes:
        assert self._serial is not None
        result = bytearray()
        while len(result) < size:
            chunk = self._serial.read(size - len(result))
            if not chunk:
                break
            result.extend(chunk)
        return bytes(result)

    def send(self, universes: Mapping[int, DmxUniverse]) -> int:
        if not self.connected or self._serial is None:
            raise RuntimeError("La sortie DMX USB Pro n'est pas connectée")
        unsupported = set(universes) - {0}
        if unsupported:
            raise ValueError("DMX USB Pro ne prend en charge que l'univers 0")
        universe = universes.get(0, DmxUniverse(0))
        payload = b"\x00" + universe.snapshot()
        frame = (
            bytes(
                (
                    PRO_START_OF_MESSAGE,
                    PRO_SEND_DMX_LABEL,
                    len(payload) & 0xFF,
                    len(payload) >> 8,
                )
            )
            + payload
            + bytes((PRO_END_OF_MESSAGE,))
        )
        return self._serial.write(frame)

    def blackout(self, universe_numbers: set[int]) -> int:
        if universe_numbers - {0}:
            raise ValueError("DMX USB Pro ne prend en charge que l'univers 0")
        return self.send({0: DmxUniverse(0)})

    def disconnect(self) -> None:
        if self._serial is not None:
            self._serial.close()
            self._serial = None


def _serial_port(**settings: object) -> SerialPort:
    try:
        from serial import Serial  # type: ignore[import-untyped]
    except ImportError as error:
        raise RuntimeError(
            "Le pilote logiciel DMX USB Pro (pyserial) n'est pas installé"
        ) from error
    return cast(SerialPort, Serial(**settings))
