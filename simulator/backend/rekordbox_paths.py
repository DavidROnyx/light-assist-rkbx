"""Détection multiplateforme des bases Rekordbox et Rekordbox Lighting."""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class RekordboxPaths:
    platform: str
    lighting_directory: Path | None = None
    macro_database: Path | None = None
    user_database: Path | None = None
    fixture_database: Path | None = None
    installation_directory: Path | None = None
    lighting_archive: Path | None = None

    @property
    def complete(self) -> bool:
        return all(
            path is not None and path.is_file()
            for path in (
                self.macro_database,
                self.user_database,
                self.fixture_database,
            )
        )

    def payload(self) -> dict[str, object]:
        return {
            "platform": self.platform,
            "complete": self.complete,
            "lighting_directory": _text(self.lighting_directory),
            "macro_database": _text(self.macro_database),
            "user_database": _text(self.user_database),
            "fixture_database": _text(self.fixture_database),
            "installation_directory": _text(self.installation_directory),
            "lighting_archive": _text(self.lighting_archive),
        }


def detect_rekordbox_paths(
    *,
    platform: str | None = None,
    environment: dict[str, str] | None = None,
    home: Path | None = None,
) -> RekordboxPaths:
    """Détecte les bases actives avant les ressources livrées avec Rekordbox."""

    platform = platform or sys.platform
    environment = environment or dict(os.environ)
    home = home or Path.home()
    if platform == "win32":
        return _detect_windows(environment, home)
    return _detect_macos(home)


def _detect_macos(home: Path) -> RekordboxPaths:
    candidates = [
        home / "Library/Application Support/Pioneer/rekordbox6/LightingDB",
        home / "Library/Application Support/Pioneer/rekordbox/LightingDB",
    ]
    lighting = _best_lighting_directory(candidates)
    return RekordboxPaths(
        platform="macOS",
        lighting_directory=lighting,
        macro_database=_existing(lighting, "macro.db3"),
        user_database=_existing(lighting, "user.db3"),
        fixture_database=(
            _existing(lighting, "master.db3")
            or _existing(lighting, "master.db")
        ),
    )


def _detect_windows(environment: dict[str, str], home: Path) -> RekordboxPaths:
    app_data = Path(environment.get("APPDATA", home / "AppData/Roaming"))
    lighting = _best_lighting_directory(
        [
            app_data / "Pioneer/rekordbox6/LightingDB",
            app_data / "Pioneer/rekordbox/LightingDB",
        ]
    )
    program_files = Path(environment.get("ProgramFiles", r"C:\Program Files"))
    installations = [
        *program_files.glob("rekordbox/rekordbox *"),
        *program_files.glob("Pioneer/rekordbox *"),
    ]
    installation = max(installations, key=_version_key, default=None)
    fixture_database = (
        _existing(lighting, "master.db3")
        or _existing(lighting, "master.db")
        or _existing(installation, "master.db")
        or _existing(installation, "master.db3")
    )
    return RekordboxPaths(
        platform="Windows",
        lighting_directory=lighting,
        macro_database=_existing(lighting, "macro.db3"),
        user_database=_existing(lighting, "user.db3"),
        fixture_database=fixture_database,
        installation_directory=installation,
        lighting_archive=_existing(installation, "LIGHTING_DB.zip"),
    )


def _best_lighting_directory(candidates: list[Path]) -> Path | None:
    existing = [path for path in candidates if path.is_dir()]
    if not existing:
        return None
    return max(
        existing,
        key=lambda path: sum((path / name).is_file() for name in (
            "macro.db3", "user.db3", "master.db3", "master.db"
        )),
    )


def _version_key(path: Path) -> tuple[int, ...]:
    matches = re.findall(r"\d+", path.name)
    return tuple(int(value) for value in matches) or (0,)


def _existing(directory: Path | None, name: str) -> Path | None:
    if directory is None:
        return None
    path = directory / name
    return path if path.is_file() else None


def _text(path: Path | None) -> str | None:
    return str(path) if path is not None else None
