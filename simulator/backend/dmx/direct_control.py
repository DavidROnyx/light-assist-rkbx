"""Lecture et publication sécurisée des boutons Direct Control Rekordbox."""

from __future__ import annotations

import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any


def conflicting_action_buttons(
    selected: dict[str, Any],
    actions: list[dict[str, Any]],
    fixtures: list[dict[str, Any]],
    active_buttons: set[int],
) -> list[int]:
    """Return active actions that compete for the selected visual control."""

    selected_targets = {
        target
        for assignment in selected["assignments"]
        for target in _assignment_targets(assignment, fixtures)
    }
    return [
        int(action["button_num"])
        for action in actions
        if int(action["button_num"]) in active_buttons
        and int(action["button_num"]) != int(selected["button_num"])
        and any(
            target in selected_targets
            for assignment in action["assignments"]
            for target in _assignment_targets(assignment, fixtures)
        )
    ]


def _assignment_targets(
    assignment: dict[str, Any], fixtures: list[dict[str, Any]]
) -> list[str]:
    dmx_channel = int(assignment["dmx_ch"])
    targets = [f"dmx:{dmx_channel}"]
    fixture = next(
        (
            item
            for item in fixtures
            if int(item["universe"]) == 1
            and int(item["address"])
            <= dmx_channel
            < int(item["address"]) + int(item["channel_count"])
        ),
        None,
    )
    if fixture is None:
        return targets
    channel_number = dmx_channel - int(fixture["address"]) + 1
    channel = next(
        (item for item in fixture["channels"] if int(item["number"]) == channel_number),
        None,
    )
    if channel is None:
        return targets
    functions = " ".join(
        str(item.get("function", "")) for item in channel["capabilities"]
    )
    description = f"{channel['name']} {channel['type']} {functions}"
    if "gobo" in description.lower():
        targets.append(f"fixture:{fixture['id']}:gobo")
    return targets


class DirectControlService:
    """Expose le patch et les boutons 1..9 sans masquer les valeurs DMX brutes."""

    def __init__(
        self,
        lighting_directory: Path,
        fixture_database: Path | None = None,
        macro_database: Path | None = None,
    ) -> None:
        self.root = lighting_directory.expanduser().resolve()
        self.fixture_database = fixture_database
        self.macro_database = macro_database

    def load(self) -> dict[str, Any]:
        user = self.root / "user.db3"
        master = self.fixture_database or self.root / "master.db3"
        macro = self.macro_database or self.root / "macro.db3"
        with self._open(user, readonly=True) as connection:
            connection.execute(
                "ATTACH DATABASE ? AS masterdb", (f"file:{master}?mode=ro",)
            )
            connection.execute(
                "ATTACH DATABASE ? AS macrodb", (f"file:{macro}?mode=ro",)
            )
            selected = connection.execute(
                "SELECT value FROM lighting_property WHERE [key]='LastSelectedVenue'"
            ).fetchone()
            venue = connection.execute(
                "SELECT id,name FROM venue WHERE id=?",
                (int(selected[0]) if selected and selected[0] else 0,),
            ).fetchone()
            if venue is None:
                venue = connection.execute(
                    "SELECT id,name FROM venue WHERE enabled=1 ORDER BY [order],id LIMIT 1"
                ).fetchone()
            if venue is None:
                raise ValueError("Aucun lieu Rekordbox n'est configuré")
            venue_id = int(venue["id"])
            fixtures = connection.execute(
                """
                SELECT f.id, f.name, f.fixture_master_id, f.universe_num, f.start_addr,
                       vm.name manufacturer, fm.name model, mm.name mode,
                       mm.id mode_id, mm.dmx_num
                FROM fixture f
                JOIN masterdb.fixture_master fm ON fm.id=f.fixture_master_id
                JOIN masterdb.vender_master vm ON vm.id=fm.vender_id
                JOIN masterdb.fixture_mode_master mm
                  ON mm.fixture_id=f.fixture_master_id AND mm.mode=f.mode_num
                WHERE f.venue_id=? AND f.macro_fixture_id<>999
                ORDER BY f.[order],f.id
                """,
                (venue_id,),
            ).fetchall()
            fixture_payload = []
            for fixture in fixtures:
                channels = connection.execute(
                    """
                    SELECT c.ch_num,c.name,c.type,c.default_level,c.locate_level,
                           p.function,p.start_level,p.end_level,p.description,
                           p.wheel_index,p.color
                    FROM masterdb.fixture_channel_master c
                    LEFT JOIN masterdb.fixture_position_master p
                      ON p.mode_id=c.mode_id AND p.channel_num=c.ch_num
                    WHERE c.mode_id=? ORDER BY c.ch_num,p.start_level
                    """,
                    (fixture["mode_id"],),
                ).fetchall()
                grouped: dict[int, dict[str, Any]] = {}
                for row in channels:
                    number = int(row["ch_num"])
                    channel = grouped.setdefault(
                        number,
                        {
                            "number": number,
                            "name": str(row["name"]),
                            "type": str(row["type"]),
                            "default_level": int(row["default_level"]),
                            "locate_level": int(row["locate_level"]),
                            "capabilities": [],
                        },
                    )
                    if row["function"] is not None:
                        channel["capabilities"].append(
                            {
                                "function": str(row["function"]),
                                "start": int(row["start_level"]),
                                "end": int(row["end_level"]),
                                "description": str(row["description"] or ""),
                                "wheel_index": int(row["wheel_index"] or 0),
                                "color": (
                                    f"#{int(row['color']) & 0xFFFFFF:06X}"
                                    if row["color"] not in (None, 0)
                                    else None
                                ),
                            }
                        )
                slots = connection.execute(
                    """
                    SELECT s.wheel_index,s.position,cf.name,cf.color
                    FROM masterdb.fixture_slot_master s
                    LEFT JOIN masterdb.color_filter_master cf ON cf.id=s.identifier
                    WHERE s.fixture_id=? ORDER BY s.wheel_index,s.position
                    """,
                    (int(fixture["fixture_master_id"]),),
                ).fetchall()
                wheels: dict[int, list[dict[str, Any]]] = {}
                for slot in slots:
                    wheels.setdefault(int(slot["wheel_index"]), []).append(
                        {
                            "position": int(slot["position"]),
                            "name": str(slot["name"] or ""),
                            "color": (
                                f"#{int(slot['color']) & 0xFFFFFF:06X}"
                                if slot["color"] is not None
                                else None
                            ),
                        }
                    )
                for wheel_slots in wheels.values():
                    if any(slot["color"] for slot in wheel_slots):
                        for slot in wheel_slots:
                            if slot["position"] == 1 and not slot["color"]:
                                slot["name"] = slot["name"] or "White"
                                slot["color"] = "#FFFFFF"
                for channel in grouped.values():
                    by_wheel: dict[int, list[dict[str, Any]]] = {}
                    for capability in channel["capabilities"]:
                        wheel = int(capability["wheel_index"])
                        if wheel > 0 and capability["function"] == "SetWheelPosition":
                            by_wheel.setdefault(wheel, []).append(capability)
                    for wheel, capabilities in by_wheel.items():
                        capabilities.sort(key=lambda item: (item["start"], item["end"]))
                        for capability, slot in zip(
                            capabilities, wheels.get(wheel, [])
                        ):
                            capability["slot_position"] = slot["position"]
                            capability["slot_name"] = slot["name"]
                            capability["color"] = slot["color"] or capability["color"]
                fixture_payload.append(
                    {
                        "id": int(fixture["id"]),
                        "name": str(fixture["name"] or fixture["model"]),
                        "enabled": True,
                        "manufacturer": str(fixture["manufacturer"]),
                        "model": str(fixture["model"]),
                        "mode": str(fixture["mode"]),
                        "universe": int(fixture["universe_num"]),
                        "address": int(fixture["start_addr"]),
                        "channel_count": int(fixture["dmx_num"]),
                        "channels": list(grouped.values()),
                    }
                )
            rows = connection.execute(
                "SELECT rowid,* FROM direct_control WHERE venue_id=? AND button_num BETWEEN 1 AND 9 "
                "ORDER BY button_num,rowid",
                (venue_id,),
            ).fetchall()
        actions = []
        for number in range(1, 10):
            selected = [dict(row) for row in rows if int(row["button_num"]) == number]
            actions.append(
                {
                    "button_num": number,
                    "name": next((str(r["name"]) for r in selected if r["name"]), ""),
                    "assignments": selected,
                }
            )
        return {
            "venue_id": venue_id,
            "venue_name": str(venue["name"]),
            "fixtures": fixture_payload,
            "actions": actions,
        }

    def publish(self, payload: dict[str, Any]) -> dict[str, Any]:
        venue_id = int(payload["venue_id"])
        actions = payload.get("actions")
        if not isinstance(actions, list):
            raise ValueError("actions doit être une liste")
        records: list[tuple[Any, ...]] = []
        for action in actions:
            button = int(action["button_num"])
            if not 1 <= button <= 9:
                raise ValueError("Le numéro de bouton doit être compris entre 1 et 9")
            name = str(action.get("name", ""))
            for item in action.get("assignments", []):
                channel, on, off = (
                    int(item["dmx_ch"]),
                    int(item["value_on"]),
                    int(item.get("value_off", -1)),
                )
                if (
                    not 1 <= channel <= 512
                    or not 0 <= on <= 255
                    or not -1 <= off <= 255
                ):
                    raise ValueError("Adresse ou valeur DMX hors limites")
                records.append(
                    (
                        button,
                        name,
                        venue_id,
                        channel,
                        on,
                        off,
                        int(bool(item.get("enable_auto_on", 0))),
                        int(bool(item.get("enable_with_blackout", 0))),
                        int(bool(item.get("enable_knob", 0))),
                        str(item.get("note_text", "")),
                    )
                )
        database = self.root / "user.db3"
        backup = database.with_name(
            f"user.{datetime.now():%Y%m%d-%H%M%S-%f}.backup.db3"
        )
        shutil.copy2(database, backup)
        with self._open(database, readonly=False) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    "DELETE FROM direct_control WHERE venue_id=? AND button_num BETWEEN 1 AND 9",
                    (venue_id,),
                )
                connection.executemany(
                    "INSERT INTO direct_control (button_num,name,venue_id,dmx_ch,value_on,value_off,enable_auto_on,enable_with_blackout,enable_knob,note_text) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    records,
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return {"published": len(records), "backup": str(backup)}

    @staticmethod
    def _open(path: Path, *, readonly: bool) -> sqlite3.Connection:
        if not path.is_file():
            raise ValueError(f"Base Rekordbox introuvable : {path.name}")
        connection = sqlite3.connect(
            f"file:{path}?mode={'ro' if readonly else 'rw'}", uri=True
        )
        connection.row_factory = sqlite3.Row
        return connection
