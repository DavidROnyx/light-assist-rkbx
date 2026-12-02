"""Contrat d'édition fidèle des pistes temporelles LightingEditModel."""

from __future__ import annotations

import json
import os
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from rblg.model_parser import LightingSceneParser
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
from rblg.parser import LightingLibraryParser
from rblg.serializer import LightingSceneXmlSerializer


class BrightnessPointPayload(BaseModel):
    x: str
    y: str | None
    point_type: int = Field(alias="type")


class IntervalPayload(BaseModel):
    xleft: str
    xright: str

    @model_validator(mode="after")
    def validate_interval(self) -> IntervalPayload:
        if _decimal(self.xleft) > _decimal(self.xright):
            raise ValueError("xleft doit être inférieur ou égal à xright")
        return self


class ColourBlockPayload(IntervalPayload):
    colourleft: int
    colourright: int


class StrobeBlockPayload(IntervalPayload):
    strobeleft: str
    stroberight: str


class MovementBlockPayload(IntervalPayload):
    pattern: str
    width: int
    height: int
    offset_x: int
    offset_y: int
    round_angle: int
    offset_angle: int
    period_time: int
    frequency_x: int
    frequency_y: int
    phase_x: int
    phase_y: int
    movement_type: str = Field(alias="type")
    direction: str
    relative: int | None = None
    start_angle: int | None = None


class MovementPresetRequest(BaseModel):
    preset: Literal[
        "Circle",
        "Eight",
        "Line",
        "Line2",
        "Diamond",
        "Square",
        "SquareChoppy",
        "Leaf",
        "Lissajous",
    ]
    block: MovementBlockPayload


def convert_movement_preset(request: MovementPresetRequest) -> MovementBlockPayload:
    """Compile un preset géométrique/sinusoïdal en MovementBlock Rekordbox."""

    common = {
        "pattern": request.preset,
        "movement_type": "Loop",
        "period_time": (
            request.block.period_time if request.block.period_time > 0 else 2000
        ),
    }
    parameters = {
        "Circle": {
            "frequency_x": 1,
            "frequency_y": 1,
            "phase_x": 0,
            "phase_y": 90,
        },
        "Eight": {
            "frequency_x": 2,
            "frequency_y": 3,
            "phase_x": 90,
            "phase_y": 0,
        },
        "Line": {
            "height": 0,
            "frequency_x": 1,
            "frequency_y": 1,
            "phase_x": 0,
            "phase_y": 0,
        },
        "Line2": {
            "frequency_x": 2,
            "frequency_y": 3,
            "phase_x": 90,
            "phase_y": 0,
        },
        "Square": {
            "frequency_x": 1,
            "frequency_y": 1,
            "phase_x": 0,
            "phase_y": 90,
        },
        "SquareChoppy": {
            "frequency_x": 2,
            "frequency_y": 3,
            "phase_x": 90,
            "phase_y": 0,
        },
        "Diamond": {
            "frequency_x": 1,
            "frequency_y": 1,
            "phase_x": 0,
            "phase_y": 90,
        },
        "Leaf": {
            "frequency_x": 2,
            "frequency_y": 3,
            "phase_x": 90,
            "phase_y": 0,
        },
        "Lissajous": {
            "frequency_x": 2,
            "frequency_y": 3,
            "phase_x": 90,
            "phase_y": 0,
        },
    }[request.preset]
    if request.preset != "Line" and request.block.height == 0:
        parameters["height"] = request.block.width or 50
    return request.block.model_copy(update={**common, **parameters})


class RotateBlockPayload(IntervalPayload):
    rotateleft: str
    rotateright: str


class GoboBlockPayload(IntervalPayload):
    goboindex: int


FIXTURE_GROUP_COUNT = 16
GLOBAL_FIXTURE_GROUP_KEY = "__fixture_groups__"


class FixtureGroup(BaseModel):
    """Groupe de fixtures compatible avec la composition historique."""

    group_id: str = Field(pattern=r"^G(?:[1-9]|1[0-6])$")
    name: str = Field(default="", max_length=40)
    fixture_ids: tuple[str, ...] = ()


class FixtureGroupStore:
    """Lit et met à jour les groupes dans le stockage des compositions."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self, macro_key: str) -> tuple[FixtureGroup, ...]:
        composition = self._payload().get(macro_key, {})
        raw_groups = (
            composition.get("groups", []) if isinstance(composition, dict) else []
        )
        by_id: dict[str, FixtureGroup] = {}
        for raw_group in raw_groups if isinstance(raw_groups, list) else ():
            try:
                group = FixtureGroup.model_validate(raw_group)
            except ValueError:
                continue
            by_id[group.group_id] = group
        return tuple(
            by_id.get(f"G{index}", FixtureGroup(group_id=f"G{index}"))
            for index in range(1, FIXTURE_GROUP_COUNT + 1)
        )

    def load_shared(self) -> tuple[FixtureGroup, ...]:
        """Charge les groupes globaux ou récupère le meilleur ancien jeu par macro."""

        payload = self._payload()
        if GLOBAL_FIXTURE_GROUP_KEY in payload:
            return self.load(GLOBAL_FIXTURE_GROUP_KEY)
        legacy_keys = [key for key in payload if key != GLOBAL_FIXTURE_GROUP_KEY]
        if not legacy_keys:
            return self.load(GLOBAL_FIXTURE_GROUP_KEY)
        legacy_key = max(
            legacy_keys,
            key=lambda key: sum(bool(group.fixture_ids) for group in self.load(key)),
        )
        return self.load(legacy_key)

    def save_shared(self, groups: tuple[FixtureGroup, ...]) -> None:
        """Persiste l'unique configuration de groupes utilisée par l'application."""

        self.save(GLOBAL_FIXTURE_GROUP_KEY, groups)

    def save(self, macro_key: str, groups: tuple[FixtureGroup, ...]) -> None:
        by_id = {group.group_id: group for group in groups}
        expected = {f"G{index}" for index in range(1, FIXTURE_GROUP_COUNT + 1)}
        if set(by_id) != expected or len(groups) != FIXTURE_GROUP_COUNT:
            raise ValueError("Les groupes G1 à G16 doivent être fournis une seule fois")
        payload = self._payload()
        composition = payload.get(macro_key, {})
        if not isinstance(composition, dict):
            composition = {}
        composition["groups"] = [
            by_id[f"G{index}"].model_dump(mode="json")
            for index in range(1, FIXTURE_GROUP_COUNT + 1)
        ]
        payload[macro_key] = composition
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.path)

    def _payload(self) -> dict[str, object]:
        if not self.path.is_file():
            return {}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}


class MacroEditorDocument(BaseModel):
    """Sous-ensemble éditable en phase 1, sans perte des pistes futures."""

    fixture_id: str
    filename: str
    version: str
    duration: str
    brightness_xleft: str
    brightness_xright: str
    brightness: list[BrightnessPointPayload]
    colours: list[ColourBlockPayload]
    strobes: list[StrobeBlockPayload]
    movements: list[MovementBlockPayload] = Field(default_factory=list)
    rotations: list[RotateBlockPayload] = Field(default_factory=list)
    gobos: list[GoboBlockPayload] = Field(default_factory=list)
    has_position: bool = False
    has_rotate: bool = False
    has_gobo: bool = False

    @model_validator(mode="after")
    def validate_tracks(self) -> MacroEditorDocument:
        duration = _decimal(self.duration)
        if duration <= 0:
            raise ValueError("La durée doit être strictement positive")
        if len(self.brightness) < 2:
            raise ValueError("La luminosité doit contenir au moins deux points")
        left = _decimal(self.brightness_xleft)
        right = _decimal(self.brightness_xright)
        if left > right or right > duration:
            raise ValueError("Bornes de luminosité invalides")
        previous: Decimal | None = None
        for point in self.brightness:
            x = _decimal(point.x)
            if previous is not None and x < previous:
                raise ValueError("Les points de luminosité doivent être ordonnés")
            if not left <= x <= right:
                raise ValueError("Point de luminosité hors de ses bornes")
            if point.y is not None and not Decimal("0") <= _decimal(point.y) <= Decimal(
                "1"
            ):
                raise ValueError("La luminosité doit être comprise entre 0 et 1")
            previous = x
        for block in (
            *self.colours,
            *self.strobes,
            *self.movements,
            *self.rotations,
            *self.gobos,
        ):
            if _decimal(block.xright) > duration:
                raise ValueError("Bloc placé après la fin de la macro")
        for block in self.strobes:
            for value in (block.strobeleft, block.stroberight):
                if not Decimal("0") <= _decimal(value) <= Decimal("1"):
                    raise ValueError("Le strobe doit être compris entre 0 et 1")
        for block in self.rotations:
            for value in (block.rotateleft, block.rotateright):
                if not Decimal("0") <= _decimal(value) <= Decimal("1"):
                    raise ValueError("La rotation doit être comprise entre 0 et 1")
        return self


class MacroEditorCodec:
    """Transpose un XML existant vers l'éditeur et réapplique ses changements."""

    def read(self, path: Path, fixture_id: str) -> MacroEditorDocument:
        scene = self._parse(path)
        point_block = scene.brightness.point_block
        return MacroEditorDocument(
            fixture_id=fixture_id,
            filename=path.name,
            version=scene.version.as_xml(),
            duration=str(scene.duration),
            brightness_xleft=point_block.xleft.as_xml(),
            brightness_xright=point_block.xright.as_xml(),
            brightness=[
                BrightnessPointPayload(
                    x=point.x.as_xml(),
                    y=point.y.as_xml() if point.y is not None else None,
                    type=point.point_type.value,
                )
                for point in point_block.points
            ],
            colours=[
                ColourBlockPayload(
                    xleft=block.xleft.as_xml(),
                    xright=block.xright.as_xml(),
                    colourleft=block.colourleft.value,
                    colourright=block.colourright.value,
                )
                for block in scene.colour.blocks
            ],
            strobes=[
                StrobeBlockPayload(
                    xleft=block.xleft.as_xml(),
                    xright=block.xright.as_xml(),
                    strobeleft=block.strobeleft.as_xml(),
                    stroberight=block.stroberight.as_xml(),
                )
                for block in scene.strobe.blocks
            ],
            movements=(
                [
                    MovementBlockPayload(
                        xleft=block.xleft.as_xml(),
                        xright=block.xright.as_xml(),
                        pattern=block.pattern.as_xml(),
                        width=block.width.value,
                        height=block.height.value,
                        offset_x=block.offset_x.value,
                        offset_y=block.offset_y.value,
                        round_angle=block.round_angle.value,
                        offset_angle=block.offset_angle.value,
                        period_time=block.period_time.value,
                        frequency_x=block.frequency_x.value,
                        frequency_y=block.frequency_y.value,
                        phase_x=block.phase_x.value,
                        phase_y=block.phase_y.value,
                        type=block.movement_type.as_xml(),
                        direction=block.direction.as_xml(),
                        relative=block.relative.value if block.relative else None,
                        start_angle=(
                            block.start_angle.value if block.start_angle else None
                        ),
                    )
                    for block in scene.position.blocks
                ]
                if scene.position
                else []
            ),
            rotations=(
                [
                    RotateBlockPayload(
                        xleft=block.xleft.as_xml(),
                        xright=block.xright.as_xml(),
                        rotateleft=block.rotateleft.as_xml(),
                        rotateright=block.rotateright.as_xml(),
                    )
                    for block in scene.rotate.blocks
                ]
                if scene.rotate
                else []
            ),
            gobos=(
                [
                    GoboBlockPayload(
                        xleft=block.xleft.as_xml(),
                        xright=block.xright.as_xml(),
                        goboindex=block.goboindex.value,
                    )
                    for block in scene.gobo.blocks
                ]
                if scene.gobo
                else []
            ),
            has_position=scene.position is not None,
            has_rotate=scene.rotate is not None,
            has_gobo=scene.gobo is not None,
        )

    def write(self, path: Path, document: MacroEditorDocument) -> MacroEditorDocument:
        source = self._parse(path)
        source.version = XmlText.parse(document.version)
        source.brightness = Brightness(
            PointBlock(
                xleft=XmlDecimal.parse(document.brightness_xleft),
                xright=XmlDecimal.parse(document.brightness_xright),
                points=[
                    Point(
                        x=XmlDecimal.parse(point.x),
                        y=XmlDecimal.parse(point.y) if point.y is not None else None,
                        point_type=XmlInteger.parse(str(point.point_type)),
                        y_lexical="" if point.y is None else point.y,
                    )
                    for point in document.brightness
                ],
            )
        )
        source.colour = Colour(
            [
                ColourBlock(
                    XmlDecimal.parse(block.xleft),
                    XmlInteger.parse(str(block.colourleft)),
                    XmlDecimal.parse(block.xright),
                    XmlInteger.parse(str(block.colourright)),
                )
                for block in document.colours
            ]
        )
        source.strobe = Strobe(
            [
                StrobeBlock(
                    XmlDecimal.parse(block.xleft),
                    XmlDecimal.parse(block.strobeleft),
                    XmlDecimal.parse(block.xright),
                    XmlDecimal.parse(block.stroberight),
                )
                for block in document.strobes
            ]
        )
        source.position = (
            Position(
                [
                    MovementBlock(
                        xleft=XmlDecimal.parse(block.xleft),
                        xright=XmlDecimal.parse(block.xright),
                        pattern=XmlText.parse(block.pattern),
                        width=XmlInteger.parse(str(block.width)),
                        height=XmlInteger.parse(str(block.height)),
                        offset_x=XmlInteger.parse(str(block.offset_x)),
                        offset_y=XmlInteger.parse(str(block.offset_y)),
                        round_angle=XmlInteger.parse(str(block.round_angle)),
                        offset_angle=XmlInteger.parse(str(block.offset_angle)),
                        period_time=XmlInteger.parse(str(block.period_time)),
                        frequency_x=XmlInteger.parse(str(block.frequency_x)),
                        frequency_y=XmlInteger.parse(str(block.frequency_y)),
                        phase_x=XmlInteger.parse(str(block.phase_x)),
                        phase_y=XmlInteger.parse(str(block.phase_y)),
                        movement_type=XmlText.parse(block.movement_type),
                        direction=XmlText.parse(block.direction),
                        relative=(
                            XmlInteger.parse(str(block.relative))
                            if block.relative is not None
                            else None
                        ),
                        start_angle=(
                            XmlInteger.parse(str(block.start_angle))
                            if block.start_angle is not None
                            else None
                        ),
                    )
                    for block in document.movements
                ]
            )
            if source.position is not None or document.movements
            else None
        )
        source.rotate = (
            Rotate(
                [
                    RotateBlock(
                        XmlDecimal.parse(block.xleft),
                        XmlDecimal.parse(block.rotateleft),
                        XmlDecimal.parse(block.xright),
                        XmlDecimal.parse(block.rotateright),
                    )
                    for block in document.rotations
                ]
            )
            if source.rotate is not None or document.rotations
            else None
        )
        source.gobo = (
            Gobo(
                [
                    GoboBlock(
                        XmlDecimal.parse(block.xleft),
                        XmlInteger.parse(str(block.goboindex)),
                        XmlDecimal.parse(block.xright),
                    )
                    for block in document.gobos
                ]
            )
            if source.gobo is not None or document.gobos
            else None
        )
        # Les composants optionnels Pioneer forment un préfixe ordonné : un
        # Gobo implique Rotate et Position, une rotation implique Position.
        if source.gobo is not None and source.rotate is None:
            source.rotate = Rotate([])
        if (
            source.rotate is not None or source.gobo is not None
        ) and source.position is None:
            source.position = Position([])
        payload = LightingSceneXmlSerializer().to_bytes(source)
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            dir=path.parent, prefix=f".{path.name}."
        )
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_name, path)
        except Exception:
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass
            raise
        return self.read(path, document.fixture_id)

    @staticmethod
    def _parse(path: Path) -> LightingScene:
        parsed = LightingLibraryParser().parse_file(path)
        if parsed.document is None:
            raise ValueError(parsed.message or f"XML non lisible : {path.name}")
        return LightingSceneParser().parse(parsed.document)


def _decimal(value: str) -> Decimal:
    try:
        return Decimal(value)
    except (InvalidOperation, TypeError) as error:
        raise ValueError(f"Nombre décimal invalide : {value!r}") from error
