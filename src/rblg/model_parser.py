"""Transformation contrôlée de l'arbre générique vers le modèle LightingEditModel."""

from __future__ import annotations

from rblg.models.lighting import (
    Brightness,
    Colour,
    ColourBlock,
    Gobo,
    GoboBlock,
    LightingScene,
    MovementBlock,
    Point,
    PointBlock,
    Position,
    Rotate,
    RotateBlock,
    Strobe,
    StrobeBlock,
)
from rblg.models.scalars import XmlDecimal, XmlInteger, XmlText
from rblg.models.xml import ParsedXmlDocument, XmlNode


class LightingModelError(ValueError):
    """Indique qu'un arbre ne correspond pas à la structure observée."""


class LightingSceneParser:
    """Convertit un ``LightingEditModel`` XML en objets métier strictement typés."""

    def parse(self, document: ParsedXmlDocument) -> LightingScene:
        """Construit une scène en vérifiant toutes les balises et tous les attributs."""

        root = document.root
        self._expect_tag(root, "LightingEditModel")
        version = XmlText.parse(self._attributes(root, {"ver"})["ver"])
        children = list(root.children)
        required = ("Brightness", "Colour", "Strobe")
        if tuple(child.tag for child in children[:3]) != required:
            raise LightingModelError(
                "LightingEditModel doit commencer par Brightness, Colour, Strobe"
            )
        if any(
            child.tag not in {*required, "Position", "Rotate", "Gobo"}
            for child in children
        ):
            raise LightingModelError("Enfant LightingEditModel inconnu")

        position, rotate, gobo = self._optional_root_components(children[3:])
        return LightingScene(
            version=version,
            brightness=self._parse_brightness(children[0]),
            colour=self._parse_colour(children[1]),
            strobe=self._parse_strobe(children[2]),
            position=position,
            rotate=rotate,
            gobo=gobo,
            xml_version=document.xml_version,
            encoding=document.encoding,
        )

    def _optional_root_components(
        self, children: list[XmlNode]
    ) -> tuple[Position | None, Rotate | None, Gobo | None]:
        """Lit les suffixes optionnels en conservant leur ordre imposé par le corpus."""

        expected = ("Position", "Rotate", "Gobo")
        tags = tuple(child.tag for child in children)
        if tags != expected[: len(tags)]:
            raise LightingModelError(
                "Les composants optionnels ne respectent pas l'ordre Pioneer observé"
            )
        position = self._parse_position(children[0]) if len(children) >= 1 else None
        rotate = self._parse_rotate(children[1]) if len(children) >= 2 else None
        gobo = self._parse_gobo(children[2]) if len(children) >= 3 else None
        return position, rotate, gobo

    def _parse_brightness(self, node: XmlNode) -> Brightness:
        self._expect(node, "Brightness", set(), ("PointBlock",))
        return Brightness(point_block=self._parse_point_block(node.children[0]))

    def _parse_point_block(self, node: XmlNode) -> PointBlock:
        attrs = self._expect(node, "PointBlock", {"xleft", "xright"}, None)
        self._expect_children(node, "Point")
        return PointBlock(
            xleft=XmlDecimal.parse(attrs["xleft"]),
            xright=XmlDecimal.parse(attrs["xright"]),
            points=[self._parse_point(child) for child in node.children],
        )

    def _parse_point(self, node: XmlNode) -> Point:
        attrs = self._expect(node, "Point", {"x", "y", "type"}, ())
        y_lexical = attrs["y"]
        return Point(
            x=XmlDecimal.parse(attrs["x"]),
            y=XmlDecimal.parse(y_lexical) if y_lexical else None,
            point_type=XmlInteger.parse(attrs["type"]),
            y_lexical=y_lexical,
        )

    def _parse_colour(self, node: XmlNode) -> Colour:
        self._expect(node, "Colour", set(), None)
        self._expect_children(node, "ColourBlock")
        return Colour(
            blocks=[self._parse_colour_block(child) for child in node.children]
        )

    def _parse_colour_block(self, node: XmlNode) -> ColourBlock:
        attrs = self._expect(
            node,
            "ColourBlock",
            {"xleft", "colourleft", "xright", "colourright"},
            (),
        )
        return ColourBlock(
            xleft=XmlDecimal.parse(attrs["xleft"]),
            colourleft=XmlInteger.parse(attrs["colourleft"]),
            xright=XmlDecimal.parse(attrs["xright"]),
            colourright=XmlInteger.parse(attrs["colourright"]),
        )

    def _parse_strobe(self, node: XmlNode) -> Strobe:
        self._expect(node, "Strobe", set(), None)
        self._expect_children(node, "StrobeBlock")
        return Strobe(
            blocks=[self._parse_strobe_block(child) for child in node.children]
        )

    def _parse_strobe_block(self, node: XmlNode) -> StrobeBlock:
        attrs = self._expect(
            node,
            "StrobeBlock",
            {"xleft", "strobeleft", "xright", "stroberight"},
            (),
        )
        return StrobeBlock(
            xleft=XmlDecimal.parse(attrs["xleft"]),
            strobeleft=XmlDecimal.parse(attrs["strobeleft"]),
            xright=XmlDecimal.parse(attrs["xright"]),
            stroberight=XmlDecimal.parse(attrs["stroberight"]),
        )

    def _parse_position(self, node: XmlNode) -> Position:
        self._expect(node, "Position", set(), None)
        self._expect_children(node, "MovementBlock")
        return Position(
            blocks=[self._parse_movement_block(child) for child in node.children]
        )

    def _parse_movement_block(self, node: XmlNode) -> MovementBlock:
        required = {
            "xleft",
            "xright",
            "pattern",
            "width",
            "height",
            "offset_x",
            "offset_y",
            "round_angle",
            "offset_angle",
            "period_time",
            "frequency_x",
            "frequency_y",
            "phase_x",
            "phase_y",
            "type",
            "direction",
        }
        attrs = self._expect(
            node, "MovementBlock", required | {"relative", "start_angle"}, ()
        )
        missing = required - attrs.keys()
        if missing:
            raise LightingModelError(
                f"Attributs MovementBlock manquants: {sorted(missing)}"
            )
        return MovementBlock(
            xleft=XmlDecimal.parse(attrs["xleft"]),
            xright=XmlDecimal.parse(attrs["xright"]),
            pattern=XmlText.parse(attrs["pattern"]),
            width=XmlInteger.parse(attrs["width"]),
            height=XmlInteger.parse(attrs["height"]),
            offset_x=XmlInteger.parse(attrs["offset_x"]),
            offset_y=XmlInteger.parse(attrs["offset_y"]),
            round_angle=XmlInteger.parse(attrs["round_angle"]),
            offset_angle=XmlInteger.parse(attrs["offset_angle"]),
            period_time=XmlInteger.parse(attrs["period_time"]),
            frequency_x=XmlInteger.parse(attrs["frequency_x"]),
            frequency_y=XmlInteger.parse(attrs["frequency_y"]),
            phase_x=XmlInteger.parse(attrs["phase_x"]),
            phase_y=XmlInteger.parse(attrs["phase_y"]),
            movement_type=XmlText.parse(attrs["type"]),
            direction=XmlText.parse(attrs["direction"]),
            relative=(
                XmlInteger.parse(attrs["relative"]) if "relative" in attrs else None
            ),
            start_angle=(
                XmlInteger.parse(attrs["start_angle"])
                if "start_angle" in attrs
                else None
            ),
        )

    def _parse_rotate(self, node: XmlNode) -> Rotate:
        self._expect(node, "Rotate", set(), None)
        self._expect_children(node, "RotateBlock")
        return Rotate(
            blocks=[self._parse_rotate_block(child) for child in node.children]
        )

    def _parse_rotate_block(self, node: XmlNode) -> RotateBlock:
        attrs = self._expect(
            node, "RotateBlock", {"xleft", "rotateleft", "xright", "rotateright"}, ()
        )
        return RotateBlock(
            XmlDecimal.parse(attrs["xleft"]),
            XmlDecimal.parse(attrs["rotateleft"]),
            XmlDecimal.parse(attrs["xright"]),
            XmlDecimal.parse(attrs["rotateright"]),
        )

    def _parse_gobo(self, node: XmlNode) -> Gobo:
        self._expect(node, "Gobo", set(), None)
        self._expect_children(node, "GoboBlock")
        return Gobo(blocks=[self._parse_gobo_block(child) for child in node.children])

    def _parse_gobo_block(self, node: XmlNode) -> GoboBlock:
        attrs = self._expect(node, "GoboBlock", {"xleft", "goboindex", "xright"}, ())
        return GoboBlock(
            XmlDecimal.parse(attrs["xleft"]),
            XmlInteger.parse(attrs["goboindex"]),
            XmlDecimal.parse(attrs["xright"]),
        )

    def _expect(
        self,
        node: XmlNode,
        tag: str,
        attributes: set[str],
        children: tuple[str, ...] | None,
    ) -> dict[str, str]:
        self._expect_tag(node, tag)
        attrs = self._attributes(node, attributes)
        if (
            children is not None
            and tuple(child.tag for child in node.children) != children
        ):
            raise LightingModelError(f"Enfants inattendus dans {tag}")
        return attrs

    def _expect_children(self, node: XmlNode, tag: str) -> None:
        if any(child.tag != tag for child in node.children):
            raise LightingModelError(f"Enfant inattendu dans {node.tag}")

    def _expect_tag(self, node: XmlNode, tag: str) -> None:
        if node.tag != tag:
            raise LightingModelError(f"Balise attendue {tag}, reçue {node.tag}")

    def _attributes(self, node: XmlNode, allowed: set[str]) -> dict[str, str]:
        unexpected = node.attributes.keys() - allowed
        if unexpected:
            raise LightingModelError(
                f"Attributs inconnus dans {node.tag}: {sorted(unexpected)}"
            )
        return node.attributes
