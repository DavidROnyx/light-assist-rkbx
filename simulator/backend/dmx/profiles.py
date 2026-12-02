"""Import local et normalisation des profils Open Fixture Library."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from simulator.backend.dmx.models import FixtureMode, FixtureProfile
from simulator.backend.dmx.storage import write_json_atomic

_SAFE_KEY = re.compile(r"[^a-z0-9_-]+")


class FixtureProfileRepository:
    """Conserve les sources OFL et expose une vue normalisée déterministe."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def profiles(self) -> tuple[FixtureProfile, ...]:
        if not self.root.is_dir():
            return ()
        profiles: list[FixtureProfile] = []
        for path in sorted(self.root.glob("*/*.json")):
            try:
                profiles.append(self._normalise(path, self._read(path)))
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return tuple(profiles)

    def get(self, profile_id: str) -> FixtureProfile | None:
        return next(
            (
                profile
                for profile in self.profiles()
                if profile.profile_id == profile_id
            ),
            None,
        )

    def import_file(
        self,
        source: Path,
        *,
        manufacturer_key: str | None = None,
        fixture_key: str | None = None,
    ) -> FixtureProfile:
        payload = self._read(source)
        return self.import_payload(
            payload,
            manufacturer_key=manufacturer_key or source.parent.name,
            fixture_key=fixture_key or source.stem,
        )

    def import_payload(
        self,
        payload: dict[str, Any],
        *,
        manufacturer_key: str,
        fixture_key: str,
    ) -> FixtureProfile:
        manufacturer = _key(manufacturer_key, "fabricant")
        fixture = _key(fixture_key, "fixture")
        destination = self.root / manufacturer / f"{fixture}.json"
        profile = self._normalise(destination, payload)
        write_json_atomic(destination, payload)
        return profile

    @staticmethod
    def _read(path: Path) -> dict[str, Any]:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Un profil OFL doit être un objet JSON")
        return payload

    def _normalise(self, path: Path, payload: dict[str, Any]) -> FixtureProfile:
        name = str(payload.get("name", "")).strip()
        if not name:
            raise ValueError("Le profil OFL ne contient pas de nom")
        modes_payload = payload.get("modes")
        if not isinstance(modes_payload, list) or not modes_payload:
            raise ValueError("Le profil OFL ne contient aucun mode DMX")
        modes: list[FixtureMode] = []
        warnings: list[str] = []
        for raw_mode in modes_payload:
            if not isinstance(raw_mode, dict):
                raise ValueError("Un mode OFL doit être un objet")
            mode_name = str(raw_mode.get("name", "")).strip()
            channels = raw_mode.get("channels")
            if not mode_name or not isinstance(channels, list) or not channels:
                raise ValueError("Un mode OFL doit avoir un nom et des canaux")
            normalised_channels: list[str | None] = []
            for channel in channels:
                if channel is None:
                    normalised_channels.append(None)
                elif isinstance(channel, str):
                    normalised_channels.append(channel)
                else:
                    normalised_channels.append(str(channel))
                    warnings.append(
                        f"Canal complexe conservé sous forme textuelle dans {mode_name}"
                    )
            modes.append(
                FixtureMode(
                    name=mode_name,
                    short_name=str(raw_mode.get("shortName", mode_name)).strip(),
                    channels=tuple(normalised_channels),
                )
            )
        manufacturer_key = path.parent.name
        fixture_key = path.stem
        manufacturer = str(
            payload.get("manufacturer", manufacturer_key.replace("-", " ").title())
        )
        categories = payload.get("categories", ())
        if not isinstance(categories, list):
            categories = ()
            warnings.append("Catégories OFL ignorées car leur format est invalide")
        return FixtureProfile(
            profile_id=f"{manufacturer_key}/{fixture_key}",
            manufacturer=manufacturer,
            model=name,
            categories=tuple(str(item) for item in categories),
            modes=tuple(modes),
            source_file=str(path),
            warnings=tuple(dict.fromkeys(warnings)),
        )


def _key(value: str, label: str) -> str:
    key = _SAFE_KEY.sub("-", value.strip().lower()).strip("-")
    if not key:
        raise ValueError(f"La clé {label} est vide ou invalide")
    return key
