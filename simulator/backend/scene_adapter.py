"""Adaptation du modèle LightingScene vers une représentation de simulateur."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from rblg.model_parser import LightingSceneParser
from rblg.models.lighting import LightingScene
from rblg.parser import LightingLibraryParser
from simulator.backend.schemas import (
    FixtureDefinition,
    FixtureTransform,
    FixtureType,
)


@dataclass(frozen=True, slots=True)
class AdaptedFixture:
    """Fixture virtuelle associée à son propre LightingEditModel."""

    definition: FixtureDefinition
    scene: LightingScene
    source_path: Path | None = None


@dataclass(frozen=True, slots=True)
class AdaptedScene:
    """Macro multi-fixtures prête à être évaluée par le simulateur."""

    source_path: Path
    fixture_scenes: tuple[AdaptedFixture, ...]

    @property
    def fixtures(self) -> tuple[FixtureDefinition, ...]:
        return tuple(item.definition for item in self.fixture_scenes)

    @property
    def scene(self) -> LightingScene:
        """Conserve l'accès historique à la première fixture."""

        return self.fixture_scenes[0].scene


class SceneAdapter:
    """Charge les XML via le cœur rblg, jamais via une lecture frontend directe."""

    def load(self, path: Path) -> AdaptedScene:
        """Parse les LightingEditModel valides d'un répertoire de macro."""

        if not path.is_dir():
            raise ValueError(f"Une macro Rekordbox doit être un répertoire: {path}")
        parser = LightingLibraryParser()
        model_parser = LightingSceneParser()
        fixtures: list[AdaptedFixture] = []
        fixture_ids: set[str] = set()
        errors: list[str] = []
        for file_path in sorted(path.iterdir()):
            if not file_path.is_file() or file_path.name.startswith("."):
                continue
            parsed = parser.parse_file(file_path)
            if parsed.document is None:
                reason = parsed.message or parsed.status.value
                errors.append(f"{file_path.name}: {reason}")
                continue
            if parsed.document.root.tag.rsplit("}", 1)[-1] != "LightingEditModel":
                errors.append(
                    f"{file_path.name}: racine XML inattendue "
                    f"{parsed.document.root.tag}"
                )
                continue
            identity = self._fixture_identity(file_path.name)
            if identity is None:
                continue
            fixture_type, fixture_index, simple, prefix = identity
            try:
                scene = model_parser.parse(parsed.document)
            except ValueError as error:
                errors.append(f"{file_path.name}: {error}")
                continue
            fixture_indices = (fixture_index,)
            for index in fixture_indices:
                suffix = "-simple" if simple else ""
                fixture_id = f"{prefix}-{index}{suffix}"
                if fixture_id in fixture_ids:
                    errors.append(f"{file_path.name}: fixture dupliquée {fixture_id}")
                    continue
                fixture_ids.add(fixture_id)
                fixtures.append(
                    AdaptedFixture(
                        definition=self._fixture_definition(
                            fixture_type,
                            index,
                            simple=simple,
                            prefix_override=prefix,
                        ),
                        scene=scene,
                        source_path=file_path,
                    )
                )
        if not fixtures:
            detail = "; ".join(errors) if errors else "aucune fixture compatible"
            raise ValueError(
                f"Aucun LightingEditModel chargeable dans {path}: {detail}"
            )
        fixtures.sort(
            key=lambda item: (
                item.definition.fixture_type.value,
                item.definition.fixture_id,
            )
        )
        return AdaptedScene(source_path=path, fixture_scenes=tuple(fixtures))

    def adapt(self, source_path: Path, scene: LightingScene) -> AdaptedScene:
        """Adapte une scène déjà typée sans dépendre de sa représentation XML."""

        return AdaptedScene(
            source_path=source_path,
            fixture_scenes=tuple(
                AdaptedFixture(definition=fixture, scene=scene)
                for fixture in self.default_fixtures()
            ),
        )

    def default_fixtures(self) -> tuple[FixtureDefinition, ...]:
        """Définit le rig virtuel avec l'unique strobe et le laser Rekordbox."""

        fixtures: list[FixtureDefinition] = []
        for fixture_type, prefix, y, tilt, positions in (
            (FixtureType.MOVING_HEAD, "mh", 4.0, -50.0, (-4.5, -1.5, 1.5, 4.5)),
            (FixtureType.PAR, "par", 1.5, -35.0, (-4.5, -1.5, 1.5, 4.5)),
            (
                FixtureType.BAR,
                "bar",
                -1.0,
                -25.0,
                (-4.5, -1.5, 1.5, 4.5, -5.5, 5.5),
            ),
            (FixtureType.STROBE, "strobe", 4.0, 0.0, (-2.0,)),
        ):
            for index, x in enumerate(positions, start=1):
                fixtures.append(
                    FixtureDefinition(
                        fixture_id=f"{prefix}-{index}",
                        fixture_type=fixture_type,
                        transform=FixtureTransform(x=x, y=y, z=3.0, tilt=tilt),
                        beam_angle=(
                            18.0 if fixture_type is FixtureType.MOVING_HEAD else 35.0
                        ),
                    )
                )
        fixtures.append(
            FixtureDefinition(
                fixture_id="mirrorball-1",
                fixture_type=FixtureType.MIRRORBALL,
                transform=FixtureTransform(x=0.0, y=5.0, z=0.0, tilt=0.0),
            )
        )
        fixtures.append(
            FixtureDefinition(
                fixture_id="laser-1",
                fixture_type=FixtureType.PAR,
                transform=FixtureTransform(x=2.0, y=4.0, z=3.0, tilt=0.0),
            )
        )
        return tuple(fixtures)

    def _fixture_type(self, filename: str) -> FixtureType | None:
        lowered = filename.casefold()
        if "moving head" in lowered:
            return FixtureType.MOVING_HEAD
        if "par light" in lowered:
            return FixtureType.PAR
        if "bar light" in lowered:
            return FixtureType.BAR
        if "mirrorball spot" in lowered:
            return FixtureType.MIRRORBALL
        if re.search(r"\bstrobe(?:\s+light)?\b", lowered):
            return FixtureType.STROBE
        return None

    def _fixture_identity(
        self, filename: str
    ) -> tuple[FixtureType, int, bool, str] | None:
        """Associe le libellé Rekordbox du fichier à l'identifiant de la vue 3D."""

        simple = "(simple)" in filename.casefold()
        effect = re.search(r"\beffect\s+(\d+)\b", filename, re.IGNORECASE)
        if effect:
            return (FixtureType.PAR, int(effect.group(1)), simple, "effect")
        if re.search(r"\blaser\b", filename, re.IGNORECASE):
            return (FixtureType.PAR, 1, simple, "laser")
        fixture_type = self._fixture_type(filename)
        if fixture_type is None:
            return None
        if fixture_type is FixtureType.MIRRORBALL:
            return (fixture_type, 1, simple, "mirrorball")
        if fixture_type is FixtureType.STROBE:
            return (fixture_type, 1, simple, "strobe")
        label = {
            FixtureType.MOVING_HEAD: "moving head",
            FixtureType.PAR: "par light",
            FixtureType.BAR: "bar light",
            FixtureType.MIRRORBALL: "mirrorball spot",
            FixtureType.STROBE: "strobe",
        }[fixture_type]
        match = re.search(rf"{re.escape(label)}\s+(\d+)\b", filename, re.IGNORECASE)
        if match is None:
            return None
        index = int(match.group(1))
        maximum = (
            1
            if fixture_type in {FixtureType.MIRRORBALL, FixtureType.STROBE}
            else 6 if fixture_type is FixtureType.BAR else 4
        )
        if not 1 <= index <= maximum:
            return None
        prefix = {
            FixtureType.MOVING_HEAD: "mh",
            FixtureType.PAR: "par",
            FixtureType.BAR: "bar",
        }[fixture_type]
        return fixture_type, index, simple, prefix

    def _fixture_definition(
        self,
        fixture_type: FixtureType,
        index: int,
        *,
        simple: bool = False,
        prefix_override: str | None = None,
    ) -> FixtureDefinition:
        prefix, y, tilt = {
            FixtureType.MOVING_HEAD: ("mh", 4.0, -50.0),
            FixtureType.PAR: ("par", 1.5, -35.0),
            FixtureType.BAR: ("bar", -1.0, -25.0),
            FixtureType.MIRRORBALL: ("mirrorball", 5.0, 0.0),
            FixtureType.STROBE: ("strobe", 4.0, 0.0),
        }[fixture_type]
        positions = (
            (-4.5, -1.5, 1.5, 4.5, -5.5, 5.5)
            if fixture_type is FixtureType.BAR
            else (
                (-2.0, 2.0)
                if fixture_type is FixtureType.STROBE
                else (-4.5, -1.5, 1.5, 4.5)
            )
        )
        x = positions[(index - 1) % len(positions)]
        return FixtureDefinition(
            fixture_id=(
                f"{prefix_override or prefix}-{index}" f"{'-simple' if simple else ''}"
            ),
            fixture_type=fixture_type,
            transform=FixtureTransform(x=x, y=y, z=3.0, tilt=tilt),
            beam_angle=18.0 if fixture_type is FixtureType.MOVING_HEAD else 35.0,
        )
