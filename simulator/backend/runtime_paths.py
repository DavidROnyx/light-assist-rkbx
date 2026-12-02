"""Chemins persistants et inscriptibles selon la plateforme d'exécution."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

APP_SUPPORT_DIRECTORY = "LightAssistRKBX"
DATA_DIRECTORY = "Data"
STORAGE_VERSION = 1


@dataclass(frozen=True)
class ApplicationDataPaths:
    """Arborescence persistante appartenant à l'utilisateur."""

    root: Path

    @property
    def manifest(self) -> Path:
        return self.root / "manifest.json"

    @property
    def config(self) -> Path:
        return self.root / "config"

    @property
    def imports(self) -> Path:
        return self.root / "imports"

    @property
    def exports(self) -> Path:
        return self.root / "exports"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def cache(self) -> Path:
        return self.root / "cache"

    def initialise(self) -> None:
        for path in (
            self.config / "dmx",
            self.config / "assets" / "gobos",
            self.config / "assets" / "palettes",
            self.config / "assets" / "fixtures",
            self.imports / "rekordbox",
            self.imports / "xml",
            self.exports / "rekordbox",
            self.exports / "xml",
            self.backups,
            self.logs,
            self.cache,
        ):
            path.mkdir(parents=True, exist_ok=True)
        now = datetime.now(UTC).isoformat()
        if self.manifest.exists():
            payload = json.loads(self.manifest.read_text(encoding="utf-8"))
            payload["last_opened_at"] = now
        else:
            payload = {
                "application": "Light Assist RKBX",
                "storage_version": STORAGE_VERSION,
                "created_at": now,
                "last_opened_at": now,
            }
        temporary = self.manifest.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.manifest)


def default_data_directory(**kwargs: object) -> Path:
    return user_support_directory(**kwargs) / DATA_DIRECTORY


def user_support_directory(
    *,
    platform: str | None = None,
    environment: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    """Retourne le dossier des données modifiables, sans dépendre du bundle.

    Windows natif utilise ``LOCALAPPDATA``. macOS utilise Application Support.
    Linux, y compris WSL, respecte ``XDG_DATA_HOME`` avec un repli standard
    sous ``~/.local/share``.
    """

    current_platform = platform or sys.platform
    current_environment = environment if environment is not None else os.environ
    current_home = home or Path.home()
    if current_platform == "win32":
        local_app_data = current_environment.get("LOCALAPPDATA")
        base = (
            Path(local_app_data)
            if local_app_data
            else current_home / "AppData" / "Local"
        )
    elif current_platform == "darwin":
        base = current_home / "Library" / "Application Support"
    else:
        xdg_data_home = current_environment.get("XDG_DATA_HOME")
        base = (
            Path(xdg_data_home)
            if xdg_data_home
            else current_home / ".local" / "share"
        )
    return base / APP_SUPPORT_DIRECTORY
