"""Choix et migration de la racine persistante de l'application."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from simulator.backend.runtime_paths import ApplicationDataPaths, default_data_directory


class ApplicationStorageManager:
    def __init__(self, current_root: Path, location_path: Path) -> None:
        self.current_root = current_root.expanduser().resolve()
        self.location_path = location_path.expanduser().resolve()

    def status(self) -> dict[str, object]:
        return {
            "current_root": str(self.current_root),
            "default_root": str(default_data_directory()),
            "custom": self.current_root != default_data_directory().resolve(),
            "restart_required": False,
        }

    def migrate(self, destination: Path) -> dict[str, object]:
        target = destination.expanduser().resolve()
        if target == self.current_root:
            return self.status()
        if self.current_root in target.parents or target in self.current_root.parents:
            raise ValueError("La nouvelle racine ne peut pas contenir l'ancienne, ni inversement")
        if target.exists() and any(target.iterdir()):
            raise ValueError("Le nouveau répertoire de données doit être vide")
        target.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copytree(self.current_root, target, dirs_exist_ok=True)
            ApplicationDataPaths(target).initialise()
            self._save_location(target)
        except Exception:
            # La racine active reste inchangée tant que la copie et le pointeur
            # n'ont pas tous deux abouti. Le dossier partiel reste inspectable.
            raise
        return {
            **self.status(),
            "selected_root": str(target),
            "restart_required": True,
        }

    def _save_location(self, target: Path) -> None:
        self.location_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.location_path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({"data_root": str(target)}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.location_path)


def configured_data_directory(location_path: Path | None = None) -> Path:
    pointer = location_path or default_data_directory().parent / "storage-location.json"
    if not pointer.is_file():
        return default_data_directory()
    try:
        payload = json.loads(pointer.read_text(encoding="utf-8"))
        configured = Path(payload["data_root"]).expanduser()
        if configured.is_dir():
            return configured
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        pass
    return default_data_directory()
