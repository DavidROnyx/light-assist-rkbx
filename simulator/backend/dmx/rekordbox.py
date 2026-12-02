"""Import en lecture seule de la bibliothèque et du patch Rekordbox Lighting."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from simulator.backend.dmx.models import PatchEntry, PatchProfile
from simulator.backend.dmx.patch import PatchService
from simulator.backend.dmx.profiles import FixtureProfileRepository


@dataclass(frozen=True, slots=True)
class RekordboxImportResult:
    """Résumé d'un patch Rekordbox inspecté ou importé."""

    venue_id: int
    venue_name: str
    fixture_count: int
    profile_count: int
    universe_count: int
    unsupported_fixture_ids: tuple[int, ...]
    patch: PatchProfile


class RekordboxLightingImporter:
    """Convertit master.db3, user.db3 et macro.db3 sans jamais les modifier."""

    def __init__(
        self,
        profiles: FixtureProfileRepository,
        patch_service: PatchService,
    ) -> None:
        self.profiles = profiles
        self.patch_service = patch_service

    def inspect(self, lighting_directory: Path) -> RekordboxImportResult:
        paths = _database_paths(lighting_directory)
        return self.inspect_databases(paths["user"], paths["master"], paths["macro"])

    def inspect_databases(
        self, user_database: Path, fixture_database: Path, macro_database: Path
    ) -> RekordboxImportResult:
        paths = {
            "user": user_database,
            "master": fixture_database,
            "macro": macro_database,
        }
        missing = [path.name for path in paths.values() if not path.is_file()]
        if missing:
            raise ValueError(f"Base(s) Rekordbox introuvable(s): {', '.join(missing)}")
        connection = _open_read_only(paths["user"])
        try:
            connection.execute(
                "ATTACH DATABASE ? AS masterdb", (_uri(paths["master"]),)
            )
            connection.execute("ATTACH DATABASE ? AS macrodb", (_uri(paths["macro"]),))
            connection.execute("PRAGMA query_only = ON")
            venue_id, venue_name = _active_venue(connection)
            macro_names = {
                int(row["id"]): str(row["name"])
                for row in connection.execute(
                    "SELECT id, name FROM macrodb.macro_fixture"
                )
            }
            rows = connection.execute(
                """
                SELECT
                    f.id AS patch_id,
                    f.name AS patched_name,
                    f.fixture_master_id,
                    f.mode_num,
                    f.macro_fixture_id,
                    f.universe_num,
                    f.start_addr,
                    f.offset_x,
                    f.offset_y,
                    f.limit_min_x,
                    f.limit_max_x,
                    f.limit_min_y,
                    f.limit_max_y,
                    f.tilt_reversal,
                    fm.name AS model,
                    fm.identifier AS fixture_identifier,
                    vm.name AS manufacturer,
                    vm.identifier AS manufacturer_identifier,
                    ft.name AS fixture_type,
                    mm.id AS mode_id,
                    mm.name AS mode_name,
                    mm.dmx_num
                FROM fixture f
                JOIN masterdb.fixture_master fm
                    ON fm.id = f.fixture_master_id
                JOIN masterdb.vender_master vm
                    ON vm.id = fm.vender_id
                LEFT JOIN masterdb.fixture_type_master ft
                    ON ft.id = fm.fixture_type_id
                JOIN masterdb.fixture_mode_master mm
                    ON mm.fixture_id = f.fixture_master_id
                    AND mm.mode = f.mode_num
                WHERE f.venue_id = ?
                ORDER BY f.[order], f.id
                """,
                (venue_id,),
            ).fetchall()
            if not rows:
                raise ValueError(f"Le lieu Rekordbox « {venue_name} » est vide")
            profile_ids: set[str] = set()
            unsupported: set[int] = set()
            entries: list[PatchEntry] = []
            for row in rows:
                macro_id = int(row["macro_fixture_id"])
                if macro_id == 999:
                    continue
                profile_id = self._import_profile(connection, row)
                profile_ids.add(profile_id)
                logical_name = macro_names.get(macro_id, "")
                fixture_id = _logical_fixture_id(logical_name, macro_id)
                if fixture_id is None:
                    fixture_id = f"rekordbox-{macro_id}"
                    unsupported.add(macro_id)
                entries.append(
                    PatchEntry(
                        entry_id=f"rekordbox-{venue_id}-{int(row['patch_id'])}",
                        fixture_id=fixture_id,
                        profile_id=profile_id,
                        mode=str(row["mode_name"]),
                        universe=max(0, int(row["universe_num"]) - 1),
                        address=int(row["start_addr"]),
                        channel_count=int(row["dmx_num"]),
                        enabled=fixture_id is not None and macro_id not in unsupported,
                        fixture_label=(
                            logical_name if macro_id != 999 else "No assign"
                        ),
                    )
                )
            patch = PatchProfile(entries=tuple(entries))
            errors = self.patch_service.validate(patch)
            if errors:
                raise ValueError("; ".join(errors))
            return RekordboxImportResult(
                venue_id=venue_id,
                venue_name=venue_name,
                fixture_count=len(entries),
                profile_count=len(profile_ids),
                universe_count=len({entry.universe for entry in entries}),
                unsupported_fixture_ids=tuple(sorted(unsupported)),
                patch=patch,
            )
        except sqlite3.DatabaseError as error:
            raise ValueError(f"Bases Rekordbox illisibles: {error}") from error
        finally:
            connection.close()

    def import_patch(self, lighting_directory: Path) -> RekordboxImportResult:
        result = self.inspect(lighting_directory)
        self.patch_service.save(result.patch)
        return result

    def import_databases(
        self, user_database: Path, fixture_database: Path, macro_database: Path
    ) -> RekordboxImportResult:
        result = self.inspect_databases(
            user_database, fixture_database, macro_database
        )
        self.patch_service.save(result.patch)
        return result

    def _import_profile(
        self,
        connection: sqlite3.Connection,
        fixture: sqlite3.Row,
    ) -> str:
        mode_id = int(fixture["mode_id"])
        channel_rows = connection.execute(
            """
            SELECT ch_num, type, name, default_level, locate_level
            FROM masterdb.fixture_channel_master
            WHERE mode_id = ?
            ORDER BY ch_num
            """,
            (mode_id,),
        ).fetchall()
        if len(channel_rows) != int(fixture["dmx_num"]):
            raise ValueError(
                f"Mode incomplet pour {fixture['manufacturer']} {fixture['model']}"
            )
        capabilities: dict[str, list[dict[str, Any]]] = {}
        for channel in channel_rows:
            positions = connection.execute(
                """
                SELECT function, start_level, end_level, wheel_index,
                       start_level_position, end_level_position, description, color
                FROM masterdb.fixture_position_master
                WHERE mode_id = ? AND channel_num = ?
                ORDER BY start_level, end_level
                """,
                (mode_id, int(channel["ch_num"])),
            ).fetchall()
            capabilities[str(channel["ch_num"])] = [
                dict(position) for position in positions
            ]
        wheels = self._fixture_wheels(
            connection,
            int(fixture["fixture_master_id"]),
        )
        manufacturer_key = str(
            fixture["manufacturer_identifier"] or fixture["manufacturer"]
        )
        fixture_key = (
            f"{fixture['fixture_identifier'] or fixture['fixture_master_id']}"
            f"-mode-{fixture['mode_num']}"
        )
        payload = {
            "name": str(fixture["model"]),
            "manufacturer": str(fixture["manufacturer"]),
            "categories": [str(fixture["fixture_type"] or "Other")],
            "modes": [
                {
                    "name": str(fixture["mode_name"]),
                    "shortName": f"{fixture['dmx_num']}ch",
                    "channels": [str(channel["name"]) for channel in channel_rows],
                }
            ],
            "_rekordbox": {
                "fixture_master_id": int(fixture["fixture_master_id"]),
                "mode_id": mode_id,
                "mode_num": int(fixture["mode_num"]),
                "channels": [
                    {
                        "number": int(channel["ch_num"]),
                        "type": str(channel["type"]),
                        "name": str(channel["name"]),
                        "default_level": int(channel["default_level"]),
                        "locate_level": int(channel["locate_level"]),
                        "capabilities": capabilities[str(channel["ch_num"])],
                    }
                    for channel in channel_rows
                ],
                "wheels": wheels,
            },
        }
        return self.profiles.import_payload(
            payload,
            manufacturer_key=manufacturer_key,
            fixture_key=fixture_key,
        ).profile_id

    def _fixture_wheels(
        self,
        connection: sqlite3.Connection,
        fixture_id: int,
    ) -> dict[str, list[dict[str, Any]]]:
        rows = connection.execute(
            """
            SELECT fs.wheel_index, fs.position, fs.identifier, fs.slot_type,
                   cf.name AS color_name, cf.color
            FROM masterdb.fixture_slot_master fs
            LEFT JOIN masterdb.color_filter_master cf
                ON cf.id = fs.identifier
            WHERE fs.fixture_id = ?
            ORDER BY fs.wheel_index, fs.position
            """,
            (fixture_id,),
        ).fetchall()
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            grouped.setdefault(str(row["wheel_index"]), []).append(
                {
                    "position": int(row["position"]),
                    "identifier": str(row["identifier"] or ""),
                    "slot_type": int(row["slot_type"]),
                    "name": str(row["color_name"] or ""),
                    "rgb": (
                        _packed_rgb(int(row["color"]))
                        if row["color"] is not None
                        else None
                    ),
                }
            )
        for slots in grouped.values():
            if any(slot["rgb"] is not None for slot in slots):
                for slot in slots:
                    if slot["position"] == 1 and slot["rgb"] is None:
                        slot["name"] = "White"
                        slot["rgb"] = [255, 255, 255]
        return grouped


def enrich_patch_fixture_labels(
    patch: PatchProfile,
    lighting_directory: Path,
) -> PatchProfile:
    """Restaure les libellés et clés logiques d'un ancien patch importé."""

    paths = _database_paths(lighting_directory)
    connection = _open_read_only(paths["user"])
    try:
        connection.execute(
            "ATTACH DATABASE ? AS macrodb",
            (_uri(paths["macro"]),),
        )
        rows = connection.execute(
            """
            SELECT f.id AS patch_id, f.venue_id, f.macro_fixture_id,
                   mf.name AS macro_name
            FROM fixture f
            LEFT JOIN macrodb.macro_fixture mf
                ON mf.id = f.macro_fixture_id
            """
        ).fetchall()
    finally:
        connection.close()
    mappings = {
        f"rekordbox-{int(row['venue_id'])}-{int(row['patch_id'])}": row
        for row in rows
    }
    entries: list[PatchEntry] = []
    for entry in patch.entries:
        row = mappings.get(entry.entry_id)
        if row is None:
            entries.append(entry)
            continue
        macro_id = int(row["macro_fixture_id"])
        if macro_id == 999:
            continue
        label = str(row["macro_name"] or "")
        logical_id = _logical_fixture_id(label, macro_id)
        legacy_effect = (
            entry.fixture_id.startswith("rekordbox-")
            and logical_id is not None
            and logical_id.startswith(("effect-", "laser-"))
        )
        entries.append(
            replace(
                entry,
                fixture_id=logical_id or f"rekordbox-{macro_id}",
                fixture_label=label or entry.fixture_label,
                enabled=True if legacy_effect else entry.enabled,
            )
        )
    return replace(patch, entries=tuple(entries))


def _database_paths(directory: Path) -> dict[str, Path]:
    root = directory.expanduser().resolve()
    paths = {
        "master": root / "master.db3",
        "user": root / "user.db3",
        "macro": root / "macro.db3",
    }
    missing = [path.name for path in paths.values() if not path.is_file()]
    if missing:
        raise ValueError(f"Base(s) Rekordbox introuvable(s): {', '.join(missing)}")
    return paths


def _open_read_only(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(_uri(path), uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _uri(path: Path) -> str:
    return f"{path.as_uri()}?mode=ro&immutable=1"


def _active_venue(connection: sqlite3.Connection) -> tuple[int, str]:
    selected = connection.execute(
        "SELECT value FROM lighting_property WHERE [key] = 'LastSelectedVenue'"
    ).fetchone()
    venue_id = int(selected[0]) if selected and selected[0] else 0
    venue = connection.execute(
        "SELECT id, name FROM venue WHERE id = ?",
        (venue_id,),
    ).fetchone()
    if venue is None:
        venue = connection.execute(
            "SELECT id, name FROM venue WHERE enabled = 1 ORDER BY [order], id LIMIT 1"
        ).fetchone()
    if venue is None:
        raise ValueError("Aucun lieu Rekordbox actif n'a été trouvé")
    return int(venue["id"]), str(venue["name"])


def _logical_fixture_id(name: str, macro_id: int) -> str | None:
    # Rekordbox utilise 999 comme valeur sentinelle lorsque l'appareil n'est
    # associé à aucune cible de macro. Cette valeur n'existe pas dans
    # macro_fixture.
    if macro_id == 999:
        return None
    patterns = (
        (r"^Par Light (\d+)(?: \(Simple\))?$", "par"),
        (r"^Bar Light (\d+)(?: \(Simple\))?$", "bar"),
        (r"^Moving Head (\d+)(?: \(Simple\))?$", "mh"),
    )
    for pattern, prefix in patterns:
        match = re.match(pattern, name)
        if match:
            simple = "-simple" if name.endswith("(Simple)") else ""
            return f"{prefix}-{match.group(1)}{simple}"
    if name == "Strobe":
        return "strobe-1"
    if name == "Mirrorball Spot":
        return "mirrorball-1"
    effect = re.match(r"^Effect (\d+)$", name)
    if effect:
        return f"effect-{effect.group(1)}"
    if name == "Laser":
        return "laser-1"
    return f"rekordbox-{macro_id}"


def _packed_rgb(value: int) -> list[int]:
    return [
        value >> 16 & 0xFF,
        value >> 8 & 0xFF,
        value & 0xFF,
    ]
