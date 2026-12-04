"""Tests des routes HTTP du jalon A."""

import base64
import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

import simulator.backend.api as simulator_api
from simulator.backend.app import create_app
from simulator.backend.dmx.interface import DmxInterfaceStore
from simulator.backend.dmx.profiles import FixtureProfileRepository
from tests.test_macro_database import _database


def test_api_health_load_and_frame(tmp_path: Path) -> None:
    """Les routes de santé, chargement et frame exposent le contrat JSON stable."""

    source = _macro_directory(tmp_path / "100020-Test Macro")
    client = TestClient(create_app(scene_root=tmp_path))

    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/about").json() == {
        "version": "1.0.0",
        "designer": "David ROGÉ",
    }
    scenes = client.get("/api/scenes")
    assert scenes.status_code == 200
    assert scenes.json()[0]["path"] == str(source)
    assert scenes.json()[0]["fixture_count"] == 12
    assert scenes.json()[0]["status"] == "valid"
    loaded = client.post("/api/scenes/load", json={"path": str(source)})
    assert loaded.status_code == 200
    debug_xml = client.get("/api/scenes/debug/par-1")
    assert debug_xml.status_code == 200
    assert debug_xml.json()["fixture_id"] == "par-1"
    assert "LightingEditModel" in debug_xml.json()["xml"]
    debug_fixtures = client.get("/api/scenes/debug").json()
    par_fixture = next(
        fixture for fixture in debug_fixtures if fixture["fixture_id"] == "par-1"
    )
    assert par_fixture == {
        "fixture_id": "par-1",
        "filename": "1-Par Light 1",
        "patch_label": "par-1",
        "label": "PAR 1",
        "category": "PAR",
        "instances": [{"instance_id": "par-1", "label": "par-1"}],
        "capabilities": {"position": False, "rotate": False, "gobo": False},
        "capability_source": "rekordbox_logical",
        "gobos": [],
        "colour_wheel": [],
    }
    mh_fixture = next(
        fixture for fixture in debug_fixtures if fixture["fixture_id"] == "mh-1"
    )
    assert mh_fixture["capabilities"] == {
        "position": True,
        "rotate": True,
        "gobo": True,
    }
    moving_fixture = next(
        fixture for fixture in debug_fixtures if fixture["fixture_id"] == "mh-1"
    )
    assert moving_fixture["capabilities"] == {
        "position": True,
        "rotate": True,
        "gobo": True,
    }
    assert loaded.json()["fixture_count"] == 12
    playback = client.post(
        "/api/playback/play", params={"speed": 2, "loop": "true"}
    ).json()
    assert playback["speed"] == 2
    assert playback["loop"] is True
    frame = client.get("/api/scenes/frame", params={"time": 2, "bpm": 120})
    assert frame.status_code == 200
    assert len(frame.json()["fixtures"]) == 12


def test_macro_editor_api_transposes_updates_and_reloads_fixture_xml(
    tmp_path: Path,
) -> None:
    source = _macro_directory(tmp_path / "100020-Test Macro")
    client = TestClient(create_app(scene_root=tmp_path))
    assert (
        client.post("/api/scenes/load", json={"path": str(source)}).status_code == 200
    )

    loaded = client.get("/api/scenes/editor/par-1")
    assert loaded.status_code == 200
    document = loaded.json()
    assert document["filename"] == "1-Par Light 1"
    assert len(document["brightness"]) >= 2

    document["brightness"][0]["y"] = "0.25"
    updated = client.put("/api/scenes/editor/par-1", json=document)

    assert updated.status_code == 200
    assert updated.json()["brightness"][0]["y"] == "0.25"
    assert 'y="0.25"' in client.get("/api/scenes/debug/par-1").json()["xml"]


def test_macro_editor_api_rejects_invalid_document_without_overwriting_xml(
    tmp_path: Path,
) -> None:
    source = _macro_directory(tmp_path / "100020-Test Macro")
    client = TestClient(create_app(scene_root=tmp_path))
    client.post("/api/scenes/load", json={"path": str(source)})
    original = client.get("/api/scenes/debug/par-1").json()["xml"]
    document = client.get("/api/scenes/editor/par-1").json()
    document["brightness"][0]["y"] = "2"

    response = client.put("/api/scenes/editor/par-1", json=document)

    assert response.status_code == 422
    assert client.get("/api/scenes/debug/par-1").json()["xml"] == original


def test_macro_editor_api_persists_the_sixteen_fixture_groups(tmp_path: Path) -> None:
    source = _macro_directory(tmp_path / "100020-Test Macro")
    client = TestClient(create_app(scene_root=tmp_path))
    assert (
        client.post("/api/scenes/load", json={"path": str(source)}).status_code == 200
    )

    groups = client.get("/api/scenes/composition/groups").json()
    assert [group["group_id"] for group in groups] == [
        f"G{index}" for index in range(1, 17)
    ]
    groups[0] = {
        "group_id": "G1",
        "name": "Lyres avant",
        "fixture_ids": ["mh-1", "mh-2"],
    }

    saved = client.put("/api/scenes/composition/groups", json=groups)

    assert saved.status_code == 200
    assert saved.json()[0] == groups[0]
    assert client.get("/api/scenes/composition/groups").json()[0] == groups[0]
    assert (tmp_path / ".rblg-compositions.json").is_file()


def test_macro_editor_api_compiles_a_sinusoidal_movement_preset(
    tmp_path: Path,
) -> None:
    client = TestClient(create_app(scene_root=tmp_path))

    response = client.post(
        "/api/scenes/editor-tools/movement-preset",
        json={
            "preset": "Lissajous",
            "block": {
                "xleft": "1",
                "xright": "7",
                "pattern": "Circle",
                "width": 60,
                "height": 40,
                "offset_x": 127,
                "offset_y": 127,
                "round_angle": 0,
                "offset_angle": 0,
                "period_time": 2000,
                "frequency_x": 1,
                "frequency_y": 1,
                "phase_x": 0,
                "phase_y": 90,
                "type": "Loop",
                "direction": "Forward",
            },
        },
    )

    assert response.status_code == 200
    assert response.json()["pattern"] == "Lissajous"
    assert response.json()["frequency_x"] == 2
    assert response.json()["frequency_y"] == 3
    assert response.json()["phase_x"] == 90
    assert response.json()["phase_y"] == 0


def test_playback_websocket_streams_scene_frames(tmp_path: Path) -> None:
    """Le WebSocket observe le même contrat ``SceneFrame`` que l'endpoint HTTP."""

    source = _macro_directory(tmp_path / "100020-Test Macro")
    client = TestClient(create_app(scene_root=tmp_path))
    assert (
        client.post("/api/scenes/load", json={"path": str(source)}).status_code == 200
    )

    with client.websocket_connect("/ws/playback?bpm=120&fps=30") as websocket:
        frame = websocket.receive_json()

    assert frame["beat_number"] == 1
    assert len(frame["fixtures"]) == 12
    assert {fixture["fixture_type"] for fixture in frame["fixtures"]} == {
        "moving_head",
        "par",
        "bar",
    }


def test_app_accepts_a_macro_directory_as_configured_path(tmp_path: Path) -> None:
    """Un chemin de macro direct est préchargé et son parent devient la racine."""

    source = _macro_directory(tmp_path / "100020-Test Macro")
    client = TestClient(create_app(scene_root=source))

    scenes = client.get("/api/scenes").json()
    assert [scene["path"] for scene in scenes] == [str(source)]
    assert client.get("/api/scenes/current").json()["path"] == str(source)


def test_source_api_loads_an_xml_directory_and_a_macro_database(
    tmp_path: Path,
) -> None:
    """La source choisie recharge la liste utilisée par le menu Groupe."""

    (tmp_path / "xml").mkdir()
    source = _macro_directory(tmp_path / "xml" / "100020-LOW INTRO COOL")
    client = TestClient(create_app(scene_root=tmp_path / "empty"))

    directory_scenes = client.post(
        "/api/scenes/source", json={"path": str(source.parent)}
    )
    assert directory_scenes.status_code == 200
    assert directory_scenes.json()[0]["group_key"] == "LOW-COOL"

    database = _database(tmp_path / "macro.db3")
    database_scenes = client.post("/api/scenes/source", json={"path": str(database)})
    assert database_scenes.status_code == 200
    assert {scene["macro_id"] for scene in database_scenes.json()} == {"42"}


def test_xml_workspace_renames_a_group_and_saves_it_to_the_opened_directory(
    tmp_path: Path,
) -> None:
    library = tmp_path / "xml-library"
    library.mkdir()
    source = _macro_directory(library / "100020-LOW INTRO COOL")
    client = TestClient(create_app(scene_root=tmp_path / "empty"))
    opened = client.post("/api/scenes/source", json={"path": str(library)})
    assert opened.status_code == 200
    assert opened.json()[0]["group_key"] == "LOW-COOL"

    renamed = client.post(
        "/api/scenes/groups/rename",
        json={"current_name": "LOW-COOL", "next_name": "David Group"},
    )

    assert renamed.status_code == 200
    assert renamed.json()[0]["group_key"] == "David Group"
    assert not (library / ".rblg-groups.json").exists()
    saved = client.post("/api/scenes/source/save")
    assert saved.status_code == 200
    assert saved.json()["directory"] == str(library)
    assert (library / ".rblg-groups.json").is_file()
    assert all(path.is_file() for path in source.iterdir())

    reopened = client.post("/api/scenes/source", json={"path": str(library)})
    assert reopened.json()[0]["group_key"] == "David Group"


def test_xml_workspace_can_be_saved_to_another_directory(tmp_path: Path) -> None:
    library = tmp_path / "xml-library"
    library.mkdir()
    source = _macro_directory(library / "100020-LOW INTRO COOL")
    destination = tmp_path / "exported-library"
    client = TestClient(create_app(scene_root=library))

    response = client.post(
        "/api/scenes/source/save-as",
        json={"path": str(destination)},
    )

    assert response.status_code == 200
    assert response.json()["directory"] == str(destination)
    assert response.json()["files_saved"] == 12
    assert {path.name for path in (destination / source.name).iterdir()} == {
        path.name for path in source.iterdir()
    }


def test_group_removal_only_changes_the_temporary_workspace(tmp_path: Path) -> None:
    library = tmp_path / "xml-library"
    library.mkdir()
    removed_source = _macro_directory(library / "100020-LOW INTRO COOL")
    _macro_directory(library / "100021-HIGH OUTRO HOT")
    destination = tmp_path / "exported-library"
    client = TestClient(create_app(scene_root=tmp_path / "empty"))
    assert (
        client.post(
            "/api/scenes/source",
            json={"path": str(library)},
        ).status_code
        == 200
    )

    response = client.delete("/api/scenes/groups/LOW-COOL")

    assert response.status_code == 200
    assert {scene["group_key"] for scene in response.json()} == {"HIGH-HOT"}
    assert removed_source.is_dir()
    assert (
        client.post(
            "/api/scenes/source/save-as",
            json={"path": str(destination)},
        ).status_code
        == 200
    )
    assert not (destination / removed_source.name).exists()


def test_macro_removal_is_applied_to_source_only_when_saved(tmp_path: Path) -> None:
    library = tmp_path / "xml-library"
    library.mkdir()
    removed_source = _macro_directory(library / "100020-LOW INTRO COOL")
    remaining_source = _macro_directory(library / "100021-LOW UP COOL")
    client = TestClient(create_app(scene_root=tmp_path / "empty"))
    scenes = client.post(
        "/api/scenes/source",
        json={"path": str(library)},
    ).json()
    removed_workspace_path = next(
        scene["path"] for scene in scenes if scene["name"] == removed_source.name
    )

    response = client.post(
        "/api/scenes/macros/remove",
        json={"path": removed_workspace_path},
    )

    assert response.status_code == 200
    assert {scene["name"] for scene in response.json()} == {remaining_source.name}
    assert removed_source.is_dir()

    saved = client.post("/api/scenes/source/save")

    assert saved.status_code == 200
    assert not removed_source.exists()
    assert remaining_source.is_dir()


def test_rekordbox_export_updates_macros_deletes_pending_and_creates_backup(
    tmp_path: Path,
) -> None:
    database = _database(tmp_path / "macro.db3")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO macro VALUES (43, 'Other Macro', 32, 0, "
            "'USER_SCENE.png', 0, 1)"
        )
        connection.execute(
            "INSERT INTO macro_data (macro_id, macro_fixture_id, data) "
            "VALUES (43, 1, ?)",
            (_macro_xml(),),
        )
    client = TestClient(create_app(scene_root=tmp_path / "empty"))
    scenes = client.post(
        "/api/scenes/source",
        json={"path": str(database)},
    ).json()
    macro_42 = next(scene for scene in scenes if scene["macro_id"] == "42")
    macro_43 = next(scene for scene in scenes if scene["macro_id"] == "43")
    fixture = Path(macro_42["path"]) / "1-Par Light 1"
    updated_xml = fixture.read_text(encoding="utf-8").replace('y="0"', 'y="0.75"')
    fixture.write_text(updated_xml, encoding="utf-8")
    assert (
        client.post(
            "/api/scenes/macros/remove",
            json={"path": macro_43["path"]},
        ).status_code
        == 200
    )
    assert client.get("/api/scenes/source/status").json() == {
        "save_requires_destination": True,
        "can_export_to_rekordbox": True,
    }

    exported = client.post("/api/scenes/source/export-rekordbox")

    assert exported.status_code == 200
    assert exported.json()["macros_exported"] == 1
    assert exported.json()["macros_deleted"] == 1
    backup = Path(exported.json()["backup_path"])
    assert backup.is_file()
    with sqlite3.connect(database) as connection:
        assert (
            connection.execute(
                "SELECT data FROM macro_data WHERE macro_id = 42 "
                "AND macro_fixture_id = 1"
            ).fetchone()[0]
            == updated_xml
        )
        assert (
            connection.execute("SELECT COUNT(*) FROM macro WHERE id = 43").fetchone()[0]
            == 0
        )
    with sqlite3.connect(backup) as connection:
        assert (
            connection.execute("SELECT COUNT(*) FROM macro WHERE id = 43").fetchone()[0]
            == 1
        )


def test_group_colours_are_listed_by_macro_and_fixture(tmp_path: Path) -> None:
    source = _macro_directory(tmp_path / "100020-LOW INTRO COOL")
    client = TestClient(create_app(scene_root=tmp_path))

    response = client.get(
        "/api/scenes/groups/colours",
        params={"group_key": "LOW-COOL"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["group_key"] == "LOW-COOL"
    assert payload["macros"] == [
        {
            "path": str(source),
            "name": source.name,
            "phase": "INTRO",
        }
    ]
    assert len(payload["fixtures"]) == 25
    assert payload["fixtures"][0] == {
        "fixture_id": "par-1",
        "category": "PAR",
        "label": "PAR 1",
    }
    assert any(fixture["fixture_id"] == "effect-1" for fixture in payload["fixtures"])
    assert {usage["hex"] for usage in payload["usages"]} == {
        "#FF0000",
        "#0000FF",
    }
    assert all(usage["occurrences"] == 1 for usage in payload["usages"])


def test_group_colour_can_be_replaced_for_selected_fixtures(tmp_path: Path) -> None:
    source = _macro_directory(tmp_path / "100020-LOW INTRO COOL")
    client = TestClient(create_app(scene_root=tmp_path))

    response = client.put(
        "/api/scenes/groups/colours",
        json={
            "group_key": "LOW-COOL",
            "old_value": -65536,
            "new_value": -16711936,
            "macro_paths": [str(source)],
            "fixture_ids": ["mh-1"],
        },
    )

    assert response.status_code == 200
    assert response.json() == {"files_updated": 1, "replacements": 1}
    assert 'colourleft="-16711936"' in (source / "1-Moving Head 1").read_text(
        encoding="utf-8"
    )
    assert 'colourleft="-65536"' in (source / "2-Moving Head 2").read_text(
        encoding="utf-8"
    )


def test_edited_colour_palettes_are_persisted(tmp_path: Path) -> None:
    preferences_path = tmp_path / "support" / "preferences.json"
    client = TestClient(
        create_app(scene_root=tmp_path, preferences_path=preferences_path)
    )
    payload = {
        "palette": ["#102030", "#405060"],
        "wheel_overrides": {"acme/spot:1:2": "#701080"},
    }

    response = client.put("/api/colour-palettes", json=payload)

    assert response.status_code == 200
    assert response.json() == payload
    restarted = TestClient(
        create_app(scene_root=tmp_path, preferences_path=preferences_path)
    )
    assert restarted.get("/api/colour-palettes").json() == payload


def test_browser_file_uploads_reload_xml_groups_and_database(
    tmp_path: Path,
) -> None:
    """Les champs fichier HTML fonctionnent sans le pont natif macOS."""

    library = tmp_path / "chosen-library"
    library.mkdir()
    source = _macro_directory(library / "100020-LOW INTRO COOL")
    client = TestClient(create_app(scene_root=tmp_path / "empty"))
    files = [
        {
            "path": f"{library.name}/{source.name}/{file.name}",
            "content": file.read_text(encoding="utf-8"),
        }
        for file in source.iterdir()
    ]

    xml_scenes = client.post("/api/scenes/source/xml", json={"files": files})
    assert xml_scenes.status_code == 200
    assert xml_scenes.json()[0]["group_key"] == "LOW-COOL"

    database = _database(tmp_path / "browser-macro.db3")
    database_scenes = client.post(
        "/api/scenes/source/database",
        content=database.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert database_scenes.status_code == 200
    assert {scene["macro_id"] for scene in database_scenes.json()} == {"42"}


def test_rekordbox_source_uses_the_standard_database_before_file_selection(
    tmp_path: Path, monkeypatch
) -> None:
    """La route directe ne demande un fichier que si macro.db3 est absent."""

    database = _database(tmp_path / "macro.db3")
    monkeypatch.setattr(
        simulator_api,
        "detect_rekordbox_paths",
        lambda: type("Paths", (), {"macro_database": database})(),
    )
    client = TestClient(create_app(scene_root=tmp_path / "empty"))

    response = client.post("/api/scenes/source/rekordbox")

    assert response.status_code == 200
    assert {scene["macro_id"] for scene in response.json()} == {"42"}


def test_rekordbox_source_reports_when_standard_database_is_missing(
    tmp_path: Path, monkeypatch
) -> None:
    """Un 404 permet au frontend de déclencher son sélecteur de secours."""

    monkeypatch.setattr(
        simulator_api,
        "detect_rekordbox_paths",
        lambda: type(
            "Paths", (), {"macro_database": tmp_path / "missing.db3"}
        )(),
    )
    client = TestClient(create_app(scene_root=tmp_path / "empty"))

    assert client.post("/api/scenes/source/rekordbox").status_code == 404


def test_rekordbox_macro_assignments_can_be_published_from_the_loaded_database(
    tmp_path: Path,
) -> None:
    database = _database(tmp_path / "macro.db3")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE macro_pattern "
            "(id INTEGER PRIMARY KEY, energy INTEGER, pattern INTEGER)"
        )
        connection.execute("INSERT INTO macro_pattern VALUES (1, 1, 1)")
        connection.execute(
            "INSERT INTO macro VALUES " "(99, 'david', 32, 0, 'USER_SCENE.png', 0, 1)"
        )
        connection.execute(
            "INSERT INTO macro_data "
            "(macro_id, macro_fixture_id, data) VALUES (99, 1, ?)",
            (_macro_xml(),),
        )
        connection.execute("INSERT INTO macro_assign VALUES (1, 1, 42, 42)")
    client = TestClient(create_app(scene_root=tmp_path / "empty"))
    assert (
        client.post(
            "/api/scenes/source",
            json={"path": str(database)},
        ).status_code
        == 200
    )

    assignments = client.get("/api/rekordbox/macro-assignments")
    published = client.post(
        "/api/rekordbox/macro-assignments",
        json={
            "assignments": [
                {
                    "macro_pattern_id": 1,
                    "phase": 1,
                    "macro_id": 99,
                    "initial_macro_id": 42,
                }
            ]
        },
    )

    assert assignments.status_code == 200
    assert assignments.json()["assignments"][0]["mood"] == "COOL"
    assert published.status_code == 200
    assert published.json()["assignments_updated"] == 1
    assert Path(published.json()["backup_path"]).is_file()
    with sqlite3.connect(database) as connection:
        assert connection.execute(
            "SELECT macro_id, initial_macro_id FROM macro_assign"
        ).fetchone() == (99, 42)


def test_rekordbox_macro_assignments_use_the_configured_preferences_directory(
    tmp_path: Path,
) -> None:
    lighting_directory = tmp_path / "LightingDB"
    lighting_directory.mkdir()
    database = _database(lighting_directory / "macro.db3")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE macro_pattern "
            "(id INTEGER PRIMARY KEY, energy INTEGER, pattern INTEGER)"
        )
        connection.execute("INSERT INTO macro_pattern VALUES (1, 1, 1)")
        connection.execute("INSERT INTO macro_assign VALUES (1, 1, 42, 42)")
    client = TestClient(
        create_app(
            scene_root=tmp_path / "scenes",
            preferences_path=tmp_path / "preferences.json",
        )
    )
    preferences = client.get("/api/preferences").json()
    preferences["macro_database_path"] = str(lighting_directory)

    assert client.put("/api/preferences", json=preferences).status_code == 200
    response = client.get("/api/rekordbox/macro-assignments")

    assert response.status_code == 200
    assert response.json()["database_path"] == str(database)
    assert response.json()["assignments"][0]["macro_name"] == "Test Macro"


def test_frontend_resolves_three_and_orbit_controls_from_one_import_map(
    tmp_path: Path,
) -> None:
    """Les modules Three.js sont résolus nativement par le navigateur."""

    client = TestClient(create_app(scene_root=tmp_path))

    index = client.get("/")
    scene_module = client.get("/src/scene.js")
    fixtures_module = client.get("/src/fixtures.js")
    beams_module = client.get("/src/beams.js")
    main_module = client.get("/src/main.js")

    assert index.status_code == 200
    assert index.headers["cache-control"] == "no-store"
    assert beams_module.headers["cache-control"] == "no-store"
    assert '"three": "/vendor/three/three.module.js"' in index.text
    assert '"three/addons/":' in index.text
    assert client.get("/vendor/three/three.module.js").status_code == 200
    assert 'href="/src/styles.css?v=' in index.text
    assert 'id="loop-enabled"' in index.text
    assert 'class="workspace panel-hidden"' in index.text
    assert 'id="placement-panel"' in index.text
    assert "Configuration scène" in index.text
    assert "F · Faisceau" not in index.text
    assert 'id="placement-panel-hide"' in index.text
    assert 'id="placement-panel-show"' in index.text
    assert 'id="dj-stand-add"' in index.text
    assert 'id="dj-stand-remove"' in index.text
    assert 'id="about-open"' in index.text
    assert "Importer les macros Rekordbox [macro.db3]" in index.text
    assert 'id="about-dialog"' in index.text
    assert 'data-setup-tab="interface"' in index.text
    assert 'data-setup-tab="composer"' not in index.text
    assert 'data-setup-tab="patching"' in index.text
    assert 'data-setup-tab="fixture-grouping"' in index.text
    assert 'id="setup-fixture-grouping-selection"' in index.text
    assert 'id="setup-fixture-grouping-assign"' in index.text
    assert 'id="setup-fixture-grouping-delete"' in index.text
    assert 'id="dmx-interface-type"' in index.text
    assert 'value="enttec_dmx_usb_pro"' in index.text
    assert 'id="dmx-profile-import"' not in index.text
    assert 'id="dmx-rekordbox-import"' in index.text
    assert "Importer le patch Rekordbox" in index.text
    assert 'id="dmx-patch-entries"' in index.text
    assert 'id="dmx-test-connection"' in index.text
    assert 'id="dmx-blackout"' not in index.text
    assert 'id="dmx-disconnect"' not in index.text
    assert 'id="dmx-monitor-toggle"' in index.text
    assert 'id="dmx-monitor-panel"' in index.text
    assert 'id="dmx-monitor-universe"' in index.text
    assert 'id="dmx-monitor-channels"' in index.text
    assert 'id="dmx-connection-toggle"' in index.text
    assert ">Vue DMX</button>" in index.text
    assert ">Vue XML</button>" in index.text
    assert ">Config.</button>" in index.text
    assert 'id="remove-macro"' in index.text
    assert 'id="menu-export-rekordbox"' in index.text
    assert '<option value="es-ES">ES</option>' in index.text
    assert '<option value="es-ES">Español</option>' in index.text
    assert 'id="dmx-footer-state"' in index.text
    assert 'id="dmx-dimmer-open"' in index.text
    assert 'id="dmx-dimmer-panel"' in index.text
    assert "David ROGÉ" in index.text
    assert "about-repository" not in index.text
    about_image = client.get("/images/rect1.png")
    assert about_image.status_code == 200
    assert about_image.headers["content-type"] == "image/png"
    assert 'id="placement-2d-enabled"' in index.text
    assert 'id="placement-snap-enabled"' in index.text
    assert 'id="placement-snap-step"' in index.text
    assert index.text.count('data-placement-view="') == 3
    assert 'from "three"' in scene_module.text
    assert 'from "three/addons/controls/OrbitControls.js"' in scene_module.text
    assert "scene.add(transformControls)" in scene_module.text
    assert "transformControls.getHelper()" not in scene_module.text
    assert 'from "three"' in fixtures_module.text
    assert 'from "three"' in beams_module.text
    assert "onAddDjStand:" in main_module.text
    assert "onRemoveDjStand:" in main_module.text
    assert "fixtureModule.addDjStandFixture" in main_module.text
    assert "fixtureModule.removeDjStandFixture" in main_module.text


def test_v080_simulator_controls_and_runtime_behaviours_are_preserved(
    tmp_path: Path,
) -> None:
    """La séparation du Composer ne doit pas amputer le simulateur 0.8.0."""

    client = TestClient(create_app(scene_root=tmp_path))
    index = client.get("/").text
    main = client.get("/src/main.js").text
    placement_2d = client.get("/src/placement-2d.js").text

    action_ids = ["detach-3d-open", "placement-panel-show", "dmx-dimmer-open"]
    assert all(index.count(f'id="{action_id}"') == 1 for action_id in action_ids)
    assert [index.index(f'id="{action_id}"') for action_id in action_ids] == sorted(
        index.index(f'id="{action_id}"') for action_id in action_ids
    )
    assert 'id="dmx-dimmer-open" type="button" hidden' in index

    assert 'window.addEventListener("osctransport"' in main
    assert "sceneForOscPhrase(" in main
    assert "applyRemoteDisplayState(" in main
    assert "stage.isCameraAnimating" in main
    assert "renderVisualFrame(" in main
    assert "dmxDimmerButton.dataset.displayHidden" in main
    assert "tilt_max: 180" in main

    # Snap the fixture's resulting position, rather than only the pointer delta:
    # this puts the primary object's centre on an actual 2D grid line.
    assert "primaryPoint.x + current.x - drag.start.x" in placement_2d
    assert "primaryPoint.y + current.y - drag.start.y" in placement_2d


def test_composer_is_the_only_feature_family_removed_from_the_frontend(
    tmp_path: Path,
) -> None:
    client = TestClient(create_app(scene_root=tmp_path))

    assert client.get("/src/composer-ui.js").status_code == 404
    assert client.get("/src/composer2-ui.js").status_code == 404
    assert client.get("/api/composer/state").status_code == 404


def test_prism_keeps_a_diffuse_beam_and_a_normalised_projection(
    tmp_path: Path,
) -> None:
    """Le prisme ne doit ni masquer le volume ni multiplier son ouverture."""

    client = TestClient(create_app(scene_root=tmp_path))
    beams = client.get("/src/beams.js").text

    assert "const PRISM_EXTENT = PRISM_OUTER_RADIUS + PRISM_COPY_SCALE" in beams
    assert "mesh.visible = !hasGobo || supplementalCone" in beams
    assert "mesh.visible = intensity > 0.005 && (!hasGobo || supplementalCone)" in beams
    assert "+ offsetX * spreadRadius) / PRISM_EXTENT" in beams
    assert "+ offsetZ * spreadRadius) / PRISM_EXTENT" in beams
    assert "? prismLightAngle" not in beams


def test_placement_api_updates_orients_and_restores_the_active_profile(
    tmp_path: Path,
) -> None:
    """Le profil v2 est validé, persisté puis restauré au redémarrage."""

    client = TestClient(create_app(scene_root=tmp_path))
    profile = client.get("/api/placements").json()
    placement = profile["fixtures"][0]
    placement["mounting_rotation"] = {"x": 180, "y": 15, "z": 0}
    placement["mounting_rotation_order"] = "ZXY"
    placement["beam_orientation"] = {"x": -45, "y": 0, "z": 0}
    placement["prism_intensity"] = 18
    placement["prism_ray_step"] = 60
    placement["invert_tilt"] = True
    placement["pan_limit_min"] = 32
    placement["pan_limit_max"] = 220

    updated = client.put(f"/api/placements/{placement['fixture_id']}", json=placement)
    oriented = client.post(
        f"/api/placements/{placement['fixture_id']}/orient",
        json={"target": {"x": 0, "y": 0, "z": 0}},
    )

    assert updated.status_code == 200
    assert updated.json()["mounting_rotation"]["y"] == 15
    assert oriented.status_code == 200
    restored = (
        TestClient(create_app(scene_root=tmp_path))
        .get("/api/placements")
        .json()["fixtures"][0]
    )
    assert restored["mounting_rotation"]["y"] == 15
    assert restored["mounting_rotation_order"] == "ZXY"
    assert restored["invert_tilt"] is True
    assert restored["pan_limit_min"] == 32
    assert restored["pan_limit_max"] == 220
    assert restored["beam_orientation"] == oriented.json()["beam_orientation"]
    assert restored["prism_intensity"] == 18
    assert restored["prism_ray_step"] == 60


def test_placement_api_loads_a_complete_legacy_profile(tmp_path: Path) -> None:
    """Le menu Charger peut envoyer un profil v1 au backend."""

    client = TestClient(create_app(scene_root=tmp_path))

    response = client.put(
        "/api/placements",
        json={
            "schema_version": 1,
            "fixtures": [
                {
                    "fixture_id": "mh-1",
                    "position": {"x": 1, "y": 2, "z": 3},
                    "rotation": {"x": 180, "y": 0, "z": 0},
                }
            ],
        },
    )

    assert response.status_code == 200
    assert response.json()["schema_version"] == 2
    assert response.json()["fixtures"][0]["mounting_rotation"]["x"] == 180


def test_preferences_are_persisted_outside_the_webview_origin(tmp_path: Path) -> None:
    preferences_path = tmp_path / "support" / "preferences.json"
    client = TestClient(
        create_app(scene_root=tmp_path, preferences_path=preferences_path)
    )
    preferences = {
        "language": "es-ES",
        "bpm": 128,
        "loop": True,
        "beams": False,
        "walls": True,
        "speed": 2,
        "prism_intensity": 72,
        "prism_ray_step": 19,
        "gobo_ray_diffusion": 55,
        "gobo_ray_thickness": 160,
        "link_rotate_with_prism": False,
        "force_prism_for_mh": True,
        "macro_database_path": str(tmp_path / "LightingDB" / "macro.db3"),
        "rekordbox_lighting_path": "",
        "rekordbox_fixture_database_path": "",
        "show_xml_button": False,
        "show_dmx_button": True,
        "show_dmx_dimmer_button": False,
        "show_direct_control_panel": True,
        "remote_display_enabled": True,
        "show_osc_button": True,
        "osc_enabled": False,
        "osc_listen_ip": "127.0.0.1",
        "osc_listen_port": 4460,
    }

    response = client.put("/api/preferences", json=preferences)

    assert response.status_code == 200
    assert preferences_path.is_file()
    restarted_client = TestClient(
        create_app(scene_root=tmp_path, preferences_path=preferences_path)
    )
    assert restarted_client.get("/api/preferences").json() == preferences


def test_concurrent_preferences_updates_use_distinct_temporary_files(
    tmp_path: Path,
) -> None:
    preferences_path = tmp_path / "support" / "preferences.json"
    app = create_app(scene_root=tmp_path, preferences_path=preferences_path)
    client = TestClient(app)
    first = client.get("/api/preferences").json()
    second = dict(first)
    first["language"] = "fr"
    second["language"] = "en-US"

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(
                lambda payload: client.put("/api/preferences", json=payload),
                (first, second),
            )
        )

    assert [response.status_code for response in responses] == [200, 200]
    assert preferences_path.is_file()
    assert json.loads(preferences_path.read_text(encoding="utf-8"))["language"] in {
        "fr",
        "en-US",
    }
    assert list(preferences_path.parent.glob("*.tmp")) == []


def test_detached_3d_view_has_a_stable_title(tmp_path: Path) -> None:
    response = TestClient(create_app(scene_root=tmp_path)).get("/3d-view")

    assert response.status_code == 200
    assert "<title>3D view</title>" in response.text
    assert response.headers["cache-control"] == "no-store"


def test_remote_display_is_gated_and_exposes_a_local_qr_code(tmp_path: Path) -> None:
    client = TestClient(create_app(scene_root=tmp_path))

    assert client.get("/remote").status_code == 200
    assert client.get("/api/remote/frame").status_code == 403
    preferences = client.get("/api/preferences").json()
    preferences["remote_display_enabled"] = True
    assert client.put("/api/preferences", json=preferences).status_code == 200

    status = client.get("/api/remote/status")
    assert status.status_code == 200
    assert status.json()["enabled"] is True
    assert status.json()["url"].endswith("/remote")
    assert client.get("/api/remote/frame").json() == {"frame": None}
    qrcode = client.get("/api/remote/qrcode")
    assert qrcode.status_code == 200
    assert qrcode.headers["content-type"].startswith("image/svg+xml")


def test_remote_websocket_is_rejected_when_remote_display_is_disabled(
    tmp_path: Path,
) -> None:
    client = TestClient(create_app(scene_root=tmp_path))

    with client.websocket_connect("/ws/remote?fps=60") as websocket:
        assert websocket.receive_json() == {
            "detail": "Remote display is disabled"
        }


def test_dmx_api_persists_a_valid_patch_with_an_internal_profile(
    tmp_path: Path,
) -> None:
    FixtureProfileRepository(tmp_path / "support" / "fixtures").import_payload(
        {
            "name": "RGB Par",
            "modes": [
                {
                    "name": "4ch",
                    "shortName": "4ch",
                    "channels": ["Dimmer", "Red", "Green", "Blue"],
                }
            ],
        },
        manufacturer_key="acme",
        fixture_key="rgb-par",
    )
    client = TestClient(
        create_app(
            scene_root=tmp_path,
            dmx_interface_path=tmp_path / "support" / "dmx-interface.json",
            dmx_patch_path=tmp_path / "support" / "dmx-patch.json",
            fixture_profiles_path=tmp_path / "support" / "fixtures",
        )
    )
    patch = {
        "schema_version": 1,
        "entries": [
            {
                "entry_id": "par-left",
                "fixture_id": "par-1",
                "profile_id": "acme/rgb-par",
                "mode": "4ch",
                "universe": 0,
                "address": 1,
                "channel_count": 4,
                "enabled": True,
            }
        ],
    }
    assert client.post("/api/dmx/patch/validate", json=patch).json() == {
        "valid": True,
        "errors": [],
    }
    assert client.put("/api/dmx/patch", json=patch).status_code == 200
    assert client.get("/api/dmx/status").json()["patched_fixtures"] == 1
    assert client.get("/api/dmx/status").json()["output_active"] is False
    auto_address = client.post(
        "/api/dmx/patch/auto-address",
        json={"universe": 0, "channel_count": 4, "patch": patch},
    )
    assert auto_address.json()["address"] == 5


def test_macro_editor_track_capabilities_prefer_physical_patch_over_short_name(
    tmp_path: Path,
) -> None:
    source = _macro_directory(tmp_path / "100020-Test Macro")
    profiles = FixtureProfileRepository(tmp_path / "support" / "fixtures")
    profiles.import_payload(
        {
            "name": "RGB only",
            "modes": [{"name": "3ch", "channels": ["Red", "Green", "Blue"]}],
        },
        manufacturer_key="acme",
        fixture_key="rgb-only",
    )
    profiles.import_payload(
        {
            "name": "Moving spot",
            "modes": [
                {
                    "name": "4ch",
                    "channels": ["Pan", "Tilt", "Gobo Wheel", "Prism Rotation"],
                }
            ],
            "_rekordbox": {
                "channels": [
                    {
                        "number": 3,
                        "name": "Gobo Wheel",
                        "capabilities": [
                            {
                                "function": "SetWheelPosition",
                                "wheel_index": 2,
                                "start_level": 10,
                                "end_level": 19,
                                "start_level_position": 2,
                            }
                        ],
                    }
                ],
                "wheels": {
                    "2": [
                        {"position": 1, "slot_type": 0},
                        {"position": 2, "slot_type": 2},
                        {
                            "position": 3,
                            "slot_type": 1,
                            "name": "Red",
                            "rgb": [255, 0, 0],
                        },
                    ]
                },
            },
        },
        manufacturer_key="acme",
        fixture_key="moving-spot",
    )
    client = TestClient(
        create_app(
            scene_root=tmp_path,
            dmx_patch_path=tmp_path / "support" / "dmx-patch.json",
            fixture_profiles_path=tmp_path / "support" / "fixtures",
        )
    )
    patch = {
        "schema_version": 1,
        "entries": [
            {
                "entry_id": "logical-moving-head",
                "fixture_id": "mh-1",
                "profile_id": "acme/rgb-only",
                "mode": "3ch",
                "universe": 0,
                "address": 1,
                "channel_count": 3,
                "enabled": True,
            },
            {
                "entry_id": "logical-par",
                "fixture_id": "par-1",
                "profile_id": "acme/moving-spot",
                "mode": "4ch",
                "universe": 0,
                "address": 4,
                "channel_count": 4,
                "enabled": True,
            },
        ],
    }
    assert client.put("/api/dmx/patch", json=patch).status_code == 200
    image = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwC"
        "AAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    assert (
        client.put(
            "/api/dmx/patch/gobos/logical-par/2/2",
            content=image,
            headers={"Content-Type": "image/png"},
        ).status_code
        == 200
    )
    assert (
        client.post("/api/scenes/load", json={"path": str(source)}).status_code == 200
    )

    fixtures = {
        fixture["fixture_id"]: fixture
        for fixture in client.get("/api/scenes/debug").json()
    }
    assert fixtures["mh-1"]["capabilities"] == {
        "position": True,
        "rotate": True,
        "gobo": True,
    }
    assert fixtures["par-1"]["capabilities"] == {
        "position": False,
        "rotate": False,
        "gobo": False,
    }
    assert fixtures["mh-1"]["capability_source"] == "rekordbox_logical"
    assert fixtures["par-1"]["capability_source"] == "rekordbox_logical"
    assert fixtures["par-1"]["gobos"][0]["value"] == 10
    assert fixtures["par-1"]["gobos"][0]["label"] == "Gobo 1"
    assert fixtures["par-1"]["gobos"][0]["image_url"].startswith(
        "/api/dmx/patch/gobos/logical-par/2/2?v="
    )
    assert fixtures["par-1"]["colour_wheel"] == [{"hex": "#FF0000", "name": "Red"}]


def test_dmx_api_uploads_and_removes_an_image_for_each_gobo_slot(
    tmp_path: Path,
) -> None:
    support = tmp_path / "support"
    FixtureProfileRepository(support / "fixtures").import_payload(
        {
            "name": "Moving Spot",
            "modes": [{"name": "1ch", "channels": ["Gobo Wheel"]}],
            "_rekordbox": {
                "channels": [
                    {
                        "number": 1,
                        "name": "Gobo Wheel",
                        "capabilities": [
                            {
                                "function": "SetWheelPosition",
                                "wheel_index": 2,
                                "start_level": 10,
                                "end_level": 19,
                                "start_level_position": 2,
                            }
                        ],
                    }
                ],
                "wheels": {
                    "2": [
                        {"position": 1, "slot_type": 0},
                        {"position": 2, "slot_type": 2},
                    ]
                },
            },
        },
        manufacturer_key="acme",
        fixture_key="moving-spot",
    )
    client = TestClient(
        create_app(
            scene_root=tmp_path,
            dmx_patch_path=support / "dmx-patch.json",
            fixture_profiles_path=support / "fixtures",
        )
    )
    patch = {
        "schema_version": 1,
        "entries": [
            {
                "entry_id": "spot-left",
                "fixture_id": "mh-1",
                "profile_id": "acme/moving-spot",
                "mode": "1ch",
                "universe": 0,
                "address": 1,
                "channel_count": 1,
                "enabled": True,
                "gobo_apply_to_identical": True,
            },
            {
                "entry_id": "spot-right",
                "fixture_id": "mh-2",
                "profile_id": "acme/moving-spot",
                "mode": "1ch",
                "universe": 0,
                "address": 2,
                "channel_count": 1,
                "enabled": True,
                "gobo_apply_to_identical": True,
            },
        ],
    }
    assert client.put("/api/dmx/patch", json=patch).status_code == 200
    image = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwC"
        "AAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )

    upload = client.put(
        "/api/dmx/patch/gobos/spot-left/2/2",
        content=image,
        headers={"Content-Type": "image/png"},
    )

    assert upload.status_code == 200
    assert upload.json()["updated_entries"] == 2
    assert upload.json()["gobo_images"]["2:2"].endswith(".png")
    downloaded = client.get("/api/dmx/patch/gobos/spot-left/2/2")
    assert downloaded.content == image
    assert client.get("/api/dmx/patch/gobos/spot-right/2/2").content == image
    assert client.delete("/api/dmx/patch/gobos/spot-left/2/2").json() == {
        "deleted": True,
        "gobo_images": {},
        "updated_entries": 2,
    }
    assert client.get("/api/dmx/patch/gobos/spot-left/2/2").status_code == 404
    assert client.get("/api/dmx/patch/gobos/spot-right/2/2").status_code == 404
    svg = (
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
        b'<circle cx="5" cy="5" r="4" '
        b'style="fill:#fff;stroke-width:2" onload="alert(1)"/>'
        b"</svg>"
    )
    svg_upload = client.put(
        "/api/dmx/patch/gobos/spot-left/2/2",
        content=svg,
        headers={"Content-Type": "image/svg+xml"},
    )
    assert svg_upload.status_code == 200
    cleaned = client.get("/api/dmx/patch/gobos/spot-left/2/2").content
    assert b"circle" in cleaned
    assert b"fill:#fff" in cleaned
    assert b"stroke-width:2" in cleaned
    assert b"onload" not in cleaned
    libraries = client.get("/api/dmx/gobos").json()["fixtures"]
    assert {item["fixture_id"] for item in libraries} == {
        "spot-left",
        "spot-right",
    }
    assert {item["source_fixture_id"] for item in libraries} == {"mh-1", "mh-2"}
    assert all("2" in item["images"] for item in libraries)
    rejected = client.put(
        "/api/dmx/patch/gobos/spot-left/2/2",
        content=b"<svg><script>alert(1)</script></svg>",
        headers={"Content-Type": "image/svg+xml"},
    )
    assert rejected.status_code == 400

    saved_patch = client.get("/api/dmx/patch").json()
    saved_patch["entries"][0]["gobo_apply_to_identical"] = False
    assert client.put("/api/dmx/patch", json=saved_patch).status_code == 200
    assert (
        client.get("/api/dmx/patch").json()["entries"][0]["gobo_apply_to_identical"]
        is False
    )


def test_dmx_output_is_disabled_by_default_and_invalid_patch_is_rejected(
    tmp_path: Path,
) -> None:
    client = TestClient(create_app(scene_root=tmp_path))

    interface = client.get("/api/dmx/interfaces").json()
    assert interface["interface_type"] == "disabled"
    assert interface["enabled"] is False
    assert client.get("/api/dmx/universes").json() == {"universes": []}
    assert client.get("/api/dmx/dimmers").json() == {
        "general": 1.0,
        "mh": 1.0,
        "par": 1.0,
        "bar": 1.0,
        "strobe": 1.0,
        "mirrorball": 1.0,
    }
    saved_dimmers = client.put(
        "/api/dmx/dimmers",
        json={"general": 0.8, "bar": 0.5},
    )
    assert saved_dimmers.status_code == 200
    assert saved_dimmers.json()["general"] == 0.8
    assert saved_dimmers.json()["bar"] == 0.5
    connect = client.post("/api/dmx/connect")
    assert connect.status_code == 400
    assert "explicitement autorisée" in connect.json()["detail"]

    invalid = {
        "schema_version": 1,
        "entries": [
            {
                "entry_id": "unknown",
                "fixture_id": "mh-1",
                "profile_id": "missing/profile",
                "mode": "16ch",
                "universe": 0,
                "address": 510,
                "channel_count": 3,
                "enabled": True,
            }
        ],
    }
    response = client.put("/api/dmx/patch", json=invalid)
    assert response.status_code == 400
    assert "indisponible" in response.json()["detail"]


def test_dmx_interface_save_reports_storage_errors_as_json(
    tmp_path: Path, monkeypatch
) -> None:
    client = TestClient(create_app(scene_root=tmp_path))
    configuration = client.get("/api/dmx/interfaces").json()

    def fail_save(self, config):
        raise PermissionError("lecture seule")

    monkeypatch.setattr(DmxInterfaceStore, "save", fail_save)
    response = client.put("/api/dmx/interface", json=configuration)

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["detail"] == (
        "Impossible d'enregistrer la configuration DMX : lecture seule"
    )


def test_native_data_directory_receives_the_bundled_stage_defaults(
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "application-data"
    client = TestClient(
        create_app(scene_root=tmp_path / "scenes", data_root=data_root)
    )

    patch = client.get("/api/dmx/patch").json()
    placements = client.get("/api/placements").json()

    assert len(patch["entries"]) == 18
    assert len(placements["fixtures"]) == 33
    assert client.get("/api/visual-rig").status_code == 200
    assert (data_root / "config" / "dmx" / "patch.json").is_file()
    assert (data_root / "config" / "placement.json").is_file()
    assert len(list((data_root / "config" / "assets" / "fixtures").rglob("*.json"))) == 10
    assert len(list((data_root / "config" / "dmx" / "gobos").glob("*.svg"))) == 7


def test_bundled_defaults_never_replace_an_existing_configuration(
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "application-data"
    patch_path = data_root / "config" / "dmx" / "patch.json"
    placement_path = data_root / "config" / "placement.json"
    patch_path.parent.mkdir(parents=True)
    placement_path.parent.mkdir(parents=True, exist_ok=True)
    patch_path.write_text('{"schema_version": 1, "entries": []}\n')
    placement_path.write_text('{"schema_version": 2, "fixtures": []}\n')

    client = TestClient(
        create_app(scene_root=tmp_path / "scenes", data_root=data_root)
    )

    assert client.get("/api/dmx/patch").json()["entries"] == []
    assert client.get("/api/placements").json()["fixtures"] != []
    assert '"entries": []' in patch_path.read_text()
    assert '"fixtures": []' in placement_path.read_text()


def test_artnet_connection_test_sends_a_safe_blackout_packet(
    tmp_path: Path,
    monkeypatch,
) -> None:
    actions: list[object] = []

    class FakeArtNetOutput:
        def __init__(self, config) -> None:
            actions.append(("create", config.interface_type.value))

        def connect(self) -> None:
            actions.append("connect")

        def blackout(self, universe_numbers: set[int]) -> int:
            actions.append(("blackout", universe_numbers))
            return 530

        def disconnect(self) -> None:
            actions.append("disconnect")

    monkeypatch.setattr(simulator_api, "ArtNetOutput", FakeArtNetOutput)
    client = TestClient(create_app(scene_root=tmp_path))
    configuration = client.get("/api/dmx/interfaces").json()
    configuration.update(
        {
            "interface_type": "artnet",
            "artnet_host": "127.0.0.1",
            "artnet_port": 6454,
        }
    )

    response = client.post("/api/dmx/test", json=configuration)

    assert response.status_code == 200
    assert response.json() == {
        "interface_type": "artnet",
        "bytes_sent": 530,
    }
    assert actions == [
        ("create", "artnet"),
        "connect",
        ("blackout", {0}),
        "disconnect",
    ]
    assert client.get("/api/dmx/status").json()["connected"] is False


def _macro_xml() -> str:
    return """<LightingEditModel ver="1.0"><Brightness><PointBlock xleft="0" xright="4"><Point x="0" y="0" type="1"/><Point x="4" y="1" type="3"/></PointBlock></Brightness><Colour><ColourBlock xleft="0" colourleft="-65536" xright="4" colourright="-16776961"/></Colour><Strobe><StrobeBlock xleft="0" strobeleft="0" xright="4" stroberight="1"/></Strobe></LightingEditModel>"""


def _macro_directory(path: Path) -> Path:
    path.mkdir()
    for fixture_type in ("Moving Head", "Par Light", "Bar Light"):
        for index in range(1, 5):
            (path / f"{index}-{fixture_type} {index}").write_text(
                _macro_xml(), encoding="utf-8"
            )
    return path
