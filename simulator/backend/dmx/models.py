"""Modèles persistants du module DMX."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

DMX_SCHEMA_VERSION = 1


class DmxInterfaceType(StrEnum):
    """Interfaces proposées sans activer implicitement une sortie."""

    DISABLED = "disabled"
    ARTNET = "artnet"
    OPEN_DMX_USB = "open_dmx_usb"
    ENTTEC_DMX_USB_PRO = "enttec_dmx_usb_pro"


@dataclass(frozen=True, slots=True)
class DmxInterfaceConfig:
    """Configuration versionnée de l'interface active."""

    schema_version: int = DMX_SCHEMA_VERSION
    interface_type: DmxInterfaceType = DmxInterfaceType.DISABLED
    enabled: bool = False
    refresh_rate: int = 30
    artnet_host: str = "127.0.0.1"
    artnet_port: int = 6454
    artnet_broadcast: bool = False
    artnet_net: int = 0
    artnet_subnet: int = 0
    artnet_universe: int = 0
    usb_device: str | None = None

    def __post_init__(self) -> None:
        if self.schema_version != DMX_SCHEMA_VERSION:
            raise ValueError("Version de configuration DMX non prise en charge")
        if not 1 <= self.refresh_rate <= 44:
            raise ValueError("La cadence DMX doit être comprise entre 1 et 44 Hz")
        if (
            self.interface_type
            in {
                DmxInterfaceType.OPEN_DMX_USB,
                DmxInterfaceType.ENTTEC_DMX_USB_PRO,
            }
            and self.refresh_rate > 40
        ):
            raise ValueError(
                "La cadence de l'interface DMX USB doit être comprise entre 1 et 40 Hz"
            )
        if not 1 <= self.artnet_port <= 65535:
            raise ValueError("Le port Art-Net doit être compris entre 1 et 65535")
        if not 0 <= self.artnet_net <= 127:
            raise ValueError("Art-Net Net doit être compris entre 0 et 127")
        if not 0 <= self.artnet_subnet <= 15:
            raise ValueError("Art-Net Sub-Net doit être compris entre 0 et 15")
        if not 0 <= self.artnet_universe <= 15:
            raise ValueError("Art-Net Universe doit être compris entre 0 et 15")
        if self.enabled and self.interface_type is DmxInterfaceType.DISABLED:
            raise ValueError("Une interface désactivée ne peut pas être activée")


@dataclass(frozen=True, slots=True)
class FixtureMode:
    """Mode DMX normalisé d'un profil OFL."""

    name: str
    short_name: str
    channels: tuple[str | None, ...]

    @property
    def channel_count(self) -> int:
        return len(self.channels)


@dataclass(frozen=True, slots=True)
class FixtureProfile:
    """Vue normalisée minimale d'un fichier Open Fixture Library."""

    profile_id: str
    manufacturer: str
    model: str
    categories: tuple[str, ...]
    modes: tuple[FixtureMode, ...]
    source_file: str
    warnings: tuple[str, ...] = ()

    def mode(self, name: str) -> FixtureMode | None:
        return next(
            (
                mode
                for mode in self.modes
                if mode.name == name or mode.short_name == name
            ),
            None,
        )


@dataclass(frozen=True, slots=True)
class PatchEntry:
    """Association d'une fixture logique avec un appareil physique."""

    entry_id: str
    fixture_id: str
    profile_id: str
    mode: str
    universe: int
    address: int
    channel_count: int
    enabled: bool = True
    gobo_images: dict[str, str] = field(default_factory=dict)
    gobo_apply_to_identical: bool = False
    fixture_label: str | None = None

    @property
    def last_address(self) -> int:
        return self.address + self.channel_count - 1

    def __post_init__(self) -> None:
        for name, value in (
            ("entry_id", self.entry_id),
            ("fixture_id", self.fixture_id),
            ("profile_id", self.profile_id),
            ("mode", self.mode),
        ):
            if not value.strip():
                raise ValueError(f"{name} ne peut pas être vide")
        if self.universe < 0:
            raise ValueError("L'univers doit être positif ou nul")
        if not 1 <= self.address <= 512:
            raise ValueError("L'adresse DMX doit être comprise entre 1 et 512")
        if self.channel_count < 1:
            raise ValueError("Le nombre de canaux doit être positif")
        if self.last_address > 512:
            raise ValueError("La plage DMX dépasse le canal 512")
        for key, filename in self.gobo_images.items():
            parts = key.split(":")
            if len(parts) != 2 or not all(
                part.isdigit() and int(part) > 0 for part in parts
            ):
                raise ValueError(f"Emplacement de gobo invalide: {key}")
            if not filename or "/" in filename or "\\" in filename:
                raise ValueError(f"Nom d'image de gobo invalide: {filename}")


@dataclass(frozen=True, slots=True)
class PatchProfile:
    """Patch complet sérialisé dans le schéma courant."""

    schema_version: int = DMX_SCHEMA_VERSION
    entries: tuple[PatchEntry, ...] = field(default_factory=tuple)
