"""Persistance de la configuration d'interface DMX."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from simulator.backend.dmx.models import DmxInterfaceConfig, DmxInterfaceType
from simulator.backend.dmx.storage import write_json_atomic


class DmxInterfaceStore:
    """Charge et sauvegarde une sortie toujours désactivée par défaut."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.config = self.load()

    def load(self) -> DmxInterfaceConfig:
        if not self.path.is_file():
            return DmxInterfaceConfig()
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            return interface_config_from_payload(payload)
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            return DmxInterfaceConfig()

    def save(self, config: DmxInterfaceConfig) -> DmxInterfaceConfig:
        payload = asdict(config)
        payload["interface_type"] = config.interface_type.value
        write_json_atomic(self.path, payload)
        self.config = config
        return config


def interface_config_from_payload(payload: dict[str, Any]) -> DmxInterfaceConfig:
    """Construit une configuration stricte depuis son contrat JSON."""

    values = dict(payload)
    values["interface_type"] = DmxInterfaceType(
        values.get("interface_type", DmxInterfaceType.DISABLED)
    )
    return DmxInterfaceConfig(**values)
