"""Tests de réutilisation de la bibliothèque et du patch Rekordbox."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from simulator.backend.app import create_app
from simulator.backend.dmx.patch import PatchService, patch_from_payload
from simulator.backend.dmx.profiles import FixtureProfileRepository
from simulator.backend.dmx.rekordbox import (
    RekordboxLightingImporter,
    _logical_fixture_id,
    enrich_patch_fixture_labels,
)


def test_rekordbox_999_is_the_unassigned_fixture_sentinel() -> None:
    assert _logical_fixture_id("", 999) is None
    assert _logical_fixture_id("No assign", 999) is None


def test_simple_macro_fixture_has_a_distinct_logical_key() -> None:
    assert _logical_fixture_id("Bar Light 1", 5) == "bar-1"
    assert _logical_fixture_id("Bar Light 1 (Simple)", 105) == "bar-1-simple"
    assert _logical_fixture_id("Par Light 2 (Simple)", 102) == "par-2-simple"
    assert _logical_fixture_id("Moving Head 1 (Simple)", 111) == "mh-1-simple"
    assert _logical_fixture_id("Effect 1", 17) == "effect-1"
    assert _logical_fixture_id("Laser", 19) == "laser-1"


def test_existing_patch_uses_its_label_to_migrate_a_simple_key() -> None:
    patch = patch_from_payload(
        {
            "entries": [
                {
                    "entry_id": "physical-bar",
                    "fixture_id": "bar-1",
                    "fixture_label": "Bar Light 1 (Simple)",
                    "profile_id": "acme/bar",
                    "mode": "12ch",
                    "universe": 0,
                    "address": 1,
                    "channel_count": 12,
                }
            ]
        }
    )

    assert patch.entries[0].fixture_id == "bar-1-simple"


def test_legacy_patch_recovers_effect_label_from_rekordbox_databases(
    tmp_path: Path,
) -> None:
    lighting = _rekordbox_databases(tmp_path / "LightingDB")
    patch = patch_from_payload(
        {
            "entries": [
                {
                    "entry_id": "rekordbox-1-2",
                    "fixture_id": "rekordbox-17",
                    "profile_id": "acme/spot",
                    "mode": "2 Channel",
                    "universe": 0,
                    "address": 10,
                    "channel_count": 2,
                    "enabled": False,
                }
            ]
        }
    )

    enriched = enrich_patch_fixture_labels(patch, lighting)

    assert enriched.entries[0].fixture_id == "effect-1"
    assert enriched.entries[0].fixture_label == "Effect 1"
    assert enriched.entries[0].enabled is True


def test_legacy_patch_removes_no_assign_entries(tmp_path: Path) -> None:
    lighting = _rekordbox_databases(tmp_path / "LightingDB")
    with sqlite3.connect(lighting / "user.db3") as database:
        database.execute(
            "UPDATE fixture SET macro_fixture_id=999 WHERE id=2"
        )
    patch = patch_from_payload(
        {
            "entries": [
                {
                    "entry_id": "rekordbox-1-2",
                    "fixture_id": "rekordbox-999",
                    "profile_id": "acme/spot",
                    "mode": "2 Channel",
                    "universe": 0,
                    "address": 10,
                    "channel_count": 2,
                    "enabled": False,
                }
            ]
        }
    )

    enriched = enrich_patch_fixture_labels(patch, lighting)

    assert enriched.entries == ()


def test_imports_profiles_and_patch_from_the_three_rekordbox_databases(
    tmp_path: Path,
) -> None:
    lighting = _rekordbox_databases(tmp_path / "LightingDB")
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    patch = PatchService(tmp_path / "dmx-patch.json", profiles)

    result = RekordboxLightingImporter(profiles, patch).import_patch(lighting)

    assert result.venue_name == "Main room"
    assert result.fixture_count == 2
    assert result.profile_count == 1
    assert result.universe_count == 1
    assert result.unsupported_fixture_ids == ()
    assert result.patch.entries[0].fixture_id == "par-1"
    assert result.patch.entries[0].fixture_label == "Par Light 1"
    assert result.patch.entries[0].universe == 0
    assert result.patch.entries[0].address == 1
    assert result.patch.entries[0].enabled is True
    assert result.patch.entries[1].fixture_id == "effect-1"
    assert result.patch.entries[1].fixture_label == "Effect 1"
    assert result.patch.entries[1].enabled is True
    assert patch.path.is_file()

    imported = profiles.profiles()
    assert len(imported) == 1
    assert imported[0].manufacturer == "Acme"
    assert imported[0].modes[0].channels == ("Dimmer", "Red")
    source = json.loads(Path(imported[0].source_file).read_text(encoding="utf-8"))
    assert source["_rekordbox"]["channels"][0]["capabilities"][0]["function"] == (
        "SetLightIntensityLevel"
    )
    assert source["_rekordbox"]["wheels"]["1"][0]["rgb"] == [255, 0, 0]


def test_rekordbox_patch_can_be_imported_from_the_browser_api(
    tmp_path: Path,
) -> None:
    lighting = _rekordbox_databases(tmp_path / "LightingDB")
    client = TestClient(
        create_app(
            scene_root=tmp_path / "scenes",
            fixture_profiles_path=tmp_path / "profiles",
            dmx_patch_path=tmp_path / "dmx-patch.json",
            rekordbox_lighting_path=lighting,
        )
    )

    response = client.post("/api/dmx/patch/import/rekordbox")

    assert response.status_code == 200
    assert response.json()["venue_name"] == "Main room"
    assert response.json()["fixture_count"] == 2
    assert client.get("/api/dmx/patch").json() == response.json()["patch"]


def test_direct_control_uses_the_mode_from_the_imported_patch(tmp_path: Path) -> None:
    lighting = _rekordbox_databases(tmp_path / "LightingDB")
    client = TestClient(
        create_app(
            scene_root=tmp_path / "scenes",
            fixture_profiles_path=tmp_path / "profiles",
            dmx_patch_path=tmp_path / "dmx-patch.json",
            rekordbox_lighting_path=lighting,
        )
    )
    assert client.post("/api/dmx/patch/import/rekordbox").status_code == 200
    with sqlite3.connect(lighting / "master.db3") as master:
        master.execute(
            "INSERT INTO fixture_mode_master VALUES (101, 10, '3 Channel', 1, 3)"
        )
        master.executemany(
            "INSERT INTO fixture_channel_master VALUES (101, ?, '8Bit', ?, 0, 255)",
            [(1, "Dimmer"), (2, "Red"), (3, "Green")],
        )
    with sqlite3.connect(lighting / "user.db3") as user:
        user.execute("UPDATE fixture SET mode_num=1 WHERE id=1")

    fixture = client.get("/api/rekordbox/direct-control").json()["fixtures"][0]

    assert fixture["mode"] == "2 Channel"
    assert fixture["channel_count"] == 2
    assert len(fixture["channels"]) == 2


def _rekordbox_databases(root: Path) -> Path:
    root.mkdir(parents=True)
    master = sqlite3.connect(root / "master.db3")
    master.executescript("""
        CREATE TABLE vender_master (
            id INTEGER PRIMARY KEY,
            name TEXT,
            identifier TEXT
        );
        CREATE TABLE fixture_type_master (id INTEGER, name TEXT);
        CREATE TABLE fixture_master (
            id INTEGER PRIMARY KEY,
            vender_id INTEGER,
            fixture_type_id INTEGER,
            name TEXT,
            identifier TEXT
        );
        CREATE TABLE fixture_mode_master (
            id INTEGER PRIMARY KEY,
            fixture_id INTEGER,
            name TEXT,
            mode INTEGER,
            dmx_num INTEGER
        );
        CREATE TABLE fixture_channel_master (
            mode_id INTEGER,
            ch_num INTEGER,
            type TEXT,
            name TEXT,
            default_level INTEGER,
            locate_level INTEGER
        );
        CREATE TABLE fixture_position_master (
            mode_id INTEGER,
            channel_num INTEGER,
            function TEXT,
            start_level INTEGER,
            end_level INTEGER,
            wheel_index INTEGER,
            start_level_position REAL,
            end_level_position REAL,
            description TEXT,
            color INTEGER
        );
        CREATE TABLE fixture_slot_master (
            fixture_id INTEGER,
            wheel_index INTEGER,
            position INTEGER,
            identifier TEXT,
            slot_type INTEGER
        );
        CREATE TABLE color_filter_master (
            id TEXT,
            brand TEXT,
            name TEXT,
            color INTEGER
        );
        INSERT INTO vender_master VALUES (1, 'Acme', 'acme');
        INSERT INTO fixture_type_master VALUES (1, 'PAR');
        INSERT INTO fixture_master VALUES (10, 1, 1, 'RGB Par', 'rgb-par');
        INSERT INTO fixture_mode_master VALUES (100, 10, '2 Channel', 0, 2);
        INSERT INTO fixture_channel_master VALUES
            (100, 1, '8Bit', 'Dimmer', 0, 255),
            (100, 2, '8Bit', 'Red', 0, 255);
        INSERT INTO fixture_position_master VALUES
            (100, 1, 'SetLightIntensityLevel', 0, 255, 0, 0, 1, '', 0),
            (100, 2, 'SetRedLightLevel', 0, 255, 0, 0, 1, '', 0);
        INSERT INTO fixture_slot_master VALUES (10, 1, 1, 'red', 1);
        INSERT INTO color_filter_master VALUES
            ('red', '', 'Red', 16711680);
        """)
    master.close()

    macro = sqlite3.connect(root / "macro.db3")
    macro.executescript("""
        CREATE TABLE macro_fixture (id INTEGER PRIMARY KEY, name TEXT);
        INSERT INTO macro_fixture VALUES (1, 'Par Light 1');
        INSERT INTO macro_fixture VALUES (17, 'Effect 1');
        """)
    macro.close()

    user = sqlite3.connect(root / "user.db3")
    user.executescript("""
        CREATE TABLE lighting_property ([key] TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE venue (
            id INTEGER PRIMARY KEY,
            name TEXT,
            [order] INTEGER,
            enabled INTEGER
        );
        CREATE TABLE fixture (
            id INTEGER,
            name TEXT,
            venue_id INTEGER,
            fixture_master_id INTEGER,
            mode_num INTEGER,
            macro_fixture_id INTEGER,
            universe_num INTEGER,
            start_addr INTEGER,
            color_num INTEGER,
            [order] INTEGER,
            offset_x INTEGER,
            offset_y INTEGER,
            limit_min_x INTEGER,
            limit_max_x INTEGER,
            limit_min_y INTEGER,
            limit_max_y INTEGER,
            tilt_reversal INTEGER
        );
        CREATE TABLE direct_control (
            button_num INTEGER,
            name TEXT,
            venue_id INTEGER,
            dmx_ch INTEGER,
            value_on INTEGER,
            value_off INTEGER,
            enable_auto_on INTEGER,
            enable_with_blackout INTEGER,
            enable_knob INTEGER,
            note_text TEXT
        );
        INSERT INTO lighting_property VALUES ('LastSelectedVenue', '1');
        INSERT INTO venue VALUES (1, 'Main room', 1, 1);
        INSERT INTO fixture VALUES
            (1, 'RGB Par #1', 1, 10, 0, 1, 1, 1, 1, 1,
             127, 127, 0, 255, 0, 255, 0),
            (2, 'RGB Par effect', 1, 10, 0, 17, 1, 10, 1, 2,
             127, 127, 0, 255, 0, 255, 0);
        """)
    user.close()
    return root
