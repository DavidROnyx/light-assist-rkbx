"""Modèles structurels XML, sans interprétation du format Pioneer."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path


class FileParseStatus(StrEnum):
    """Résultat du traitement d'un fichier de la bibliothèque."""

    PARSED = "parsed"
    EMPTY = "empty"
    INVALID_XML = "invalid_xml"
    IGNORED = "ignored"


@dataclass(frozen=True, slots=True)
class XmlNode:
    """Noeud XML générique préservant balise, attributs, texte et descendants."""

    tag: str
    attributes: dict[str, str]
    text: str | None
    children: tuple[XmlNode, ...] = ()


@dataclass(frozen=True, slots=True)
class ParsedXmlDocument:
    """Document XML analysé avec son chemin d'origine et son arbre Python."""

    path: Path
    root: XmlNode
    xml_version: str | None
    encoding: str | None


@dataclass(frozen=True, slots=True)
class FileParseResult:
    """Issue de l'analyse d'un fichier, y compris les fichiers non XML."""

    path: Path
    status: FileParseStatus
    document: ParsedXmlDocument | None = None
    message: str | None = None


@dataclass(frozen=True, slots=True)
class LibraryParseResult:
    """Résultats complets d'une analyse de répertoire, sans arrêt prématuré."""

    root_path: Path
    files: tuple[FileParseResult, ...] = field(default_factory=tuple)

    @property
    def documents(self) -> tuple[ParsedXmlDocument, ...]:
        """Retourne les seuls documents XML valides."""

        return tuple(
            result.document for result in self.files if result.document is not None
        )
