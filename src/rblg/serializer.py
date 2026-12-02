"""Sérialisation du modèle objet LightingEditModel vers XML."""

from __future__ import annotations

from typing import cast

from lxml import etree

from rblg.models.lighting import (
    ColourBlock,
    GoboBlock,
    LightingScene,
    MovementBlock,
    Point,
    RotateBlock,
    StrobeBlock,
)


class LightingSceneXmlSerializer:
    """Réexporte l'intégralité du modèle sans éliminer de blocs ou attributs."""

    def to_bytes(self, scene: LightingScene) -> bytes:
        """Sérialise une scène dans le format XML observé.

        Les scalaires non modifiés réutilisent leur lexème d'origine. Les espaces
        de présentation du fichier source ne font pas partie du modèle métier.
        """

        root = self._element("LightingEditModel", {"ver": scene.version.as_xml()})
        brightness = etree.SubElement(root, "Brightness")
        point_block = scene.brightness.point_block
        point_node = etree.SubElement(
            brightness,
            "PointBlock",
            xleft=point_block.xleft.as_xml(),
            xright=point_block.xright.as_xml(),
        )
        for point in point_block.points:
            self._append_point(point_node, point)

        colour = etree.SubElement(root, "Colour")
        for colour_block in scene.colour.blocks:
            self._append_colour_block(colour, colour_block)

        strobe = etree.SubElement(root, "Strobe")
        for strobe_block in scene.strobe.blocks:
            self._append_strobe_block(strobe, strobe_block)

        if scene.position is not None:
            position = etree.SubElement(root, "Position")
            for movement_block in scene.position.blocks:
                self._append_movement_block(position, movement_block)
        if scene.rotate is not None:
            rotate = etree.SubElement(root, "Rotate")
            for rotate_block in scene.rotate.blocks:
                self._append_rotate_block(rotate, rotate_block)
        if scene.gobo is not None:
            gobo = etree.SubElement(root, "Gobo")
            for gobo_block in scene.gobo.blocks:
                self._append_gobo_block(gobo, gobo_block)

        return cast(
            bytes,
            etree.tostring(
                root,
                encoding=scene.encoding or "UTF-8",
                xml_declaration=scene.xml_version is not None,
                pretty_print=True,
            ),
        )

    def _append_point(self, parent: etree._Element, point: Point) -> None:
        etree.SubElement(
            parent,
            "Point",
            x=point.x.as_xml(),
            y=point.y.as_xml() if point.y is not None else point.y_lexical,
            type=point.point_type.as_xml(),
        )

    def _append_colour_block(self, parent: etree._Element, block: ColourBlock) -> None:
        etree.SubElement(
            parent,
            "ColourBlock",
            xleft=block.xleft.as_xml(),
            colourleft=block.colourleft.as_xml(),
            xright=block.xright.as_xml(),
            colourright=block.colourright.as_xml(),
        )

    def _append_strobe_block(self, parent: etree._Element, block: StrobeBlock) -> None:
        etree.SubElement(
            parent,
            "StrobeBlock",
            xleft=block.xleft.as_xml(),
            strobeleft=block.strobeleft.as_xml(),
            xright=block.xright.as_xml(),
            stroberight=block.stroberight.as_xml(),
        )

    def _append_movement_block(
        self, parent: etree._Element, block: MovementBlock
    ) -> None:
        attributes = {
            "xleft": block.xleft.as_xml(),
            "xright": block.xright.as_xml(),
            "pattern": block.pattern.as_xml(),
            "width": block.width.as_xml(),
            "height": block.height.as_xml(),
            "offset_x": block.offset_x.as_xml(),
            "offset_y": block.offset_y.as_xml(),
            "round_angle": block.round_angle.as_xml(),
            "offset_angle": block.offset_angle.as_xml(),
            "period_time": block.period_time.as_xml(),
            "frequency_x": block.frequency_x.as_xml(),
            "frequency_y": block.frequency_y.as_xml(),
            "phase_x": block.phase_x.as_xml(),
            "phase_y": block.phase_y.as_xml(),
            "type": block.movement_type.as_xml(),
            "direction": block.direction.as_xml(),
        }
        if block.relative is not None:
            attributes["relative"] = block.relative.as_xml()
        if block.start_angle is not None:
            attributes["start_angle"] = block.start_angle.as_xml()
        etree.SubElement(parent, "MovementBlock", attrib=attributes)

    def _append_rotate_block(self, parent: etree._Element, block: RotateBlock) -> None:
        etree.SubElement(
            parent,
            "RotateBlock",
            xleft=block.xleft.as_xml(),
            rotateleft=block.rotateleft.as_xml(),
            xright=block.xright.as_xml(),
            rotateright=block.rotateright.as_xml(),
        )

    def _append_gobo_block(self, parent: etree._Element, block: GoboBlock) -> None:
        etree.SubElement(
            parent,
            "GoboBlock",
            xleft=block.xleft.as_xml(),
            goboindex=block.goboindex.as_xml(),
            xright=block.xright.as_xml(),
        )

    def _element(self, tag: str, attributes: dict[str, str]) -> etree._Element:
        return etree.Element(tag, attrib=attributes)
