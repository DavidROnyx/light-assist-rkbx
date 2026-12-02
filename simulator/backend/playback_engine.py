"""Moteur temporel déterministe, indépendant de FastAPI."""

from __future__ import annotations

import logging
import math
from decimal import Decimal

from rblg.models.lighting import LightingScene, Point
from simulator.backend.scene_adapter import AdaptedScene
from simulator.backend.schemas import (
    FixtureState,
    PlaybackState,
    PlaybackStatus,
    SceneFrame,
)

DMX_MIN = 0.0
DMX_MAX = 255.0
# Étalonnage relevé avec Rekordbox et une lyre réelle :
# width=35 -> PAN 150..210, height=50 -> TILT 0..100.
PIONEER_PAN_SCALE = 60.0 / 35.0
PIONEER_TILT_SCALE = 2.0
PIONEER_PAN_CENTRE_BIAS = 10.0
PIONEER_TILT_CENTRE_BIAS = -2.0

LOGGER = logging.getLogger(__name__)


class PlaybackEngine:
    """Évalue les courbes LightingEditModel pour les douze fixtures virtuels."""

    def __init__(
        self,
        scene: AdaptedScene,
        *,
        link_rotate_with_prism: bool = True,
        force_prism_for_mh: bool = False,
    ) -> None:
        """Initialise le transport sur une scène adaptée."""

        self._scene = scene
        self._state = PlaybackState()
        self._movement_position_beats = 0.0
        self._warned: set[str] = set()
        self._link_rotate_with_prism = link_rotate_with_prism
        self._force_prism_for_mh = force_prism_for_mh

    def configure_prism(
        self, *, link_rotate_with_prism: bool, force_prism_for_mh: bool
    ) -> None:
        """Applique les options globales de déclenchement du prisme."""

        self._link_rotate_with_prism = link_rotate_with_prism
        self._force_prism_for_mh = force_prism_for_mh

    @property
    def state(self) -> PlaybackState:
        """Retourne l'état de lecture courant."""

        return self._state

    @property
    def duration_beats(self) -> float:
        """Retourne la durée de la macro, interprétée explicitement en beats."""

        return max(float(item.scene.duration) for item in self._scene.fixture_scenes)

    @property
    def movement_position_beats(self) -> float:
        """Temps moteur continu, volontairement non rebouclé avec la timeline."""

        return self._movement_position_beats

    def evaluate(
        self,
        time_beats: float,
        bpm: float,
        movement_time_beats: float | None = None,
    ) -> SceneFrame:
        """Produit une frame complète à un instant de la timeline."""

        if bpm <= 0:
            raise ValueError("Le BPM doit être strictement positif")
        timeline_time = self._normalise_time(time_beats)
        motor_time = time_beats if movement_time_beats is None else movement_time_beats
        fixtures = []
        for item in self._scene.fixture_scenes:
            rotate_value = self._rotate_value(item.scene, timeline_time)
            is_moving_head = item.definition.fixture_type.value == "moving_head"
            pan, tilt = (
                self._pan_tilt(
                    item.scene,
                    timeline_time,
                    bpm,
                    movement_time_beats=motor_time,
                )
                if is_moving_head
                else (item.definition.transform.pan, item.definition.transform.tilt)
            )
            prism_enabled = (
                self._force_prism_for_mh and is_moving_head
            ) or (
                self._link_rotate_with_prism and rotate_value is not None
            )
            fixtures.append(FixtureState(
                fixture_id=item.definition.fixture_id,
                fixture_type=item.definition.fixture_type,
                dimmer=self._dimmer(item.scene, timeline_time),
                colour_rgb=self._colour(item.scene, timeline_time),
                pan=pan,
                tilt=tilt,
                strobe_hz=self._strobe_hz(item.scene, timeline_time),
                gobo_index=self._gobo_index(item.scene, timeline_time),
                prism_enabled=prism_enabled,
                rotate_speed=rotate_value or 0.0,
                active=self._dimmer(item.scene, timeline_time) > 0,
            ))
        return SceneFrame(
            time_beats=timeline_time,
            time_seconds=timeline_time * 60 / bpm,
            beat_number=int(timeline_time) + 1,
            fixtures=tuple(fixtures),
            playback_status=self._state.status,
        )

    def play(
        self, speed: float | None = None, loop: bool | None = None
    ) -> PlaybackState:
        """Démarre la lecture en conservant la position actuelle."""

        position = self._state.position_beats
        if position >= self.duration_beats:
            position = 0.0
            self._movement_position_beats = 0.0
        self._state = self._state.model_copy(
            update={
                "status": PlaybackStatus.PLAYING,
                "speed": speed if speed is not None else self._state.speed,
                "loop": loop if loop is not None else self._state.loop,
                "position_beats": position,
            }
        )
        return self._state

    def pause(self) -> PlaybackState:
        """Met la lecture en pause."""

        self._state = self._state.model_copy(update={"status": PlaybackStatus.PAUSED})
        return self._state

    def stop(self) -> PlaybackState:
        """Arrête et replace le transport au début."""

        self._movement_position_beats = 0.0
        self._state = self._state.model_copy(
            update={"status": PlaybackStatus.STOPPED, "position_beats": 0.0}
        )
        return self._state

    def seek(self, time_beats: float) -> PlaybackState:
        """Déplace le transport à une position normalisée."""

        self._movement_position_beats = self._normalise_time(time_beats)
        self._state = self._state.model_copy(
            update={"position_beats": self._movement_position_beats}
        )
        return self._state

    def advance(self, elapsed_seconds: float, bpm: float) -> PlaybackState:
        """Avance le transport selon le BPM et la vitesse de lecture courante."""

        if elapsed_seconds < 0:
            raise ValueError("La durée écoulée ne peut pas être négative")
        if bpm <= 0:
            raise ValueError("Le BPM doit être strictement positif")
        if self._state.status is not PlaybackStatus.PLAYING:
            return self._state
        beats = elapsed_seconds * bpm / 60 * self._state.speed
        next_position = self._state.position_beats + beats
        if not self._state.loop and next_position >= self.duration_beats:
            self._movement_position_beats = 0.0
            self._state = self._state.model_copy(
                update={
                    "status": PlaybackStatus.STOPPED,
                    "position_beats": 0.0,
                }
            )
            return self._state
        self._movement_position_beats += beats
        self._state = self._state.model_copy(
            update={"position_beats": self._normalise_time(next_position)}
        )
        return self._state

    def _normalise_time(self, time_beats: float) -> float:
        duration = self.duration_beats
        if duration <= 0:
            return 0.0
        if self._state.loop:
            return time_beats % duration
        return min(max(time_beats, 0.0), duration)

    def _dimmer(self, scene: LightingScene, time_beats: float) -> float:
        points = scene.brightness.point_block.points
        return self._interpolate_points(points, time_beats)

    def _gobo_index(self, scene: LightingScene, time_beats: float) -> int:
        if scene.gobo is None or not scene.gobo.blocks:
            return 0
        for block in scene.gobo.blocks:
            if float(block.xleft.value) <= time_beats < float(block.xright.value):
                return max(0, int(block.goboindex.value))
        final = scene.gobo.blocks[-1]
        if time_beats == float(final.xright.value):
            return max(0, int(final.goboindex.value))
        return 0

    def _rotate_value(
        self,
        scene: LightingScene,
        time_beats: float,
    ) -> float | None:
        if scene.rotate is None:
            return None
        target = Decimal(str(time_beats))
        for block in scene.rotate.blocks:
            if block.xleft.value <= target <= block.xright.value:
                progress = self._block_progress(
                    block.xleft.value,
                    block.xright.value,
                    target,
                )
                value = float(block.rotateleft.value) + (
                    float(block.rotateright.value)
                    - float(block.rotateleft.value)
                ) * progress
                return min(max(value, 0.0), 1.0)
        return None

    def _colour(self, scene: LightingScene, time_beats: float) -> tuple[int, int, int]:
        blocks = scene.colour.blocks
        if not blocks:
            self._warn_once("no-colour", "Aucun ColourBlock : repli RGB blanc")
            return (255, 255, 255)
        block = self._active_block(blocks, time_beats)
        progress = self._block_progress(
            block.xleft.value, block.xright.value, Decimal(str(time_beats))
        )
        left, right = self._decode_colour(block.colourleft.value), self._decode_colour(
            block.colourright.value
        )
        red, green, blue = (
            round(start + (end - start) * progress)
            for start, end in zip(left, right, strict=True)
        )
        return (red, green, blue)

    def _strobe_hz(self, scene: LightingScene, time_beats: float) -> float:
        blocks = scene.strobe.blocks
        if not blocks:
            return 0.0
        self._warn_once(
            "strobe-scale",
            "Conversion Pioneer strobe vers Hz inconnue ; repli linéaire 0..10 Hz",
        )
        block = self._active_block(blocks, time_beats)
        progress = self._block_progress(
            block.xleft.value, block.xright.value, Decimal(str(time_beats))
        )
        value = float(
            block.strobeleft.value
            + (block.stroberight.value - block.strobeleft.value)
            * Decimal(str(progress))
        )
        return max(0.0, value * 10.0)

    def _pan_tilt(
        self,
        scene: LightingScene,
        timeline_time_beats: float,
        bpm: float,
        *,
        movement_time_beats: float | None = None,
    ) -> tuple[float, float]:
        if scene.position is None or not scene.position.blocks:
            return (127.0, 127.0)

        # Le bloc actif appartient à la timeline de la macro et doit donc
        # repartir du début à chaque boucle. La phase du motif peut, elle,
        # rester continue afin d'éviter un saut mécanique au bouclage.
        block = self._active_block(scene.position.blocks, timeline_time_beats)
        phase_time_beats = (
            timeline_time_beats
            if movement_time_beats is None
            else movement_time_beats
        )
        pattern = block.pattern.value.casefold()
        supported_patterns = {
            "circle",
            "diamond",
            "eight",
            "leaf",
            "line",
            "line2",
            "lissajous",
            "square",
            "squarechoppy",
            "squar",
        }
        if pattern not in supported_patterns or block.period_time.value <= 0:
            self._warn_once(
                f"movement-fallback-{pattern}",
                f"Motif PAN/TILT non pris en charge ({block.pattern.value}) ; "
                "repli à 0°/0°",
            )
            return (127.0, 127.0)

        elapsed_seconds = phase_time_beats * 60 / bpm
        period_seconds = block.period_time.value / 1000
        direction = (
            -1 if block.direction.value.casefold() in {"backward", "reverse"} else 1
        )
        pan_centre = block.offset_x.value + PIONEER_PAN_CENTRE_BIAS
        tilt_centre = block.offset_y.value + PIONEER_TILT_CENTRE_BIAS
        progress = (
            direction * elapsed_seconds / period_seconds
            + block.offset_angle.value / 360
        ) % 1
        rotation = math.radians(block.round_angle.value)

        if pattern == "squarechoppy":
            unit_pan, unit_tilt = self._square_choppy_position(progress)
        elif pattern in {"square", "squar"}:
            unit_pan, unit_tilt = self._square_position(progress)
        elif pattern == "diamond":
            unit_pan, unit_tilt = self._diamond_position(progress)
        elif pattern == "eight":
            cycle = math.tau * progress
            unit_pan, unit_tilt = math.sin(cycle), math.sin(2 * cycle)
        elif pattern == "leaf":
            cycle = math.tau * progress
            sine = math.sin(cycle)
            unit_pan = math.copysign(math.sqrt(abs(sine)), sine)
            unit_tilt = math.sin(2 * cycle)
        elif pattern in {"line", "line2"}:
            sweep = math.sin(math.tau * progress)
            unit_pan, unit_tilt = (sweep, 0.0) if pattern == "line" else (0.0, sweep)
        else:
            cycle = math.tau * progress
            pan_frequency = 1 if pattern == "circle" else block.frequency_x.value
            tilt_frequency = 1 if pattern == "circle" else block.frequency_y.value
            unit_pan = math.sin(
                cycle * pan_frequency + math.radians(block.phase_x.value)
            )
            unit_tilt = math.sin(
                cycle * tilt_frequency + math.radians(block.phase_y.value)
            )

        rotated_pan, rotated_tilt = self._rotate(
            unit_pan,
            unit_tilt,
            rotation,
        )
        return (
            min(
                DMX_MAX,
                max(
                    DMX_MIN,
                    pan_centre
                    + block.width.value / 2 * PIONEER_PAN_SCALE * rotated_pan,
                ),
            ),
            min(
                DMX_MAX,
                max(
                    DMX_MIN,
                    tilt_centre
                    + block.height.value / 2 * PIONEER_TILT_SCALE * rotated_tilt,
                ),
            ),
        )

    @staticmethod
    def _square_position(progress: float) -> tuple[float, float]:
        """Parcourt uniformément le périmètre d'un carré normalisé."""

        segment = (progress % 1) * 4
        index = int(segment)
        offset = segment - index
        if index == 0:
            return (-1 + 2 * offset, 1)
        if index == 1:
            return (1, 1 - 2 * offset)
        if index == 2:
            return (1 - 2 * offset, -1)
        return (-1, -1 + 2 * offset)

    @staticmethod
    def _square_choppy_position(progress: float) -> tuple[float, float]:
        """Saute entre les coins et milieux de côté du rectangle."""

        positions = (
            (-1.0, 1.0),
            (0.0, 1.0),
            (1.0, 1.0),
            (1.0, 0.0),
            (1.0, -1.0),
            (0.0, -1.0),
            (-1.0, -1.0),
            (-1.0, 0.0),
        )
        return positions[int((progress % 1) * len(positions))]

    @staticmethod
    def _diamond_position(progress: float) -> tuple[float, float]:
        """Parcourt les quatre arêtes d'un losange normalisé."""

        segment = (progress % 1) * 4
        index = int(segment)
        offset = segment - index
        points = ((0, 1), (1, 0), (0, -1), (-1, 0), (0, 1))
        start, end = points[index], points[index + 1]
        return (
            start[0] + (end[0] - start[0]) * offset,
            start[1] + (end[1] - start[1]) * offset,
        )

    @staticmethod
    def _rotate(pan: float, tilt: float, angle: float) -> tuple[float, float]:
        return (
            pan * math.cos(angle) - tilt * math.sin(angle),
            pan * math.sin(angle) + tilt * math.cos(angle),
        )

    def _interpolate_points(self, points: list[Point], time_beats: float) -> float:
        if not points:
            return 0.0
        target = Decimal(str(time_beats))
        if target <= points[0].x.value:
            return self._point_y(points[0])
        if target >= points[-1].x.value:
            return self._point_y(points[-1])
        for left, right in zip(points, points[1:], strict=True):
            if left.x.value <= target <= right.x.value:
                progress = self._block_progress(left.x.value, right.x.value, target)
                return (
                    self._point_y(left)
                    + (self._point_y(right) - self._point_y(left)) * progress
                )
        return 0.0

    def _point_y(self, point: Point) -> float:
        if point.y is None:
            self._warn_once("empty-point-y", "Point y vide : repli dimmer 0")
            return 0.0
        return float(point.y.value)

    def _active_block[T](self, blocks: list[T], time_beats: float) -> T:
        target = Decimal(str(time_beats))
        for block in blocks:
            if block.xleft.value <= target <= block.xright.value:  # type: ignore[attr-defined]
                return block
        return blocks[-1]

    def _block_progress(self, left: Decimal, right: Decimal, target: Decimal) -> float:
        if right <= left:
            return 0.0
        return float(
            min(max((target - left) / (right - left), Decimal("0")), Decimal("1"))
        )

    def _decode_colour(self, value: int) -> tuple[int, int, int]:
        argb = value & 0xFFFFFFFF
        return ((argb >> 16) & 0xFF, (argb >> 8) & 0xFF, argb & 0xFF)

    def _warn_once(self, key: str, message: str) -> None:
        if key not in self._warned:
            LOGGER.warning(message)
            self._warned.add(key)
