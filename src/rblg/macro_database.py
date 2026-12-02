"""Import et export transactionnels des macros dans ``macro.db3`` Rekordbox."""

from __future__ import annotations

import logging
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from rblg.model_parser import LightingSceneParser
from rblg.parser import LightingLibraryParser

LOGGER = logging.getLogger(__name__)
_MACRO_DIRECTORY = re.compile(r"^(?P<id>\d+)-(?P<name>.+)$")
_FIXTURE_FILE = re.compile(r"^(?P<id>\d+)-(?P<name>.+)$")
_REQUIRED_TABLES = {
    "macro": {"id", "name", "beats", "fixed", "thumbnail", "preset", "enabled"},
    "macro_fixture": {"id", "name"},
    "macro_data": {"id", "macro_id", "macro_fixture_id", "data"},
}
DEFAULT_MACRO_DATABASE_PATH = Path(
    "/Users/davidroge/Library/Application Support/Pioneer/rekordbox6/LightingDB/"
    "macro.db3"
)


@dataclass(frozen=True, slots=True)
class MacroReference:
    """Identifiant et nom d'une macro de la base Rekordbox."""

    macro_id: int
    name: str


@dataclass(frozen=True, slots=True)
class DatabaseExportResult:
    """Résumé de l'export brut d'une ou plusieurs macros."""

    macros: tuple[MacroReference, ...]
    files_written: int


@dataclass(frozen=True, slots=True)
class DatabaseImportResult:
    """Résumé d'un import, y compris lorsqu'il est simulé."""

    macros: tuple[MacroReference, ...]
    files_imported: int
    dry_run: bool
    macros_created: int


@dataclass(frozen=True, slots=True)
class DatabasePurgeResult:
    """Résumé d'une suppression bornée des anciennes macros générées."""

    macro_ids: tuple[int, ...]
    macro_data_deleted: int
    dry_run: bool


@dataclass(frozen=True, slots=True)
class DatabaseDeleteResult:
    """Résumé de la suppression de macros sélectionnées par leur nom."""

    macros: tuple[MacroReference, ...]
    macro_data_deleted: int
    dry_run: bool


@dataclass(frozen=True, slots=True)
class MacroAssignment:
    """Affectation Rekordbox globale d'une phase vers une scène."""

    macro_pattern_id: int
    phase: int
    intensity: str
    mood: str
    macro_id: int
    macro_name: str
    initial_macro_id: int
    initial_macro_name: str


@dataclass(frozen=True, slots=True)
class MacroAssignmentUpdate:
    """Choix utilisateur validable avant publication dans Rekordbox."""

    macro_pattern_id: int
    phase: int
    macro_id: int
    initial_macro_id: int


@dataclass(frozen=True, slots=True)
class MacroAssignmentPublishResult:
    """Résumé d'une publication et emplacement de sa sauvegarde."""

    assignments_updated: int
    backup_path: Path


@dataclass(frozen=True, slots=True)
class _MacroImport:
    """Contenu entièrement validé d'un répertoire à injecter."""

    reference: MacroReference
    fixtures: tuple[tuple[int, str], ...]
    beats: int


class MacroDatabaseService:
    """Accès explicite aux trois tables utilisées par les scripts de référence."""

    _INTENSITIES = {1: "HIGH", 2: "MID", 3: "LOW"}
    _MOODS = {
        1: "COOL",
        2: "NATURAL",
        3: "HOT",
        4: "SUBTLE",
        5: "WARM",
        6: "VIVID",
        7: "CLUB1",
        8: "CLUB2",
        99: "AMBIENT",
    }

    def macro_assignments(self, database_path: Path) -> tuple[MacroAssignment, ...]:
        """Retourne les affectations globales avec leurs libellés Rekordbox."""

        with closing(self._connect(database_path)) as connection:
            rows = connection.execute("""
                SELECT a.macro_pattern_id, a.phase, p.energy, p.pattern,
                       a.macro_id, selected.name,
                       a.initial_macro_id, initial.name
                FROM macro_assign a
                JOIN macro_pattern p ON p.id = a.macro_pattern_id
                LEFT JOIN macro selected ON selected.id = a.macro_id
                LEFT JOIN macro initial ON initial.id = a.initial_macro_id
                ORDER BY p.energy, p.pattern, a.phase
                """).fetchall()
        return tuple(
            MacroAssignment(
                macro_pattern_id=int(row[0]),
                phase=int(row[1]),
                intensity=self._INTENSITIES.get(int(row[2]), str(row[2])),
                mood=self._MOODS.get(int(row[3]), str(row[3])),
                macro_id=int(row[4]),
                macro_name=str(row[5] or ""),
                initial_macro_id=int(row[6]),
                initial_macro_name=str(row[7] or ""),
            )
            for row in rows
        )

    def publish_macro_assignments(
        self,
        database_path: Path,
        updates: tuple[MacroAssignmentUpdate, ...],
    ) -> MacroAssignmentPublishResult:
        """Sauvegarde puis publie atomiquement des affectations globales."""

        if not updates:
            raise ValueError("Aucune affectation de macro à enregistrer")
        targets = {(item.macro_pattern_id, item.phase) for item in updates}
        if len(targets) != len(updates):
            raise ValueError("Une même phase Rekordbox est affectée plusieurs fois")
        database = database_path.expanduser().resolve()
        backup = database.with_name(
            f"{database.name}.backup-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}"
        )
        with closing(self._connect(database)) as connection:
            existing = {
                (int(row[0]), int(row[1])): int(row[2])
                for row in connection.execute(
                    "SELECT macro_pattern_id, phase, initial_macro_id "
                    "FROM macro_assign"
                )
            }
            macro_ids = {item.macro_id for item in updates}
            available = {
                int(row[0])
                for row in connection.execute(
                    "SELECT m.id FROM macro m "
                    "WHERE m.id IN ({}) AND m.enabled = 1 "
                    "AND EXISTS (SELECT 1 FROM macro_data d "
                    "WHERE d.macro_id = m.id)".format(
                        ", ".join("?" for _ in macro_ids),
                    ),
                    tuple(macro_ids),
                )
            }
            for item in updates:
                target = (item.macro_pattern_id, item.phase)
                if target not in existing:
                    raise ValueError("Emplacement Rekordbox inconnu")
                if existing[target] != item.initial_macro_id:
                    raise ValueError(
                        "L'affectation Rekordbox a changé depuis son chargement"
                    )
                if item.macro_id not in available:
                    raise ValueError(
                        f"La macro {item.macro_id} est absente, inactive ou vide"
                    )
            with sqlite3.connect(backup) as backup_connection:
                connection.backup(backup_connection)
            try:
                with connection:
                    connection.executemany(
                        "UPDATE macro_assign SET macro_id = ? "
                        "WHERE macro_pattern_id = ? AND phase = ? "
                        "AND initial_macro_id = ?",
                        [
                            (
                                item.macro_id,
                                item.macro_pattern_id,
                                item.phase,
                                item.initial_macro_id,
                            )
                            for item in updates
                        ],
                    )
            except Exception:
                backup.unlink(missing_ok=True)
                raise
        return MacroAssignmentPublishResult(len(updates), backup)

    def export_macros(
        self,
        database_path: Path,
        output_directory: Path,
        macro_ids: tuple[int, ...] = (),
        macro_name: str | None = None,
    ) -> DatabaseExportResult:
        """Exporte les XML ``macro_data`` sans les réinterpréter ni les modifier."""

        with closing(self._connect(database_path)) as connection:
            fixtures = self._fixture_names(connection)
            macros = self._select_macros(connection, macro_ids, macro_name)
            if not macros:
                raise ValueError("Aucune macro ne correspond à la sélection")
            data = {
                macro.macro_id: self._macro_data(connection, macro.macro_id, fixtures)
                for macro in macros
            }

        targets = [
            (macro, output_directory / _macro_directory_name(macro)) for macro in macros
        ]
        existing = [directory for _, directory in targets if directory.exists()]
        if existing:
            raise FileExistsError(f"Le dossier d'export existe déjà: {existing[0]}")
        output_directory.mkdir(parents=True, exist_ok=True)
        files_written = 0
        for macro, directory in targets:
            directory.mkdir()
            for fixture_id, fixture_name, xml in data[macro.macro_id]:
                (directory / f"{fixture_id}-{fixture_name}").write_text(
                    xml, encoding="utf-8"
                )
                files_written += 1
        LOGGER.info("%d macros exportées vers %s", len(macros), output_directory)
        return DatabaseExportResult(tuple(macros), files_written)

    def import_macros(
        self,
        database_path: Path,
        source_directory: Path,
        macro_ids: tuple[int, ...] = (),
        macro_name: str | None = None,
        dry_run: bool = False,
    ) -> DatabaseImportResult:
        """Crée les macros absentes et remplace leurs données transactionnellement."""

        if not source_directory.is_dir():
            raise NotADirectoryError(f"Dossier source introuvable: {source_directory}")
        with closing(self._connect(database_path)) as connection:
            fixtures = self._fixture_names(connection)
            imports = self._read_imports(
                source_directory, fixtures, macro_ids, macro_name
            )
            existing = self._existing_macro_ids(connection)
            created = tuple(
                item.reference
                for item in imports
                if item.reference.macro_id not in existing
            )
            if not dry_run:
                with connection:
                    for reference in created:
                        macro_import = next(
                            item
                            for item in imports
                            if item.reference.macro_id == reference.macro_id
                        )
                        connection.execute(
                            "INSERT INTO macro "
                            "(id, name, beats, fixed, thumbnail, preset, enabled) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (
                                reference.macro_id,
                                reference.name,
                                macro_import.beats,
                                0,
                                "USER_SCENE.png",
                                0,
                                1,
                            ),
                        )
                    for macro_import in imports:
                        connection.execute(
                            "UPDATE macro SET beats = ? WHERE id = ?",
                            (macro_import.beats, macro_import.reference.macro_id),
                        )
                        connection.execute(
                            "DELETE FROM macro_data WHERE macro_id = ?",
                            (macro_import.reference.macro_id,),
                        )
                        connection.executemany(
                            "INSERT INTO macro_data "
                            "(macro_id, macro_fixture_id, data) VALUES (?, ?, ?)",
                            [
                                (macro_import.reference.macro_id, fixture_id, xml)
                                for fixture_id, xml in macro_import.fixtures
                            ],
                        )
        references = tuple(item.reference for item in imports)
        return DatabaseImportResult(
            macros=references,
            files_imported=sum(len(item.fixtures) for item in imports),
            dry_run=dry_run,
            macros_created=len(created),
        )

    def purge_legacy_chatgpt(
        self,
        database_path: Path,
        first_id: int,
        scene_count: int,
        dry_run: bool = False,
    ) -> DatabasePurgeResult:
        """Supprime uniquement les macros ``chatgpt`` dans une plage explicite."""

        if first_id < 0 or scene_count <= 0:
            raise ValueError("La plage de purge doit être strictement positive")
        last_id = first_id + scene_count - 1
        with closing(self._connect(database_path)) as connection:
            macros = tuple(
                int(row[0])
                for row in connection.execute(
                    "SELECT id FROM macro WHERE id BETWEEN ? AND ? AND name = ? "
                    "ORDER BY id",
                    (first_id, last_id, "chatgpt"),
                )
            )
            if not macros:
                return DatabasePurgeResult((), 0, dry_run)
            placeholders = ", ".join("?" for _ in macros)
            data_count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM macro_data WHERE macro_id IN "
                    f"({placeholders})",
                    macros,
                ).fetchone()[0]
            )
            if not dry_run:
                with connection:
                    connection.execute(
                        "DELETE FROM macro_event WHERE macro_data_id IN "
                        "(SELECT id FROM macro_data WHERE macro_id IN "
                        f"({placeholders}))",
                        macros,
                    )
                    connection.execute(
                        f"DELETE FROM macro_assign WHERE macro_id IN ({placeholders})",
                        macros,
                    )
                    connection.execute(
                        f"DELETE FROM macro_data WHERE macro_id IN ({placeholders})",
                        macros,
                    )
                    connection.execute(
                        f"DELETE FROM macro WHERE id IN ({placeholders})", macros
                    )
        return DatabasePurgeResult(macros, data_count, dry_run)

    def delete_macros(
        self,
        database_path: Path,
        name_expression: str,
        dry_run: bool = False,
    ) -> DatabaseDeleteResult:
        """Supprime les macros dont le nom correspond à une expression avec ``*``."""

        if not name_expression:
            raise ValueError("L'expression de nom ne peut pas être vide")
        name_pattern = _wildcard_pattern(name_expression)
        with closing(self._connect(database_path)) as connection:
            macros = tuple(
                MacroReference(int(row[0]), str(row[1]))
                for row in connection.execute("SELECT id, name FROM macro ORDER BY id")
                if name_pattern.fullmatch(str(row[1])) is not None
            )
            if not macros:
                return DatabaseDeleteResult((), 0, dry_run)
            macro_ids = tuple(macro.macro_id for macro in macros)
            placeholders = ", ".join("?" for _ in macro_ids)
            data_count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM macro_data WHERE macro_id IN "
                    f"({placeholders})",
                    macro_ids,
                ).fetchone()[0]
            )
            if not dry_run:
                with connection:
                    self._delete_macro_relations(connection, macro_ids, placeholders)
        return DatabaseDeleteResult(macros, data_count, dry_run)

    def delete_macro_ids(
        self,
        database_path: Path,
        macro_ids: tuple[int, ...],
    ) -> DatabaseDeleteResult:
        """Supprime précisément les macros désignées par leurs identifiants."""

        if not macro_ids:
            return DatabaseDeleteResult((), 0, False)
        unique_ids = tuple(dict.fromkeys(macro_ids))
        placeholders = ", ".join("?" for _ in unique_ids)
        with closing(self._connect(database_path)) as connection:
            macros = tuple(
                MacroReference(int(row[0]), str(row[1]))
                for row in connection.execute(
                    f"SELECT id, name FROM macro WHERE id IN ({placeholders}) "
                    "ORDER BY id",
                    unique_ids,
                )
            )
            if not macros:
                return DatabaseDeleteResult((), 0, False)
            found_ids = tuple(macro.macro_id for macro in macros)
            found_placeholders = ", ".join("?" for _ in found_ids)
            data_count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM macro_data WHERE macro_id IN "
                    f"({found_placeholders})",
                    found_ids,
                ).fetchone()[0]
            )
            with connection:
                self._delete_macro_relations(
                    connection,
                    found_ids,
                    found_placeholders,
                )
        return DatabaseDeleteResult(macros, data_count, False)

    def _delete_macro_relations(
        self,
        connection: sqlite3.Connection,
        macro_ids: tuple[int, ...],
        placeholders: str,
    ) -> None:
        """Supprime les données et références optionnelles avant les macros."""

        tables = {
            str(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if "macro_event" in tables:
            connection.execute(
                "DELETE FROM macro_event WHERE macro_data_id IN "
                "(SELECT id FROM macro_data WHERE macro_id IN "
                f"({placeholders}))",
                macro_ids,
            )
        if "macro_assign" in tables:
            columns = {
                str(row[1])
                for row in connection.execute("PRAGMA table_info(macro_assign)")
            }
            conditions = [
                f"{column} IN ({placeholders})"
                for column in ("macro_id", "initial_macro_id")
                if column in columns
            ]
            if conditions:
                connection.execute(
                    f"DELETE FROM macro_assign WHERE {' OR '.join(conditions)}",
                    macro_ids * len(conditions),
                )
        connection.execute(
            f"DELETE FROM macro_data WHERE macro_id IN ({placeholders})",
            macro_ids,
        )
        connection.execute(f"DELETE FROM macro WHERE id IN ({placeholders})", macro_ids)

    def _connect(self, database_path: Path) -> sqlite3.Connection:
        if not database_path.is_file():
            raise FileNotFoundError(f"Base SQLite introuvable: {database_path}")
        connection = sqlite3.connect(database_path)
        try:
            self._validate_schema(connection)
        except Exception:
            connection.close()
            raise
        return connection

    def _validate_schema(self, connection: sqlite3.Connection) -> None:
        for table, columns in _REQUIRED_TABLES.items():
            result = connection.execute(f"PRAGMA table_info({table})").fetchall()
            found = {str(row[1]) for row in result}
            if not columns.issubset(found):
                raise ValueError(
                    f"Schéma macro.db3 incompatible pour {table}: "
                    f"colonnes attendues {sorted(columns)}"
                )

    def _fixture_names(self, connection: sqlite3.Connection) -> dict[int, str]:
        return {
            int(row[0]): str(row[1])
            for row in connection.execute("SELECT id, name FROM macro_fixture")
        }

    def _select_macros(
        self,
        connection: sqlite3.Connection,
        macro_ids: tuple[int, ...],
        macro_name: str | None,
    ) -> list[MacroReference]:
        query = "SELECT id, name FROM macro"
        parameters: tuple[object, ...] = ()
        if macro_ids:
            placeholders = ", ".join("?" for _ in macro_ids)
            query += f" WHERE id IN ({placeholders})"
            parameters = tuple(macro_ids)
        elif macro_name is not None:
            query += " WHERE LOWER(name) LIKE ?"
            parameters = (f"%{macro_name.lower()}%",)
        query += " ORDER BY id"
        return [
            MacroReference(int(row[0]), str(row[1]))
            for row in connection.execute(query, parameters)
        ]

    def _macro_data(
        self,
        connection: sqlite3.Connection,
        macro_id: int,
        fixtures: dict[int, str],
    ) -> list[tuple[int, str, str]]:
        result: list[tuple[int, str, str]] = []
        for fixture_id, data in connection.execute(
            "SELECT macro_fixture_id, data FROM macro_data "
            "WHERE macro_id = ? ORDER BY macro_fixture_id",
            (macro_id,),
        ):
            fixture = fixtures.get(int(fixture_id))
            if fixture is None:
                raise ValueError(f"Fixture inconnue dans macro_data: {fixture_id}")
            if not isinstance(data, str):
                raise ValueError("macro_data.data doit être du texte XML")
            result.append((int(fixture_id), fixture, data))
        return result

    def _read_imports(
        self,
        source_directory: Path,
        fixtures: dict[int, str],
        macro_ids: tuple[int, ...],
        macro_name: str | None,
    ) -> tuple[_MacroImport, ...]:
        imports: list[_MacroImport] = []
        parser = LightingLibraryParser()
        for directory in sorted(source_directory.iterdir()):
            if not directory.is_dir():
                continue
            match = _MACRO_DIRECTORY.fullmatch(directory.name)
            if match is None:
                LOGGER.warning("Dossier ignoré (nom invalide): %s", directory)
                continue
            reference = MacroReference(int(match["id"]), match["name"])
            if macro_ids and reference.macro_id not in macro_ids:
                continue
            if (
                macro_name is not None
                and macro_name.lower() not in reference.name.lower()
            ):
                continue
            fixture_data, beats = self._read_fixture_files(directory, fixtures, parser)
            imports.append(_MacroImport(reference, fixture_data, beats))
        if not imports:
            raise ValueError("Aucune macro de répertoire ne correspond à la sélection")
        return tuple(imports)

    def _read_fixture_files(
        self,
        directory: Path,
        fixtures: dict[int, str],
        parser: LightingLibraryParser,
    ) -> tuple[tuple[tuple[int, str], ...], int]:
        fixture_data: list[tuple[int, str]] = []
        seen_ids: set[int] = set()
        durations: set[Decimal] = set()
        model_parser = LightingSceneParser()
        for file_path in sorted(directory.iterdir()):
            if not file_path.is_file():
                continue
            match = _FIXTURE_FILE.fullmatch(file_path.name)
            if match is None:
                raise ValueError(f"Nom de fixture invalide: {file_path.name}")
            fixture_id = int(match["id"])
            if fixture_id not in fixtures:
                raise ValueError(f"Fixture absente de macro_fixture: {fixture_id}")
            if fixture_id in seen_ids:
                raise ValueError(f"Fixture dupliquée dans {directory}: {fixture_id}")
            parsed = parser.parse_file(file_path)
            if parsed.document is None:
                raise ValueError(f"XML LightingEditModel invalide: {file_path}")
            try:
                scene = model_parser.parse(parsed.document)
            except ValueError as error:
                raise ValueError(
                    f"XML LightingEditModel invalide: {file_path}"
                ) from error
            fixture_data.append((fixture_id, file_path.read_text(encoding="utf-8")))
            seen_ids.add(fixture_id)
            durations.add(scene.duration)
        if not fixture_data:
            raise ValueError(f"Aucun fichier de fixture dans {directory}")
        if len(durations) != 1:
            raise ValueError(f"Durées XML incohérentes dans {directory}")
        return tuple(fixture_data), _beats_from_duration(durations.pop())

    def _existing_macro_ids(self, connection: sqlite3.Connection) -> set[int]:
        """Retourne les IDs déjà présents avant l'import transactionnel."""

        return {int(row[0]) for row in connection.execute("SELECT id FROM macro")}


def _macro_directory_name(macro: MacroReference) -> str:
    """Construit un nom de dossier sûr, sans transformer un nom Rekordbox."""

    if not macro.name.strip():
        return f"{macro.macro_id}-Macro"
    if Path(macro.name).name != macro.name:
        raise ValueError(f"Nom de macro inutilisable comme dossier: {macro.name!r}")
    return f"{macro.macro_id}-{macro.name}"


def _wildcard_pattern(expression: str) -> re.Pattern[str]:
    """Compile une expression littérale où seul ``*`` est un joker."""

    parts = (re.escape(part) for part in expression.split("*"))
    return re.compile(".*".join(parts), re.IGNORECASE | re.DOTALL)


def _beats_from_duration(duration: Decimal) -> int:
    """Convertit une durée LightingEditModel entière en champ ``macro.beats``."""

    if duration <= 0 or duration != duration.to_integral_value():
        raise ValueError(
            f"La durée XML doit être un nombre entier de beats: {duration}"
        )
    return int(duration)
