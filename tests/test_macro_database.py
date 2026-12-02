"""Tests transactionnels de l'import et de l'export ``macro.db3``."""

import sqlite3
from pathlib import Path

from rblg.macro_database import MacroAssignmentUpdate, MacroDatabaseService


def test_database_export_and_import_round_trip(tmp_path: Path) -> None:
    """Les données XML sont exportées puis remplacées dans une transaction."""

    database = _database(tmp_path / "macro.db3")
    service = MacroDatabaseService()
    exported = service.export_macros(database, tmp_path / "export", macro_ids=(42,))

    macro_directory = tmp_path / "export" / "42-Test Macro"
    assert exported.files_written == 2
    assert {path.name for path in macro_directory.iterdir()} == {
        "1-Par Light 1",
        "11-Moving Head 1",
    }
    updated = _xml("0.75")
    (macro_directory / "1-Par Light 1").write_text(updated, encoding="utf-8")

    imported = service.import_macros(database, tmp_path / "export", macro_ids=(42,))

    assert imported.files_imported == 2
    with sqlite3.connect(database) as connection:
        rows = connection.execute(
            "SELECT macro_fixture_id, data FROM macro_data WHERE macro_id = 42 "
            "ORDER BY macro_fixture_id"
        ).fetchall()
        beats = connection.execute("SELECT beats FROM macro WHERE id = 42").fetchone()[
            0
        ]
    assert rows == [(1, updated), (11, _xml("1"))]
    assert beats == 1


def test_database_import_dry_run_and_missing_macro_creation_are_safe(
    tmp_path: Path,
) -> None:
    """Le dry-run n'écrit rien et une macro absente reçoit son profil utilisateur."""

    database = _database(tmp_path / "macro.db3")
    source = tmp_path / "source" / "42-Test Macro"
    source.mkdir(parents=True)
    (source / "1-Par Light 1").write_text(_xml("0.25"), encoding="utf-8")
    service = MacroDatabaseService()

    result = service.import_macros(database, source.parent, dry_run=True)
    assert result.dry_run
    assert _macro_data(database, 42) == [(1, _xml("0")), (11, _xml("1"))]

    created = tmp_path / "created" / "99-New Macro"
    created.mkdir(parents=True)
    (created / "1-Par Light 1").write_text(_xml("0.5"), encoding="utf-8")
    imported = service.import_macros(database, created.parent)

    assert imported.macros_created == 1
    with sqlite3.connect(database) as connection:
        macro = connection.execute(
            "SELECT id, name, beats, fixed, thumbnail, preset, enabled "
            "FROM macro WHERE id = 99"
        ).fetchone()
    assert macro == (99, "New Macro", 1, 0, "USER_SCENE.png", 0, 1)
    assert _macro_data(database, 99) == [(1, _xml("0.5"))]
    assert _macro_data(database, 42) == [(1, _xml("0")), (11, _xml("1"))]


def test_database_purge_legacy_only_removes_chatgpt_in_the_requested_range(
    tmp_path: Path,
) -> None:
    """La purge ne touche ni les autres noms ni les IDs hors plage."""

    database = _database(tmp_path / "macro.db3")
    with sqlite3.connect(database) as connection:
        connection.executemany(
            "INSERT INTO macro VALUES (?, ?, 32, 0, 'USER_SCENE.png', 0, 1)",
            [(100020, "chatgpt"), (100021, "other"), (100070, "chatgpt")],
        )
        connection.executemany(
            "INSERT INTO macro_data (macro_id, macro_fixture_id, data) "
            "VALUES (?, 1, ?)",
            [(100020, _xml("0.1")), (100021, _xml("0.2")), (100070, _xml("0.3"))],
        )

    result = MacroDatabaseService().purge_legacy_chatgpt(database, 100020, 50)

    assert result.macro_ids == (100020,)
    assert result.macro_data_deleted == 1
    with sqlite3.connect(database) as connection:
        remaining = connection.execute(
            "SELECT id, name FROM macro WHERE id >= 100020 ORDER BY id"
        ).fetchall()
    assert remaining == [(100021, "other"), (100070, "chatgpt")]


def test_database_export_accepts_an_unnamed_rekordbox_macro(tmp_path: Path) -> None:
    """Les entrées système sans nom ne bloquent pas l'import direct de la base."""

    database = _database(tmp_path / "macro.db3")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO macro VALUES (43, '', 32, 0, 'USER_SCENE.png', 0, 1)"
        )
        connection.execute(
            "INSERT INTO macro_data (macro_id, macro_fixture_id, data) "
            "VALUES (43, 1, ?)",
            (_xml("0.5"),),
        )

    MacroDatabaseService().export_macros(database, tmp_path / "export")

    assert (tmp_path / "export" / "43-Macro" / "1-Par Light 1").is_file()


def test_database_delete_matches_wildcard_and_removes_related_rows(
    tmp_path: Path,
) -> None:
    """Le joker cible plusieurs noms et leurs données liées, sans toucher aux autres."""

    database = _database(tmp_path / "macro.db3")
    with sqlite3.connect(database) as connection:
        connection.executemany(
            "INSERT INTO macro VALUES (?, ?, 32, 0, 'USER_SCENE.png', 0, 1)",
            [
                (43, "Festival Intro"),
                (44, "festival Finale"),
                (45, "Festival%Literal"),
                (46, "Club Intro"),
            ],
        )
        connection.executemany(
            "INSERT INTO macro_data (id, macro_id, macro_fixture_id, data) "
            "VALUES (?, ?, 1, ?)",
            [
                (100, 43, _xml("0.1")),
                (101, 44, _xml("0.2")),
                (102, 45, _xml("0.3")),
                (103, 46, _xml("0.4")),
            ],
        )
        connection.executemany(
            "INSERT INTO macro_event (macro_data_id) VALUES (?)", [(100,), (101,)]
        )
        connection.executemany(
            "INSERT INTO macro_assign (macro_id, initial_macro_id) VALUES (?, ?)",
            [(43, 46), (46, 44), (46, 46)],
        )

    result = MacroDatabaseService().delete_macros(database, "festival *")

    assert [(macro.macro_id, macro.name) for macro in result.macros] == [
        (43, "Festival Intro"),
        (44, "festival Finale"),
    ]
    assert result.macro_data_deleted == 2
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT id FROM macro ORDER BY id").fetchall() == [
            (42,),
            (45,),
            (46,),
        ]
        assert connection.execute("SELECT * FROM macro_event").fetchall() == []
        assert connection.execute(
            "SELECT macro_id, initial_macro_id FROM macro_assign"
        ).fetchall() == [(46, 46)]


def test_database_delete_dry_run_and_literal_sql_wildcards(tmp_path: Path) -> None:
    """Le dry-run préserve la base et les caractères SQL restent littéraux."""

    database = _database(tmp_path / "macro.db3")
    with sqlite3.connect(database) as connection:
        connection.executemany(
            "INSERT INTO macro VALUES (?, ?, 32, 0, 'USER_SCENE.png', 0, 1)",
            [(43, "Macro%Test"), (44, "Macro_Test")],
        )

    result = MacroDatabaseService().delete_macros(database, "Macro%*", dry_run=True)

    assert [macro.macro_id for macro in result.macros] == [43]
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM macro").fetchone()[0] == 3


def test_database_delete_accepts_exact_macro_ids(tmp_path: Path) -> None:
    database = _database(tmp_path / "macro.db3")
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO macro VALUES (43, 'Other', 32, 0, "
            "'USER_SCENE.png', 0, 1)"
        )
        connection.execute(
            "INSERT INTO macro_data (macro_id, macro_fixture_id, data) "
            "VALUES (43, 1, ?)",
            (_xml("0.5"),),
        )

    result = MacroDatabaseService().delete_macro_ids(database, (43,))

    assert [macro.macro_id for macro in result.macros] == [43]
    assert _macro_data(database, 43) == []
    assert _macro_data(database, 42)


def test_macro_assignments_are_backed_up_and_published_transactionally(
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
            (_xml("0.8"),),
        )
        connection.execute("INSERT INTO macro_assign VALUES (1, 1, 42, 42)")
    service = MacroDatabaseService()

    assignments = service.macro_assignments(database)
    result = service.publish_macro_assignments(
        database,
        (MacroAssignmentUpdate(1, 1, 99, 42),),
    )

    assert assignments[0].intensity == "HIGH"
    assert assignments[0].mood == "COOL"
    assert result.assignments_updated == 1
    assert result.backup_path.is_file()
    with sqlite3.connect(database) as connection:
        assert connection.execute(
            "SELECT macro_id, initial_macro_id FROM macro_assign"
        ).fetchone() == (99, 42)
    with sqlite3.connect(result.backup_path) as connection:
        assert connection.execute(
            "SELECT macro_id, initial_macro_id FROM macro_assign"
        ).fetchone() == (42, 42)


def _database(path: Path) -> Path:
    with sqlite3.connect(path) as connection:
        connection.executescript("""
            CREATE TABLE macro (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                beats INTEGER,
                fixed INTEGER,
                thumbnail TEXT,
                preset INTEGER,
                enabled INTEGER
            );
            CREATE TABLE macro_fixture (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE macro_data (
                id INTEGER PRIMARY KEY,
                macro_id INTEGER NOT NULL,
                macro_fixture_id INTEGER NOT NULL,
                data TEXT NOT NULL
            );
            CREATE TABLE macro_assign (
                macro_pattern_id INTEGER,
                phase INTEGER,
                macro_id INTEGER,
                initial_macro_id INTEGER
            );
            CREATE TABLE macro_event (
                macro_data_id INTEGER,
                kind INTEGER,
                beat_num INTEGER,
                sequence_num INTEGER,
                value1 INTEGER,
                interval INTEGER,
                value2 INTEGER
            );
            """)
        connection.execute(
            "INSERT INTO macro VALUES (42, 'Test Macro', 32, 0, 'USER_SCENE.png', 0, 1)"
        )
        connection.executemany(
            "INSERT INTO macro_fixture VALUES (?, ?)",
            [(1, "Par Light 1"), (11, "Moving Head 1")],
        )
        connection.executemany(
            "INSERT INTO macro_data (macro_id, macro_fixture_id, data) "
            "VALUES (42, ?, ?)",
            [(1, _xml("0")), (11, _xml("1"))],
        )
    return path


def _macro_data(database: Path, macro_id: int) -> list[tuple[int, str]]:
    with sqlite3.connect(database) as connection:
        return connection.execute(
            "SELECT macro_fixture_id, data FROM macro_data WHERE macro_id = ? "
            "ORDER BY macro_fixture_id",
            (macro_id,),
        ).fetchall()


def _xml(brightness: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<LightingEditModel ver="1.0">
  <Brightness><PointBlock xleft="0" xright="1">
    <Point x="0" y="{brightness}" type="1"/>
  </PointBlock></Brightness>
  <Colour/>
  <Strobe/>
</LightingEditModel>
"""
