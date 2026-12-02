"""Modèle objet complet, fondé exclusivement sur le corpus LightingEditModel."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from rblg.models.scalars import XmlDecimal, XmlInteger, XmlText


@dataclass(slots=True)
class Point:
    """Point de la courbe de luminosité observée dans un ``PointBlock``."""

    x: XmlDecimal
    y: XmlDecimal | None
    point_type: XmlInteger
    y_lexical: str = ""


@dataclass(slots=True)
class PointBlock:
    """Intervalle et points ordonnés de luminosité."""

    xleft: XmlDecimal
    xright: XmlDecimal
    points: list[Point] = field(default_factory=list)


@dataclass(slots=True)
class Brightness:
    """Composant obligatoire de luminosité."""

    point_block: PointBlock


@dataclass(slots=True)
class ColourBlock:
    """Intervalle colorimétrique, sans interprétation du code couleur Pioneer."""

    xleft: XmlDecimal
    colourleft: XmlInteger
    xright: XmlDecimal
    colourright: XmlInteger


@dataclass(slots=True)
class Colour:
    """Collection ordonnée de blocs colorimétriques."""

    blocks: list[ColourBlock] = field(default_factory=list)


@dataclass(slots=True)
class StrobeBlock:
    """Intervalle de valeurs de stroboscope."""

    xleft: XmlDecimal
    strobeleft: XmlDecimal
    xright: XmlDecimal
    stroberight: XmlDecimal


@dataclass(slots=True)
class Strobe:
    """Collection ordonnée de blocs de stroboscope."""

    blocks: list[StrobeBlock] = field(default_factory=list)


@dataclass(slots=True)
class MovementBlock:
    """Bloc de mouvement tel qu'encodé par les fichiers Pioneer observés."""

    xleft: XmlDecimal
    xright: XmlDecimal
    pattern: XmlText
    width: XmlInteger
    height: XmlInteger
    offset_x: XmlInteger
    offset_y: XmlInteger
    round_angle: XmlInteger
    offset_angle: XmlInteger
    period_time: XmlInteger
    frequency_x: XmlInteger
    frequency_y: XmlInteger
    phase_x: XmlInteger
    phase_y: XmlInteger
    movement_type: XmlText
    direction: XmlText
    relative: XmlInteger | None = None
    start_angle: XmlInteger | None = None


@dataclass(slots=True)
class Position:
    """Collection ordonnée de blocs de mouvement."""

    blocks: list[MovementBlock] = field(default_factory=list)


@dataclass(slots=True)
class RotateBlock:
    """Intervalle de rotation."""

    xleft: XmlDecimal
    rotateleft: XmlDecimal
    xright: XmlDecimal
    rotateright: XmlDecimal


@dataclass(slots=True)
class Rotate:
    """Collection ordonnée de blocs de rotation."""

    blocks: list[RotateBlock] = field(default_factory=list)


@dataclass(slots=True)
class GoboBlock:
    """Intervalle portant un index de gobo."""

    xleft: XmlDecimal
    goboindex: XmlInteger
    xright: XmlDecimal


@dataclass(slots=True)
class Gobo:
    """Collection ordonnée de blocs gobo."""

    blocks: list[GoboBlock] = field(default_factory=list)


@dataclass(slots=True)
class LightingScene:
    """Macro ``LightingEditModel`` complète et modifiable."""

    version: XmlText
    brightness: Brightness
    colour: Colour
    strobe: Strobe
    position: Position | None = None
    rotate: Rotate | None = None
    gobo: Gobo | None = None
    xml_version: str | None = "1.0"
    encoding: str | None = "UTF-8"

    @property
    def duration(self) -> Decimal:
        """Retourne la borne temporelle maximale réellement présente."""

        endpoints = [self.brightness.point_block.xright.value]
        for colour_block in self.colour.blocks:
            endpoints.append(colour_block.xright.value)
        for strobe_block in self.strobe.blocks:
            endpoints.append(strobe_block.xright.value)
        if self.position is not None:
            endpoints.extend(
                movement_block.xright.value for movement_block in self.position.blocks
            )
        if self.rotate is not None:
            endpoints.extend(
                rotate_block.xright.value for rotate_block in self.rotate.blocks
            )
        if self.gobo is not None:
            endpoints.extend(gobo_block.xright.value for gobo_block in self.gobo.blocks)
        return max(endpoints)
