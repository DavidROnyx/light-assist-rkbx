"""Inventaire des macros Rekordbox stockées sous forme de répertoires."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from rblg.models.xml import FileParseStatus
from rblg.parser import LightingLibraryParser

MacroStatus = Literal["valid", "incomplete", "invalid"]
EXPECTED_FIXTURE_COUNT = 12
_SYSTEM_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}


@dataclass(frozen=True, slots=True)
class MacroSummary:
    """État observable d'un répertoire de macro Rekordbox."""

    macro_id: str
    path: Path
    fixture_count: int
    fixture_files: tuple[str, ...]
    status: MacroStatus
    warnings: tuple[str, ...]
    intensity: str
    mood: str
    phase: str
    group_key: str


def scan_macros(root: Path) -> tuple[MacroSummary, ...]:
    """Considère chaque sous-répertoire direct comme une macro potentielle."""

    if not root.is_dir():
        return ()
    return tuple(
        scan_macro(path)
        for path in sorted(root.iterdir())
        if path.is_dir() and not path.name.startswith(".")
    )


def scan_macro(path: Path) -> MacroSummary:
    """Inspecte tous les fichiers d'une macro sans dépendre de leur extension."""

    if not path.is_dir():
        raise NotADirectoryError(f"Le chemin de macro n'est pas un dossier: {path}")
    parser = LightingLibraryParser()
    fixture_files: list[str] = []
    warnings: list[str] = []
    for file_path in sorted(path.iterdir()):
        if not file_path.is_file() or _is_system_file(file_path):
            continue
        parsed = parser.parse_file(file_path)
        if parsed.document is not None and _local_name(parsed.document.root.tag) == (
            "LightingEditModel"
        ):
            fixture_files.append(file_path.name)
            continue
        if parsed.status is FileParseStatus.EMPTY:
            reason = "fichier vide"
        elif parsed.status is FileParseStatus.INVALID_XML:
            reason = f"XML invalide: {parsed.message}"
        elif parsed.document is not None:
            reason = f"racine XML inattendue: {parsed.document.root.tag}"
        else:
            reason = f"fichier ignoré ({parsed.status.value})"
        warnings.append(f"{file_path.name}: {reason}")

    fixture_count = len(fixture_files)
    if fixture_count == 0:
        status: MacroStatus = "invalid"
        warnings.append("Aucun document LightingEditModel valide")
    elif warnings or fixture_count < EXPECTED_FIXTURE_COUNT:
        status = "incomplete"
        if fixture_count < EXPECTED_FIXTURE_COUNT:
            warnings.append(
                f"{fixture_count} fixture(s) détectée(s), "
                f"{EXPECTED_FIXTURE_COUNT} attendues au minimum"
            )
    else:
        status = "valid"
    intensity, mood, phase, group_key = _macro_classification(path.name)
    return MacroSummary(
        macro_id=_macro_id(path.name),
        path=path,
        fixture_count=fixture_count,
        fixture_files=tuple(fixture_files),
        status=status,
        warnings=tuple(warnings),
        intensity=intensity,
        mood=mood,
        phase=phase,
        group_key=group_key,
    )


def _is_system_file(path: Path) -> bool:
    return path.name.startswith(".") or path.name in _SYSTEM_FILES


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _macro_id(directory_name: str) -> str:
    match = re.match(r"-?\d+", directory_name)
    return match.group() if match is not None else directory_name


def _macro_classification(directory_name: str) -> tuple[str, str, str, str]:
    """Extrait intensité, mood et phase des noms de macros Pioneer."""

    label = re.sub(r"^-?\d+\s*-\s*", "", directory_name).strip()
    tokens = label.split()
    intensity_values = {"LOW", "MID", "HIGH"}
    mood_values = {
        "COOL",
        "NATURAL",
        "HOT",
        "SUBTLE",
        "WARM",
        "VIVID",
        "CLUB1",
        "CLUB2",
    }
    intensity = next(
        (token.upper() for token in tokens if token.upper() in intensity_values),
        "",
    )
    mood = next(
        (token.upper() for token in reversed(tokens) if token.upper() in mood_values),
        "",
    )
    phase_tokens = [
        token for token in tokens if token.upper() not in {intensity, mood} - {""}
    ]
    phase = " ".join(phase_tokens).strip() or label or directory_name
    group_key = f"{intensity}-{mood}" if intensity and mood else mood or "OTHER"
    return intensity, mood, phase, group_key
