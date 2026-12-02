"""Profils persistants de placement et d'orientation des fixtures."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 2
MAX_OFFSET_DEGREES = 720.0
EULER_ORDERS = {"XYZ", "XZY", "YXZ", "YZX", "ZXY", "ZYX"}


@dataclass(frozen=True, slots=True)
class Vector3:
    """Vecteur tridimensionnel exprimé en unités scène ou en degrés."""

    x: float = 0.0
    y: float = 0.0
    z: float = 0.0

    def __post_init__(self) -> None:
        if not all(math.isfinite(value) for value in (self.x, self.y, self.z)):
            raise ValueError("Les composantes d'un Vector3 doivent être finies")


@dataclass(frozen=True, slots=True)
class FixturePlacement:
    """Placement physique indépendant de l'animation PAN/TILT."""

    fixture_id: str
    position: Vector3
    mounting_rotation: Vector3 = Vector3()
    mounting_rotation_order: str = "XYZ"
    beam_orientation: Vector3 = Vector3()
    beam_angle: float = 14.0
    beam_length: float = 9.0
    beam_density: float = 50.0
    prism_intensity: float = 25.0
    prism_ray_step: int = 4
    strobe_intensity: float = 50.0
    pan_center: float = 127.0
    pan_max: float = 540.0
    tilt_center: float = 127.0
    tilt_max: float = 180.0
    pan_limit_min: float = 0.0
    pan_limit_max: float = 255.0
    tilt_limit_min: float = 0.0
    tilt_limit_max: float = 255.0
    ray_count: int = 24
    ray_thickness: int = 2
    rotation_speed: float = 30.0
    hidden: bool = False
    pan_offset: float = 0.0
    tilt_offset: float = 0.0
    invert_pan: bool = False
    invert_tilt: bool = False

    def __post_init__(self) -> None:
        if not self.fixture_id:
            raise ValueError("fixture_id ne peut pas être vide")
        if self.mounting_rotation_order not in EULER_ORDERS:
            raise ValueError("Ordre de rotation Euler invalide")
        for label, rotation in (
            ("mounting_rotation", self.mounting_rotation),
            ("beam_orientation", self.beam_orientation),
        ):
            if any(abs(value) > 360 for value in (rotation.x, rotation.y, rotation.z)):
                raise ValueError(f"{label} doit rester entre -360° et 360°")
        for label, value in (
            ("beam_angle", self.beam_angle),
            ("beam_length", self.beam_length),
            ("beam_density", self.beam_density),
            ("prism_intensity", self.prism_intensity),
            ("strobe_intensity", self.strobe_intensity),
            ("pan_center", self.pan_center),
            ("pan_max", self.pan_max),
            ("tilt_center", self.tilt_center),
            ("tilt_max", self.tilt_max),
            ("pan_limit_min", self.pan_limit_min),
            ("pan_limit_max", self.pan_limit_max),
            ("tilt_limit_min", self.tilt_limit_min),
            ("tilt_limit_max", self.tilt_limit_max),
            ("rotation_speed", self.rotation_speed),
            ("pan_offset", self.pan_offset),
            ("tilt_offset", self.tilt_offset),
        ):
            if not math.isfinite(value):
                raise ValueError(f"{label} doit être fini")
        if not 1.0 <= self.beam_angle <= 120.0:
            raise ValueError("beam_angle doit être compris entre 1° et 120°")
        if not 0.1 <= self.beam_length <= 100.0:
            raise ValueError("beam_length doit être compris entre 0,1 et 100")
        if not 0.0 <= self.beam_density <= 100.0:
            raise ValueError("beam_density doit être comprise entre 0 et 100 %")
        if not 0.0 <= self.prism_intensity <= 100.0:
            raise ValueError("prism_intensity doit être comprise entre 0 et 100 %")
        if self.prism_ray_step < 1:
            raise ValueError("prism_ray_step doit être supérieur ou égal à 1")
        if not 0.0 <= self.strobe_intensity <= 300.0:
            raise ValueError("strobe_intensity doit être comprise entre 0 et 300 %")
        if not 0.0 <= self.pan_center <= 255.0:
            raise ValueError("Le centre PAN doit être compris entre 0 et 255 DMX")
        if not 0.0 < self.pan_max <= 720.0:
            raise ValueError("La plage PAN doit être comprise entre 0° et 720°")
        if not 0.0 <= self.tilt_center <= 255.0:
            raise ValueError("Le centre TILT doit être compris entre 0 et 255 DMX")
        # Keep accepting older profiles produced with the former 540° default.
        # The current UI limits new TILT ranges to the useful 1°–360° range.
        if not 0.0 < self.tilt_max <= 720.0:
            raise ValueError(
                "La plage TILT doit être supérieure à 0° "
                "(valeurs habituelles : 180° ou 270°)"
            )
        if not 0.0 <= self.pan_limit_min < self.pan_limit_max <= 255.0:
            raise ValueError("Les limites PAN doivent être comprises entre 0 et 255")
        if not 0.0 <= self.tilt_limit_min < self.tilt_limit_max <= 255.0:
            raise ValueError("Les limites TILT doivent être comprises entre 0 et 255")
        if not 3 <= self.ray_count <= 200:
            raise ValueError("ray_count doit être compris entre 3 et 200")
        if not 1 <= self.ray_thickness <= 20:
            raise ValueError("ray_thickness doit être compris entre 1 et 20 pixels")
        if abs(self.rotation_speed) > 360.0:
            raise ValueError("rotation_speed doit rester entre -360°/s et 360°/s")
        for label, value in (
            ("pan_offset", self.pan_offset),
            ("tilt_offset", self.tilt_offset),
        ):
            if abs(value) > MAX_OFFSET_DEGREES:
                raise ValueError(
                    f"{label} doit être fini et compris entre "
                    f"-{MAX_OFFSET_DEGREES}° et {MAX_OFFSET_DEGREES}°"
                )

    def corrected_pan_tilt(self, pan: float, tilt: float) -> tuple[float, float]:
        """Applique inversions et offsets avant les limites mécaniques."""

        corrected_pan = (-pan if self.invert_pan else pan) + self.pan_offset
        corrected_tilt = (-tilt if self.invert_tilt else tilt) + self.tilt_offset
        return (_normalise_angle(corrected_pan), _normalise_angle(corrected_tilt))


@dataclass(frozen=True, slots=True)
class PlacementProfile:
    """Profil complet sérialisé dans le schéma JSON courant."""

    schema_version: int = SCHEMA_VERSION
    fixtures: tuple[FixturePlacement, ...] = field(default_factory=tuple)


def calculate_orientation_towards_target(
    fixture_position: Vector3,
    target_position: Vector3,
) -> Vector3:
    """Oriente l'axe neutre local -Y vers une cible, en degrés."""

    dx = target_position.x - fixture_position.x
    dy = target_position.y - fixture_position.y
    dz = target_position.z - fixture_position.z
    distance = math.sqrt(dx * dx + dy * dy + dz * dz)
    if distance <= 1e-9:
        raise ValueError("La cible ne peut pas être confondue avec l'appareil")
    direction_x = dx / distance
    direction_y = dy / distance
    direction_z = dz / distance
    rotation_x = -math.degrees(math.asin(max(-1.0, min(1.0, direction_z))))
    rotation_z = (
        0.0
        if math.hypot(direction_x, direction_y) <= 1e-9
        else math.degrees(math.atan2(direction_x, -direction_y))
    )
    return Vector3(rotation_x, 0.0, rotation_z)


def default_placement_profile() -> PlacementProfile:
    """Crée les douze placements initiaux centralisés du simulateur."""

    fixtures: list[FixturePlacement] = []
    for index, x in enumerate((-3.0, -1.0, 1.0, 3.0), start=1):
        fixtures.append(
            FixturePlacement(
                fixture_id=f"mh-{index}",
                position=Vector3(x, 4.0, 0.0),
            )
        )
    for index, x in enumerate((-4.5, -1.5, 1.5, 4.5), start=1):
        position = Vector3(x, 1.5, 3.0)
        fixtures.append(
            FixturePlacement(
                fixture_id=f"par-{index}",
                position=position,
            )
        )
    for index, x in enumerate((-4.5, -1.5, 1.5, 4.5), start=1):
        fixtures.append(
            FixturePlacement(
                fixture_id=f"bar-{index}",
                position=Vector3(x, 0.6, 3.0),
            )
        )
    for index, x in enumerate((-5.5, 5.5), start=5):
        fixtures.append(
            FixturePlacement(
                fixture_id=f"bar-{index}",
                position=Vector3(x, 0.6, 3.0),
            )
        )
    fixtures.append(
        FixturePlacement(
            fixture_id="mirrorball-1",
            position=Vector3(0.0, 5.0, 0.0),
        )
    )
    fixtures.append(
        FixturePlacement(
            fixture_id="strobe-1",
            position=Vector3(-2.0, 4.0, -3.0),
            beam_angle=120.0,
            strobe_intensity=50.0,
        )
    )
    fixtures.append(
        FixturePlacement(
            fixture_id="laser-1",
            position=Vector3(2.0, 4.0, -3.0),
        )
    )
    return PlacementProfile(fixtures=tuple(fixtures))


class PlacementProfileStore:
    """Charge, migre et sauvegarde le dernier profil actif."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.profile = self.load()

    def load(self) -> PlacementProfile:
        if not self.path.exists():
            return default_placement_profile()
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        profile = profile_from_payload(payload)
        profile = PlacementProfile(
            fixtures=tuple(
                fixture
                for fixture in profile.fixtures
                if fixture.fixture_id != "strobe-2"
            )
        )
        required_ids = {
            "mirrorball-1",
            "bar-5",
            "bar-6",
            "strobe-1",
            "laser-1",
        }
        existing_ids = {fixture.fixture_id for fixture in profile.fixtures}
        missing = tuple(
            fixture
            for fixture in default_placement_profile().fixtures
            if fixture.fixture_id in required_ids - existing_ids
        )
        if missing:
            profile = PlacementProfile(fixtures=(*profile.fixtures, *missing))
        return profile

    def save(self, profile: PlacementProfile) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": SCHEMA_VERSION,
            "fixtures": [asdict(fixture) for fixture in profile.fixtures],
        }
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        self.profile = profile

    def update(self, fixture: FixturePlacement) -> PlacementProfile:
        fixtures = {item.fixture_id: item for item in self.profile.fixtures}
        fixtures[fixture.fixture_id] = fixture
        profile = PlacementProfile(fixtures=tuple(fixtures.values()))
        self.save(profile)
        return profile


def profile_from_payload(payload: dict[str, Any]) -> PlacementProfile:
    """Lit le schéma v2 et migre automatiquement les profils v1."""

    version = int(payload.get("schema_version", 1))
    if version not in {1, SCHEMA_VERSION}:
        raise ValueError(f"Version de profil non prise en charge: {version}")
    raw_fixtures = payload.get("fixtures", ())
    if not isinstance(raw_fixtures, list):
        raise ValueError("fixtures doit être une liste")
    fixtures = tuple(_fixture_from_payload(item, version) for item in raw_fixtures)
    return PlacementProfile(fixtures=fixtures)


def _fixture_from_payload(payload: dict[str, Any], version: int) -> FixturePlacement:
    mounting = payload.get("mounting_rotation")
    if mounting is None and version == 1:
        mounting = payload.get("rotation", {})
    pan_center, pan_range = _mechanical_range(payload, "pan", 540.0)
    tilt_center, tilt_range = _mechanical_range(payload, "tilt", 180.0)
    return FixturePlacement(
        fixture_id=str(payload["fixture_id"]),
        position=_vector(payload.get("position", {})),
        mounting_rotation=_vector(mounting or {}),
        mounting_rotation_order=str(
            payload.get("mounting_rotation_order", "XYZ")
        ).upper(),
        beam_orientation=_vector(payload.get("beam_orientation", {})),
        beam_angle=float(payload.get("beam_angle", 14.0)),
        beam_length=float(payload.get("beam_length", 9.0)),
        beam_density=float(payload.get("beam_density", 50.0)),
        prism_intensity=float(payload.get("prism_intensity", 25.0)),
        prism_ray_step=int(payload.get("prism_ray_step", 4)),
        strobe_intensity=float(payload.get("strobe_intensity", 50.0)),
        pan_center=pan_center,
        pan_max=pan_range,
        tilt_center=tilt_center,
        tilt_max=tilt_range,
        pan_limit_min=float(payload.get("pan_limit_min", 0.0)),
        pan_limit_max=float(payload.get("pan_limit_max", 255.0)),
        tilt_limit_min=float(payload.get("tilt_limit_min", 0.0)),
        tilt_limit_max=float(payload.get("tilt_limit_max", 255.0)),
        ray_count=int(payload.get("ray_count", 24)),
        ray_thickness=int(payload.get("ray_thickness", 2)),
        rotation_speed=float(payload.get("rotation_speed", 30.0)),
        hidden=bool(payload.get("hidden", False)),
        pan_offset=float(payload.get("pan_offset", 0.0)),
        tilt_offset=float(payload.get("tilt_offset", 0.0)),
        invert_pan=bool(payload.get("invert_pan", False)),
        invert_tilt=bool(payload.get("invert_tilt", False)),
    )


def _vector(payload: dict[str, Any]) -> Vector3:
    return Vector3(
        float(payload.get("x", 0.0)),
        float(payload.get("y", 0.0)),
        float(payload.get("z", 0.0)),
    )


def _mechanical_range(
    payload: dict[str, Any],
    axis: str,
    default_range: float,
) -> tuple[float, float]:
    center_key = f"{axis}_center"
    minimum_key = f"{axis}_min"
    maximum_key = f"{axis}_max"
    if center_key in payload:
        return (
            float(payload[center_key]),
            float(payload.get(maximum_key, default_range)),
        )
    if minimum_key in payload and maximum_key in payload:
        minimum = float(payload[minimum_key])
        maximum = float(payload[maximum_key])
        travel = maximum - minimum
        center = -minimum / travel * 255 if travel > 0 else 127.0
        return (center, travel)
    return (127.0, default_range)


def _normalise_angle(value: float) -> float:
    return (value + 180.0) % 360.0 - 180.0
