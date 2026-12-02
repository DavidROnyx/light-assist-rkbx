"""Contrat JSON stable entre le moteur de simulation et ses clients."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FixtureType(StrEnum):
    """Types de fixtures rendus par le premier jalon du simulateur."""

    MOVING_HEAD = "moving_head"
    PAR = "par"
    BAR = "bar"
    MIRRORBALL = "mirrorball"
    STROBE = "strobe"


class PlaybackStatus(StrEnum):
    """États de lecture disponibles."""

    STOPPED = "stopped"
    PLAYING = "playing"
    PAUSED = "paused"


class FixtureTransform(BaseModel):
    """Position et orientation statique d'un fixture dans la scène 3D."""

    model_config = ConfigDict(frozen=True)

    x: float
    y: float
    z: float
    pan: float = 0.0
    tilt: float = -45.0


class FixtureDefinition(BaseModel):
    """Définition statique de l'un des douze fixtures visualisés."""

    model_config = ConfigDict(frozen=True)

    fixture_id: str
    fixture_type: FixtureType
    transform: FixtureTransform
    beam_angle: float = Field(default=20.0, gt=0.0, le=180.0)


class FixtureState(BaseModel):
    """État temporel rendu par le simulateur pour un fixture."""

    model_config = ConfigDict(frozen=True)

    fixture_id: str
    fixture_type: FixtureType
    dimmer: float = Field(ge=0.0, le=1.0)
    colour_rgb: tuple[int, int, int]
    # DMX 0..255 pour les lyres ; angles statiques pour les autres fixtures.
    pan: float
    tilt: float
    strobe_hz: float = Field(ge=0.0)
    gobo_index: int = Field(default=0, ge=0)
    prism_enabled: bool = False
    rotate_speed: float = Field(default=0.0, ge=0.0, le=1.0)
    active: bool

    @field_validator("colour_rgb")
    @classmethod
    def validate_colour(cls, value: tuple[int, int, int]) -> tuple[int, int, int]:
        """Garantit un RGB huit bits sur chaque composante."""

        if any(component < 0 or component > 255 for component in value):
            raise ValueError("Chaque composante RGB doit être comprise entre 0 et 255")
        return value


class SceneFrame(BaseModel):
    """Frame complète exportée au frontend à un instant donné."""

    model_config = ConfigDict(frozen=True)

    time_beats: float = Field(ge=0.0)
    time_seconds: float = Field(ge=0.0)
    beat_number: int = Field(ge=0)
    fixtures: tuple[FixtureState, ...]
    playback_status: PlaybackStatus


class MovingHeadTestRequest(BaseModel):
    """Commande brute d'une lyre physique depuis l'outil de calibration."""

    entry_id: str = Field(min_length=1)
    pan: float = Field(ge=0.0, le=255.0)
    tilt: float = Field(ge=0.0, le=255.0)


class PlaybackState(BaseModel):
    """État de lecture indépendant du transport HTTP."""

    model_config = ConfigDict(frozen=True)

    status: PlaybackStatus = PlaybackStatus.STOPPED
    position_beats: float = Field(default=0.0, ge=0.0)
    speed: float = Field(default=1.0, gt=0.0)
    loop: bool = False


class ApplicationPreferences(BaseModel):
    """Préférences d'interface persistées entre deux lancements."""

    language: str = Field(default="fr", pattern="^(fr|en-US|es-ES|de-DE|it-IT)$")
    bpm: float = Field(default=120, ge=1, le=400)
    loop: bool = False
    beams: bool = True
    walls: bool = False
    show_xml_button: bool = True
    show_dmx_button: bool = True
    show_dmx_dimmer_button: bool = True
    show_osc_button: bool = True
    osc_enabled: bool = False
    osc_listen_ip: str = "127.0.0.1"
    osc_listen_port: int = Field(default=4460, ge=1, le=65535)
    show_direct_control_panel: bool = False
    remote_display_enabled: bool = False
    speed: float = Field(default=1, ge=0.5, le=2)
    prism_intensity: float = Field(default=100, ge=0, le=100)
    prism_ray_step: int = Field(default=40, ge=1)
    gobo_ray_diffusion: float = Field(default=35, ge=0, le=100)
    gobo_ray_thickness: float = Field(default=100, ge=10, le=400)
    link_rotate_with_prism: bool = True
    force_prism_for_mh: bool = False
    macro_database_path: str = ""
    rekordbox_lighting_path: str = ""
    rekordbox_fixture_database_path: str = ""
class SceneReference(BaseModel):
    """Référence d'une macro disponible au chargement."""

    macro_id: str
    path: str
    name: str
    fixture_count: int = Field(ge=0)
    fixture_files: tuple[str, ...]
    status: str
    warnings: tuple[str, ...]
    intensity: str = ""
    mood: str = ""
    phase: str
    group_key: str


class LoadSceneRequest(BaseModel):
    """Corps de requête de chargement d'une macro locale."""

    path: str


class SceneSummary(BaseModel):
    """Informations sur la macro actuellement chargée."""

    path: str
    duration_beats: float = Field(ge=0.0)
    fixture_count: int = Field(ge=0)


class Vector3Payload(BaseModel):
    """Vecteur JSON en unités scène ou en degrés."""

    x: float
    y: float
    z: float


class FixturePlacementPayload(BaseModel):
    """Placement éditable d'une fixture."""

    fixture_id: str
    position: Vector3Payload
    mounting_rotation: Vector3Payload
    mounting_rotation_order: str = "XYZ"
    beam_orientation: Vector3Payload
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


class PlacementProfilePayload(BaseModel):
    """Profil de placement versionné exposé au frontend."""

    schema_version: int
    fixtures: tuple[FixturePlacementPayload, ...]


class OrientationTargetPayload(BaseModel):
    """Cible utilisée pour orienter le faisceau neutre."""

    target: Vector3Payload
