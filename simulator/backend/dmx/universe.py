"""Tampon déterministe d'un univers DMX512."""

from __future__ import annotations

DMX_CHANNEL_COUNT = 512


class DmxUniverse:
    """Valeurs huit bits adressées publiquement de 1 à 512."""

    def __init__(self, universe: int, values: bytes | bytearray | None = None) -> None:
        if universe < 0:
            raise ValueError("L'univers DMX doit être positif ou nul")
        self.universe = universe
        self._values = bytearray(values or DMX_CHANNEL_COUNT)
        if len(self._values) != DMX_CHANNEL_COUNT:
            raise ValueError("Un univers DMX contient exactement 512 canaux")

    def set(self, address: int, value: int) -> None:
        if not 1 <= address <= DMX_CHANNEL_COUNT:
            raise ValueError("L'adresse DMX doit être comprise entre 1 et 512")
        if not 0 <= value <= 255:
            raise ValueError("Une valeur DMX doit être comprise entre 0 et 255")
        self._values[address - 1] = value

    def get(self, address: int) -> int:
        if not 1 <= address <= DMX_CHANNEL_COUNT:
            raise ValueError("L'adresse DMX doit être comprise entre 1 et 512")
        return self._values[address - 1]

    def snapshot(self) -> bytes:
        return bytes(self._values)

    def blackout(self) -> None:
        self._values[:] = bytes(DMX_CHANNEL_COUNT)
