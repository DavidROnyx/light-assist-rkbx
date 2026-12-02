"""Tests de l'éditeur Direct Control Rekordbox."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from simulator.backend.app import create_app
from simulator.backend.dmx.direct_control import (
    DirectControlService,
    conflicting_action_buttons,
)


def test_load_and_publish_direct_controls_with_backup(tmp_path: Path) -> None:
    _databases(tmp_path)
    service = DirectControlService(tmp_path)

    payload = service.load()

    assert payload["venue_name"] == "Club"
    assert [fixture["id"] for fixture in payload["fixtures"]] == [7]
    assert payload["fixtures"][0]["enabled"] is True
    assert (
        payload["fixtures"][0]["channels"][0]["capabilities"][0]["function"] == "Gobo1"
    )
    assert payload["fixtures"][0]["channels"][0]["capabilities"][0]["color"] is None
    assert payload["actions"][0]["assignments"][0]["value_on"] == 110

    payload["actions"][0]["name"] = "Nouveau gobo"
    payload["actions"][0]["assignments"][0]["value_on"] = 120
    result = service.publish(payload)

    assert result["published"] == 1
    assert Path(result["backup"]).is_file()
    with sqlite3.connect(tmp_path / "user.db3") as connection:
        assert connection.execute(
            "SELECT name,value_on FROM direct_control"
        ).fetchall() == [("Nouveau gobo", 120)]


def test_publish_rejects_invalid_dmx_without_creating_backup(tmp_path: Path) -> None:
    _databases(tmp_path)
    service = DirectControlService(tmp_path)
    payload = service.load()
    payload["actions"][0]["assignments"][0]["value_on"] = 256

    with pytest.raises(ValueError, match="hors limites"):
        service.publish(payload)

    assert not list(tmp_path.glob("*.backup.db3"))


def test_toggle_honours_explicit_reactivation_request(tmp_path: Path) -> None:
    _databases(tmp_path)
    client = TestClient(
        create_app(scene_root=tmp_path / "scenes", rekordbox_lighting_path=tmp_path)
    )

    first = client.post("/api/rekordbox/direct-control/1/toggle", json={"active": True})
    promoted = client.post(
        "/api/rekordbox/direct-control/1/toggle", json={"active": True}
    )

    assert first.json()["active"] is True
    assert promoted.json()["active"] is True


def test_activating_a_gobo_deactivates_the_competing_gobo(tmp_path: Path) -> None:
    _databases(tmp_path)
    with sqlite3.connect(tmp_path / "user.db3") as database:
        database.execute(
            "INSERT INTO direct_control VALUES (2,'GOBO2',1,1,30,0,0,0,0,'')"
        )
    client = TestClient(
        create_app(scene_root=tmp_path / "scenes", rekordbox_lighting_path=tmp_path)
    )

    gobo2 = client.post("/api/rekordbox/direct-control/2/toggle", json={"active": True})
    gobo1 = client.post("/api/rekordbox/direct-control/1/toggle", json={"active": True})
    disabled = client.post(
        "/api/rekordbox/direct-control/1/toggle", json={"active": False}
    )

    assert gobo2.json() == {
        "button_num": 2,
        "active": True,
        "name": "GOBO2",
        "deactivated_buttons": [],
    }
    assert gobo1.json()["deactivated_buttons"] == [2]
    assert gobo1.json()["active"] is True
    assert disabled.json()["active"] is False
    assert disabled.json()["deactivated_buttons"] == []


def test_gobo_controls_on_distinct_fixture_channels_still_conflict() -> None:
    actions = [
        {"button_num": 1, "assignments": [{"dmx_ch": 100}]},
        {"button_num": 2, "assignments": [{"dmx_ch": 101}]},
    ]
    fixtures = [
        {
            "id": 7,
            "universe": 1,
            "address": 100,
            "channel_count": 2,
            "channels": [
                {"number": 1, "name": "Gobo 1", "type": "Gobo", "capabilities": []},
                {"number": 2, "name": "Gobo 2", "type": "Gobo", "capabilities": []},
            ],
        }
    ]

    assert conflicting_action_buttons(actions[0], actions, fixtures, {2}) == [2]


def test_publishing_resets_active_direct_controls(tmp_path: Path) -> None:
    _databases(tmp_path)
    client = TestClient(
        create_app(scene_root=tmp_path / "scenes", rekordbox_lighting_path=tmp_path)
    )
    controls = client.get("/api/rekordbox/direct-control").json()
    assert (
        client.post(
            "/api/rekordbox/direct-control/1/toggle", json={"active": True}
        ).json()["active"]
        is True
    )

    published = client.post(
        "/api/rekordbox/direct-control",
        json={"venue_id": controls["venue_id"], "actions": controls["actions"]},
    )
    toggled_again = client.post("/api/rekordbox/direct-control/1/toggle")

    assert published.status_code == 200
    assert published.json()["deactivated_buttons"] == [1]
    assert toggled_again.json()["active"] is True


def _databases(root: Path) -> None:
    with sqlite3.connect(root / "user.db3") as db:
        db.executescript("""
            CREATE TABLE lighting_property ([key] TEXT, value TEXT);
            INSERT INTO lighting_property VALUES ('LastSelectedVenue','1');
            CREATE TABLE venue (id INTEGER,name TEXT,enabled INTEGER,[order] INTEGER);
            INSERT INTO venue VALUES (1,'Club',1,1);
            CREATE TABLE fixture (
              id INTEGER,
              name TEXT,
              venue_id INTEGER,
              fixture_master_id INTEGER,
              mode_num INTEGER,
              macro_fixture_id INTEGER,
              universe_num INTEGER,
              start_addr INTEGER,
              [order] INTEGER
            );
            INSERT INTO fixture VALUES (7,'Lyre 1',1,10,1,11,1,1,1);
            INSERT INTO fixture VALUES (8,'No assign',1,10,1,999,1,10,2);
            CREATE TABLE direct_control (button_num INTEGER,name TEXT,venue_id INTEGER,dmx_ch INTEGER,value_on INTEGER,value_off INTEGER,enable_auto_on INTEGER,enable_with_blackout INTEGER,enable_knob INTEGER,note_text TEXT);
            INSERT INTO direct_control VALUES (1,'GOBO1',1,1,110,0,0,0,0,'');
        """)
    with sqlite3.connect(root / "master.db3") as db:
        db.executescript("""
            CREATE TABLE fixture_master (id INTEGER,name TEXT,vender_id INTEGER);
            INSERT INTO fixture_master VALUES (10,'Spot',20);
            CREATE TABLE vender_master (id INTEGER,name TEXT);
            INSERT INTO vender_master VALUES (20,'Acme');
            CREATE TABLE fixture_mode_master (id INTEGER,fixture_id INTEGER,name TEXT,mode INTEGER,dmx_num INTEGER);
            INSERT INTO fixture_mode_master VALUES (30,10,'2ch',1,1);
            CREATE TABLE fixture_channel_master (mode_id INTEGER,ch_num INTEGER,name TEXT,type TEXT,default_level INTEGER,locate_level INTEGER);
            INSERT INTO fixture_channel_master VALUES (30,1,'Gobo','Gobo',0,110);
            CREATE TABLE fixture_position_master (mode_id INTEGER,channel_num INTEGER,function TEXT,start_level INTEGER,end_level INTEGER,description TEXT,wheel_index INTEGER,color INTEGER);
            INSERT INTO fixture_position_master VALUES (30,1,'Gobo1',100,120,'Star',0,0);
            CREATE TABLE fixture_slot_master (fixture_id INTEGER,wheel_index INTEGER,position INTEGER,identifier TEXT);
            CREATE TABLE color_filter_master (id TEXT,name TEXT,color INTEGER);
        """)
    with sqlite3.connect(root / "macro.db3") as db:
        db.execute("CREATE TABLE macro_fixture (id INTEGER,name TEXT)")
