"""Récepteur OSC/UDP minimal pour les messages produits par rkbx_link."""

from __future__ import annotations

import socket
import struct
import threading
from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC, datetime


def _osc_string(data: bytes, offset: int) -> tuple[str, int]:
    end = data.index(0, offset)
    value = data[offset:end].decode("utf-8", errors="replace")
    return value, (end + 4) & ~3


def decode_osc_message(data: bytes) -> tuple[str, list[object]]:
    """Décode les types OSC utilisés par rkbx_link (float/int/string/bool)."""

    address, offset = _osc_string(data, 0)
    tags, offset = _osc_string(data, offset)
    values: list[object] = []
    for tag in tags.removeprefix(","):
        if tag == "f":
            values.append(struct.unpack_from(">f", data, offset)[0])
            offset += 4
        elif tag == "i":
            values.append(struct.unpack_from(">i", data, offset)[0])
            offset += 4
        elif tag == "s":
            value, offset = _osc_string(data, offset)
            values.append(value)
        elif tag in {"T", "F"}:
            values.append(tag == "T")
        else:
            raise ValueError(f"Type OSC non pris en charge: {tag}")
    return address, values


class OscReceiver:
    def __init__(
        self, on_message: Callable[[str, list[object]], None] | None = None
    ) -> None:
        self.on_message = on_message
        self._socket: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._messages: OrderedDict[str, dict[str, object]] = OrderedDict()
        self.host = "127.0.0.1"
        self.port = 4460
        self.error: str | None = None

    def start(self, host: str, port: int) -> None:
        self.stop()
        self.host, self.port, self.error = host, port, None
        receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        receiver.settimeout(0.25)
        try:
            receiver.bind((host, port))
        except OSError as error:
            receiver.close()
            self.error = str(error)
            return
        self._socket = receiver
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="osc-receiver", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._socket is not None:
            self._socket.close()
            self._socket = None
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=0.5)
        self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set() and self._socket is not None:
            try:
                packet, peer = self._socket.recvfrom(65535)
                address, values = decode_osc_message(packet)
                self._messages[address] = {
                    "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
                    "source": f"{peer[0]}:{peer[1]}",
                    "address": address,
                    "values": values,
                }
                self._messages.move_to_end(address, last=False)
                while len(self._messages) > 250:
                    self._messages.popitem(last=True)
                if self.on_message is not None:
                    self.on_message(address, values)
            except TimeoutError:
                continue
            except (OSError, ValueError, IndexError, struct.error) as error:
                if not self._stop.is_set():
                    self.error = str(error)

    def status(self) -> dict[str, object]:
        return {
            "listening": self._socket is not None,
            "host": self.host,
            "port": self.port,
            "error": self.error,
            "messages": list(self._messages.values()),
        }
