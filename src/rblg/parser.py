"""Lecture tolérante de bibliothèques Rekordbox Lighting non typées."""

from __future__ import annotations

import logging
from pathlib import Path

from lxml import etree

from rblg.models.xml import (
    FileParseResult,
    FileParseStatus,
    LibraryParseResult,
    ParsedXmlDocument,
    XmlNode,
)

LOGGER = logging.getLogger(__name__)


class LightingLibraryParser:
    """Parse les fichiers XML Pioneer sans leur attribuer de signification métier."""

    def parse_file(self, path: Path) -> FileParseResult:
        """Lit un fichier et retourne son arbre ou la raison de son exclusion."""

        if path.name.startswith("."):
            return FileParseResult(path=path, status=FileParseStatus.IGNORED)
        if path.stat().st_size == 0:
            return FileParseResult(path=path, status=FileParseStatus.EMPTY)

        parser = etree.XMLParser(
            recover=False,
            remove_blank_text=False,
            resolve_entities=False,
            no_network=True,
        )
        try:
            tree = etree.parse(str(path), parser)
        except (OSError, etree.XMLSyntaxError) as error:
            message = str(error)
            LOGGER.warning("Impossible de parser %s: %s", path, message)
            return FileParseResult(
                path=path,
                status=FileParseStatus.INVALID_XML,
                message=message,
            )

        document_info = tree.docinfo
        document = ParsedXmlDocument(
            path=path,
            root=self._build_node(tree.getroot()),
            xml_version=document_info.xml_version,
            encoding=document_info.encoding,
        )
        return FileParseResult(
            path=path,
            status=FileParseStatus.PARSED,
            document=document,
        )

    def parse_library(self, root_path: Path) -> LibraryParseResult:
        """Analyse récursivement tous les fichiers d'une bibliothèque.

        Les fichiers vides, cachés ou XML invalides sont conservés dans le résultat
        pour que l'état réel de la bibliothèque soit visible à l'utilisateur.
        """

        if not root_path.is_dir():
            raise NotADirectoryError(
                f"Le chemin de bibliothèque n'est pas un dossier: {root_path}"
            )

        files = tuple(
            self.parse_file(path)
            for path in sorted(root_path.rglob("*"))
            if path.is_file()
        )
        LOGGER.info("%d fichiers analysés dans %s", len(files), root_path)
        return LibraryParseResult(root_path=root_path, files=files)

    def _build_node(self, element: etree._Element) -> XmlNode:
        """Convertit récursivement un élément lxml en arbre Python immuable."""

        children = tuple(
            self._build_node(child) for child in element if isinstance(child.tag, str)
        )
        return XmlNode(
            tag=str(element.tag),
            attributes={
                str(attribute_name): str(attribute_value)
                for attribute_name, attribute_value in element.attrib.items()
            },
            text=(
                element.text.strip() if element.text and element.text.strip() else None
            ),
            children=children,
        )
