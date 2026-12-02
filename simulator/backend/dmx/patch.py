"""Validation, adressage automatique et persistance du patch DMX."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Any

from simulator.backend.dmx.models import (
    DMX_SCHEMA_VERSION,
    DmxInterfaceType,
    PatchEntry,
    PatchProfile,
)
from simulator.backend.dmx.profiles import FixtureProfileRepository
from simulator.backend.dmx.storage import write_json_atomic


def patch_entry_display_names(patch: PatchProfile) -> dict[str, str]:
    """Construit un nom court unique pour chaque appareil physique."""

    counts = Counter(entry.fixture_id for entry in patch.entries)
    indices: defaultdict[str, int] = defaultdict(int)
    names: dict[str, str] = {}
    for entry in sorted(
        patch.entries,
        key=lambda item: (item.universe, item.address, item.entry_id),
    ):
        if counts[entry.fixture_id] == 1:
            names[entry.entry_id] = entry.fixture_id
            continue
        indices[entry.fixture_id] += 1
        names[entry.entry_id] = f"{entry.fixture_id}#{indices[entry.fixture_id]}"
    return names


def patch_payload(patch: PatchProfile) -> dict[str, object]:
    names = patch_entry_display_names(patch)
    return {
        "schema_version": patch.schema_version,
        "entries": [
            {**asdict(entry), "display_name": names[entry.entry_id]}
            for entry in patch.entries
        ],
    }


class PatchService:
    """Source de vérité du patch physique."""

    def __init__(self, path: Path, profiles: FixtureProfileRepository) -> None:
        self.path = path
        self.profiles = profiles
        self.patch = self.load()

    def load(self) -> PatchProfile:
        if not self.path.is_file():
            return PatchProfile()
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        return patch_from_payload(payload)

    def save(
        self,
        patch: PatchProfile,
        interface_type: DmxInterfaceType = DmxInterfaceType.DISABLED,
    ) -> PatchProfile:
        errors = self.validate(patch, interface_type)
        if errors:
            raise ValueError("; ".join(errors))
        write_json_atomic(
            self.path,
            {
                "schema_version": DMX_SCHEMA_VERSION,
                "entries": [asdict(entry) for entry in patch.entries],
            },
        )
        self.patch = patch
        return patch

    def validate(
        self,
        patch: PatchProfile,
        interface_type: DmxInterfaceType = DmxInterfaceType.DISABLED,
    ) -> tuple[str, ...]:
        errors: list[str] = []
        seen_ids: set[str] = set()
        enabled = [entry for entry in patch.entries if entry.enabled]
        for entry in patch.entries:
            if entry.entry_id in seen_ids:
                errors.append(f"Identifiant de patch dupliqué: {entry.entry_id}")
            seen_ids.add(entry.entry_id)
            profile = self.profiles.get(entry.profile_id)
            if profile is None:
                errors.append(f"Profil OFL indisponible: {entry.profile_id}")
                continue
            mode = profile.mode(entry.mode)
            if mode is None:
                errors.append(f"Mode {entry.mode} absent du profil {entry.profile_id}")
            elif mode.channel_count != entry.channel_count:
                errors.append(
                    f"{entry.entry_id}: {entry.channel_count} canaux au lieu de "
                    f"{mode.channel_count}"
                )
            if (
                interface_type
                in {
                    DmxInterfaceType.OPEN_DMX_USB,
                    DmxInterfaceType.ENTTEC_DMX_USB_PRO,
                }
                and entry.universe != 0
            ):
                name = (
                    "DMX USB Pro"
                    if interface_type is DmxInterfaceType.ENTTEC_DMX_USB_PRO
                    else "Open DMX USB"
                )
                errors.append(f"{name} ne prend en charge que l'univers 0")
        for index, first in enumerate(enabled):
            for second in enabled[index + 1 :]:
                if first.universe != second.universe:
                    continue
                if (
                    first.address <= second.last_address
                    and second.address <= first.last_address
                ):
                    errors.append(
                        f"Chevauchement univers {first.universe}: "
                        f"{first.entry_id} et {second.entry_id}"
                    )
        return tuple(errors)

    def next_address(
        self,
        universe: int,
        channel_count: int,
        patch: PatchProfile | None = None,
    ) -> int:
        if channel_count < 1 or channel_count > 512:
            raise ValueError("Le nombre de canaux doit être compris entre 1 et 512")
        occupied = sorted(
            (entry.address, entry.last_address)
            for entry in (patch or self.patch).entries
            if entry.enabled and entry.universe == universe
        )
        candidate = 1
        for start, end in occupied:
            if candidate + channel_count - 1 < start:
                return candidate
            candidate = max(candidate, end + 1)
        if candidate + channel_count - 1 > 512:
            raise ValueError(f"Aucune plage libre dans l'univers {universe}")
        return candidate


def patch_from_payload(payload: dict[str, Any]) -> PatchProfile:
    """Charge strictement la première version du format de patch."""

    version = int(payload.get("schema_version", DMX_SCHEMA_VERSION))
    if version != DMX_SCHEMA_VERSION:
        raise ValueError(f"Version de patch non prise en charge: {version}")
    entries_payload = payload.get("entries", [])
    if not isinstance(entries_payload, list):
        raise ValueError("entries doit être une liste")
    entries: list[PatchEntry] = []
    for entry_payload in entries_payload:
        migrated = dict(entry_payload)
        migrated.pop("display_name", None)
        migrated.pop("gobo_wheel", None)
        migrated.pop("gobo_slot", None)
        migrated.pop("gobo_pattern", None)
        legacy_apply = migrated.pop("gobo_apply_to_model", False)
        migrated.setdefault("gobo_images", {})
        migrated.setdefault("gobo_apply_to_identical", legacy_apply)
        fixture_label = str(migrated.get("fixture_label") or "")
        fixture_id = str(migrated.get("fixture_id") or "")
        if fixture_label.endswith("(Simple)") and re.match(
            r"^(?:mh|par|bar)-\d+$", fixture_id
        ):
            migrated["fixture_id"] = f"{fixture_id}-simple"
        entries.append(PatchEntry(**migrated))
    return PatchProfile(entries=tuple(entries))
