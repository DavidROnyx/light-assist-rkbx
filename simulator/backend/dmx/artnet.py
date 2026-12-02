"""Encodage pur des paquets Art-Net ArtDmx."""

from __future__ import annotations

ARTNET_ID = b"Art-Net\x00"
ARTDMX_OPCODE = 0x5000
ARTNET_PROTOCOL_VERSION = 14


def encode_artdmx(
    data: bytes,
    *,
    port_address: int,
    sequence: int = 0,
    physical: int = 0,
) -> bytes:
    """Encode un paquet ArtDmx sans effectuer d'accès réseau."""

    if not 2 <= len(data) <= 512:
        raise ValueError("ArtDmx exige entre 2 et 512 octets")
    if len(data) % 2:
        data += b"\x00"
    if not 0 <= port_address <= 0x7FFF:
        raise ValueError("L'adresse de port Art-Net doit tenir sur 15 bits")
    if not 0 <= sequence <= 255 or not 0 <= physical <= 255:
        raise ValueError("Sequence et Physical doivent tenir sur 8 bits")
    net = (port_address >> 8) & 0x7F
    subuni = port_address & 0xFF
    return b"".join(
        (
            ARTNET_ID,
            ARTDMX_OPCODE.to_bytes(2, "little"),
            ARTNET_PROTOCOL_VERSION.to_bytes(2, "big"),
            bytes((sequence, physical, subuni, net)),
            len(data).to_bytes(2, "big"),
            data,
        )
    )
