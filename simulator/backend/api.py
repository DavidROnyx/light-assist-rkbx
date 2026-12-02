"""Routes HTTP du jalon A du simulateur."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import re
import shutil
import socket
import sqlite3
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from pathlib import Path, PurePosixPath
from time import monotonic
from typing import Any

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, Response

from rblg.macro_database import MacroAssignmentUpdate, MacroDatabaseService
from simulator.backend.dmx.direct_control import (
    DirectControlService,
    conflicting_action_buttons,
)
from simulator.backend.dmx.engine import DmxOutputEngine, DmxTransport
from simulator.backend.dmx.enttec_dmx_usb_pro import EnttecDmxUsbProOutput
from simulator.backend.dmx.gobos import profile_gobo_wheels
from simulator.backend.dmx.interface import (
    DmxInterfaceStore,
    interface_config_from_payload,
)
from simulator.backend.dmx.mapper import DmxMapper
from simulator.backend.dmx.models import DmxInterfaceType, FixtureProfile
from simulator.backend.dmx.open_dmx_usb import (
    OpenDmxUsbOutput,
    list_open_dmx_usb_devices,
    require_ftdi_usb_device,
)
from simulator.backend.dmx.output import ArtNetOutput
from simulator.backend.dmx.patch import (
    PatchService,
    patch_entry_display_names,
    patch_from_payload,
    patch_payload,
)
from simulator.backend.dmx.profiles import FixtureProfileRepository
from simulator.backend.dmx.rekordbox import (
    RekordboxImportResult,
    RekordboxLightingImporter,
    enrich_patch_fixture_labels,
)
from simulator.backend.macro_editor import (
    FixtureGroup,
    FixtureGroupStore,
    MacroEditorCodec,
    MacroEditorDocument,
    MovementBlockPayload,
    MovementPresetRequest,
    convert_movement_preset,
)
from simulator.backend.macro_scanner import scan_macros
from simulator.backend.osc_receiver import OscReceiver
from simulator.backend.placement import (
    FixturePlacement,
    PlacementProfileStore,
    Vector3,
    calculate_orientation_towards_target,
    profile_from_payload,
)
from simulator.backend.playback_engine import PlaybackEngine
from simulator.backend.rekordbox_fixtures import (
    LogicalChannel,
    rekordbox_fixture,
    rekordbox_fixture_catalog,
)
from simulator.backend.rekordbox_paths import detect_rekordbox_paths
from simulator.backend.scene_adapter import AdaptedScene, SceneAdapter
from simulator.backend.schemas import (
    ApplicationPreferences,
    FixturePlacementPayload,
    FixtureState,
    FixtureType,
    LoadSceneRequest,
    MovingHeadTestRequest,
    OrientationTargetPayload,
    PlacementProfilePayload,
    PlaybackState,
    SceneFrame,
    SceneReference,
    SceneSummary,
)
from simulator.backend.visual_rig import visual_rig_payload
from simulator.version import APP_VERSION

DEFAULT_REKORDBOX_DATABASE_PATH = (
    Path.home()
    / "Library"
    / "Application Support"
    / "Pioneer"
    / "rekordbox6"
    / "LightingDB"
    / "macro.db3"
)
DEFAULT_REKORDBOX_LIGHTING_DIRECTORY = DEFAULT_REKORDBOX_DATABASE_PATH.parent
DMX_DIMMER_GROUPS = ("general", "mh", "par", "bar", "strobe", "mirrorball")
GROUP_ALIASES_FILE = ".rblg-groups.json"
DEFAULT_COLOUR_PALETTE = (
    "#FFFFFF",
    "#FF001F",
    "#FF1744",
    "#FF4500",
    "#FF6D00",
    "#FF9800",
    "#FFB300",
    "#FFDD00",
    "#FFFF00",
    "#AEEA00",
    "#76FF03",
    "#00E63D",
    "#00FF72",
    "#00E6A8",
    "#00FFD5",
    "#00E5FF",
    "#00B8FF",
    "#008CFF",
    "#0066FF",
    "#244CFF",
    "#4A2CFF",
    "#702CFF",
    "#9B2CFF",
    "#C52CFF",
    "#EC00FF",
    "#FF00C8",
    "#FF0090",
    "#FF0060",
    "#FF1744",
)


@dataclass(slots=True)
class SimulatorService:
    """État applicatif local, séparé des routes FastAPI."""

    scene_root: Path
    adapter: SceneAdapter
    placement_store: PlacementProfileStore
    preferences_path: Path | None = None
    colour_palettes_path: Path | None = None
    dmx_interface_store: DmxInterfaceStore | None = None
    patch_service: PatchService | None = None
    fixture_profiles: FixtureProfileRepository | None = None
    rekordbox_lighting_path: Path | None = None
    macro_database_path: Path | None = None
    xml_source_path: Path | None = None
    group_aliases: dict[str, str] = field(default_factory=dict)
    pending_deletions: set[Path] = field(default_factory=set)
    pending_rekordbox_deletions: set[Path] = field(default_factory=set)
    workspace_is_temporary: bool = False
    adapted_scene: AdaptedScene | None = None
    engine: PlaybackEngine | None = None
    dmx_output_engine: DmxOutputEngine | None = None
    dmx_dimmer_levels: dict[str, float] = field(
        default_factory=lambda: {group: 1.0 for group in DMX_DIMMER_GROUPS}
    )
    temporary_sources: list[tempfile.TemporaryDirectory[str]] | None = None
    direct_control_active: set[int] = field(default_factory=set)
    moving_head_test: tuple[str, FixtureState] | None = None
    osc_receiver: OscReceiver = field(default_factory=OscReceiver)
    osc_transport: dict[str, object] = field(default_factory=dict)
    latest_frame: SceneFrame | None = None

    def configure_osc(self, preferences: ApplicationPreferences | None = None) -> None:
        preferences = preferences or self.preferences()
        self.osc_receiver.on_message = self._receive_osc
        if preferences.osc_enabled:
            self.osc_receiver.start(
                preferences.osc_listen_ip, preferences.osc_listen_port
            )
        else:
            self.osc_receiver.stop()

    def _receive_osc(self, address: str, values: list[object]) -> None:
        if not values or not address.startswith("/master/"):
            return
        value = values[0]
        if address == "/master/bpm/current" and isinstance(value, (int, float)):
            self.osc_transport["bpm"] = float(value)
        elif address == "/master/time" and isinstance(value, (int, float)):
            self.osc_transport["time_seconds"] = float(value)
        elif address.startswith("/master/beat/subdiv/") and isinstance(
            value, (int, float)
        ):
            subdivision = address.rsplit("/", 1)[-1]
            if subdivision in {"4", "4.0"}:
                next_phase = float(value)
                previous_phase = self.osc_transport.get("subdiv_4")
                if previous_phase is not None and abs(
                    next_phase - float(previous_phase)
                ) > 0.000001:
                    self.osc_transport["subdiv_4_changed_at"] = monotonic()
                self.osc_transport["subdiv_4"] = next_phase
        elif address == "/master/phrase/current" and isinstance(
            value, (int, float, str)
        ):
            self.osc_transport["phrase"] = value
        self.osc_transport["updated_at"] = monotonic()

    def osc_status(self) -> dict[str, object]:
        status = self.osc_receiver.status()
        transport = dict(self.osc_transport)
        changed_at = transport.pop("subdiv_4_changed_at", None)
        transport["playing"] = bool(
            changed_at is not None and monotonic() - float(changed_at) < 0.6
        )
        status["transport"] = transport
        return status

    def set_source(self, path: Path) -> list[SceneReference]:
        """Configure un dossier XML ou exporte une base Rekordbox temporairement."""

        source = path.expanduser().resolve()
        if source.is_file():
            if source.name.lower() != "macro.db3":
                raise ValueError("Le fichier sélectionné doit être macro.db3")
            temporary = tempfile.TemporaryDirectory(prefix="rblg-macros-")
            try:
                export_root = Path(temporary.name)
                MacroDatabaseService().export_macros(source, export_root)
            except Exception:
                temporary.cleanup()
                raise
            if self.temporary_sources is None:
                self.temporary_sources = []
            self.temporary_sources.append(temporary)
            self.scene_root = export_root
            self.macro_database_path = source
            self.xml_source_path = None
            self.group_aliases = {}
            self.pending_deletions.clear()
            self.pending_rekordbox_deletions.clear()
            self.workspace_is_temporary = True
        elif source.is_dir():
            has_direct_files = any(
                item.is_file() and not item.name.startswith(".")
                for item in source.iterdir()
            )
            has_direct_directories = any(
                item.is_dir() and not item.name.startswith(".")
                for item in source.iterdir()
            )
            source_root = (
                source.parent
                if has_direct_files and not has_direct_directories
                else source
            )
            temporary = tempfile.TemporaryDirectory(prefix="rblg-xml-workspace-")
            workspace = Path(temporary.name) / source_root.name
            shutil.copytree(source_root, workspace)
            if self.temporary_sources is None:
                self.temporary_sources = []
            self.temporary_sources.append(temporary)
            self.scene_root = workspace
            self.macro_database_path = None
            self.xml_source_path = source_root
            self.group_aliases = self._load_group_aliases(workspace)
            self.pending_deletions.clear()
            self.pending_rekordbox_deletions.clear()
            self.workspace_is_temporary = True
        else:
            raise ValueError(f"Chemin introuvable : {source}")
        self.adapted_scene = None
        self.engine = None
        return self.scenes()

    def set_uploaded_database(self, content: bytes) -> list[SceneReference]:
        """Conserve une base envoyée par le navigateur puis la charge."""

        temporary = tempfile.TemporaryDirectory(prefix="rblg-upload-")
        database = Path(temporary.name) / "macro.db3"
        database.write_bytes(content)
        try:
            scenes = self.set_source(database)
            self.macro_database_path = None
        finally:
            temporary.cleanup()
        return scenes

    def set_uploaded_xml_files(
        self, files: list[dict[str, str]]
    ) -> list[SceneReference]:
        """Reconstruit localement le dossier choisi dans le navigateur."""

        temporary = tempfile.TemporaryDirectory(prefix="rblg-xml-")
        root = Path(temporary.name)
        try:
            selected_root: Path | None = None
            for item in files:
                relative = PurePosixPath(item["path"])
                if (
                    relative.is_absolute()
                    or ".." in relative.parts
                    or len(relative.parts) < 2
                ):
                    raise ValueError(f"Chemin XML invalide : {relative}")
                item_root = root / relative.parts[0]
                if selected_root is None:
                    selected_root = item_root
                elif selected_root != item_root:
                    raise ValueError("Les fichiers doivent provenir du même dossier")
                destination = root.joinpath(*relative.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_text(item["content"], encoding="utf-8")
            if self.temporary_sources is None:
                self.temporary_sources = []
            self.temporary_sources.append(temporary)
            assert selected_root is not None
            has_direct_directories = any(
                item.is_dir() and not item.name.startswith(".")
                for item in selected_root.iterdir()
            )
            self.scene_root = (
                selected_root if has_direct_directories else selected_root.parent
            )
            self.xml_source_path = None
            self.group_aliases = self._load_group_aliases(self.scene_root)
            self.pending_deletions.clear()
            self.pending_rekordbox_deletions.clear()
            self.workspace_is_temporary = True
            self.adapted_scene = None
            self.engine = None
            return self.scenes()
        except Exception:
            temporary.cleanup()
            raise

    def load(self, path: Path) -> SceneSummary:
        """Charge une macro via l'adaptateur métier."""

        try:
            adapted = self.adapter.load(path)
        except (OSError, ValueError) as error:
            raise ValueError(f"Impossible de charger la macro: {error}") from error
        self.adapted_scene = adapted
        preferences = self.preferences()
        self.engine = PlaybackEngine(
            adapted,
            link_rotate_with_prism=preferences.link_rotate_with_prism,
            force_prism_for_mh=preferences.force_prism_for_mh,
        )
        return SceneSummary(
            path=str(path),
            duration_beats=self.engine.duration_beats,
            fixture_count=len(adapted.fixtures),
        )

    def editor_document(self, fixture_id: str) -> MacroEditorDocument:
        """Transpose le XML d'une fixture de la macro active vers l'éditeur."""

        fixture = self._editor_fixture(fixture_id)
        assert fixture.source_path is not None
        return MacroEditorCodec().read(fixture.source_path, fixture_id)

    def update_editor_document(
        self, fixture_id: str, document: MacroEditorDocument
    ) -> MacroEditorDocument:
        """Valide, sérialise atomiquement puis recharge la macro active."""

        if document.fixture_id != fixture_id:
            raise ValueError("fixture_id incohérent")
        fixture = self._editor_fixture(fixture_id)
        assert fixture.source_path is not None
        result = MacroEditorCodec().write(fixture.source_path, document)
        assert self.adapted_scene is not None
        self.load(self.adapted_scene.source_path)
        return result

    def editor_groups(self) -> tuple[FixtureGroup, ...]:
        """Charge les seize groupes de fixtures de la macro active."""

        if self.adapted_scene is None:
            raise ValueError("Aucune macro chargée")
        return FixtureGroupStore(
            self.scene_root / ".rblg-compositions.json"
        ).load_shared()

    def save_editor_groups(
        self, groups: tuple[FixtureGroup, ...]
    ) -> tuple[FixtureGroup, ...]:
        """Persiste immédiatement les seize groupes de fixtures."""

        if self.adapted_scene is None:
            raise ValueError("Aucune macro chargée")
        known = {
            item.definition.fixture_id for item in self.adapted_scene.fixture_scenes
        }
        if any(
            fixture_id not in known
            for group in groups
            for fixture_id in group.fixture_ids
        ):
            raise ValueError("Un groupe contient une fixture inconnue")
        store = FixtureGroupStore(self.scene_root / ".rblg-compositions.json")
        store.save_shared(groups)
        return store.load_shared()

    def _editor_fixture(self, fixture_id: str):
        if self.adapted_scene is None:
            raise ValueError("Aucune macro chargée")
        fixture = next(
            (
                item
                for item in self.adapted_scene.fixture_scenes
                if item.definition.fixture_id == fixture_id
            ),
            None,
        )
        if fixture is None or fixture.source_path is None:
            raise ValueError(f"Aucun XML disponible pour {fixture_id}")
        return fixture

    def scenes(self) -> list[SceneReference]:
        """Liste les sous-répertoires directs et leur diagnostic de macro."""

        references = [
            SceneReference(
                macro_id=macro.macro_id,
                path=str(macro.path),
                name=macro.path.name,
                fixture_count=macro.fixture_count,
                fixture_files=macro.fixture_files,
                status=macro.status,
                warnings=macro.warnings,
                intensity=macro.intensity,
                mood=macro.mood,
                phase=macro.phase,
                group_key=self.group_aliases.get(macro.group_key, macro.group_key),
            )
            for macro in scan_macros(self.scene_root)
        ]
        return references

    def rename_group(self, current_name: str, next_name: str) -> list[SceneReference]:
        """Renomme logiquement un groupe dans l'espace de travail XML."""

        current = current_name.strip()
        renamed = next_name.strip()
        if not current or not renamed:
            raise ValueError("Les noms de groupe ne peuvent pas être vides")
        if any(character in renamed for character in ("/", "\\", "\0")):
            raise ValueError("Le nom du groupe contient un caractère interdit")
        canonical_groups = {macro.group_key for macro in scan_macros(self.scene_root)}
        targets = {
            canonical
            for canonical in canonical_groups
            if self.group_aliases.get(canonical, canonical) == current
        }
        if not targets:
            raise ValueError(f"Le groupe « {current} » est introuvable")
        displayed = {
            self.group_aliases.get(canonical, canonical)
            for canonical in canonical_groups - targets
        }
        if renamed in displayed:
            raise ValueError(f"Le groupe « {renamed} » existe déjà")
        for canonical in targets:
            if renamed == canonical:
                self.group_aliases.pop(canonical, None)
            else:
                self.group_aliases[canonical] = renamed
        self._write_group_aliases()
        return self.scenes()

    def remove_group(self, group_name: str) -> list[SceneReference]:
        """Supprime un groupe uniquement dans l'espace de travail temporaire."""

        if not self.workspace_is_temporary:
            raise ValueError(
                "Ouvrez d'abord un dossier XML pour créer un espace de travail"
            )
        targets = [
            macro
            for macro in scan_macros(self.scene_root)
            if self.group_aliases.get(macro.group_key, macro.group_key) == group_name
        ]
        if not targets:
            raise ValueError(f"Le groupe « {group_name} » est introuvable")
        removed_paths = {macro.path.resolve() for macro in targets}
        for path in removed_paths:
            if path.parent != self.scene_root.resolve():
                raise ValueError("Répertoire de macro extérieur à l'espace de travail")
            relative = path.relative_to(self.scene_root.resolve())
            self.pending_deletions.add(relative)
            self.pending_rekordbox_deletions.add(relative)
            shutil.rmtree(path)
        remaining_canonical = {
            macro.group_key for macro in scan_macros(self.scene_root)
        }
        self.group_aliases = {
            canonical: alias
            for canonical, alias in self.group_aliases.items()
            if canonical in remaining_canonical
        }
        self._write_group_aliases()
        if (
            self.adapted_scene is not None
            and self.adapted_scene.source_path.resolve() in removed_paths
        ):
            self.adapted_scene = None
            self.engine = None
        return self.scenes()

    def remove_macro(self, macro_path: Path) -> list[SceneReference]:
        """Retire une macro du workspace en attendant sa sauvegarde."""

        if not self.workspace_is_temporary:
            raise ValueError(
                "Ouvrez d'abord un dossier XML pour créer un espace de travail"
            )
        requested = macro_path.expanduser().resolve()
        available = {macro.path.resolve() for macro in scan_macros(self.scene_root)}
        if requested not in available:
            raise ValueError("La macro sélectionnée est introuvable")
        root = self.scene_root.resolve()
        if requested.parent != root:
            raise ValueError("Répertoire de macro extérieur à l'espace de travail")
        relative = requested.relative_to(root)
        self.pending_deletions.add(relative)
        self.pending_rekordbox_deletions.add(relative)
        shutil.rmtree(requested)
        if (
            self.adapted_scene is not None
            and self.adapted_scene.source_path.resolve() == requested
        ):
            self.adapted_scene = None
            self.engine = None
        return self.scenes()

    def group_colours(self, group_key: str) -> dict[str, object]:
        """Inventorie les couleurs XML par macro et fixture d'un groupe."""

        references = [
            reference
            for reference in self.scenes()
            if reference.group_key == group_key and reference.status != "invalid"
        ]
        if not references:
            raise ValueError(f"Le groupe « {group_key} » est introuvable")

        fixture_order = {
            fixture.fixture_id: index
            for index, fixture in enumerate(rekordbox_fixture_catalog())
        }
        fixtures: dict[str, dict[str, str]] = {
            fixture.fixture_id: {
                "fixture_id": fixture.fixture_id,
                "category": fixture.category.value,
                "label": fixture.label,
            }
            for fixture in rekordbox_fixture_catalog()
        }
        usages: dict[tuple[str, str, int], int] = {}
        macros: list[dict[str, str | None]] = []

        for reference in references:
            macros.append(
                {
                    "path": reference.path,
                    "name": reference.name,
                    "phase": reference.phase,
                }
            )
            try:
                adapted = self.adapter.load(Path(reference.path))
            except (OSError, ValueError):
                continue
            for item in adapted.fixture_scenes:
                fixture_id = item.definition.fixture_id
                colour = getattr(item.scene, "colour", None)
                for block in getattr(colour, "blocks", ()):
                    for point in (block.colourleft, block.colourright):
                        value = int(point.value)
                        key = (reference.path, fixture_id, value)
                        usages[key] = usages.get(key, 0) + 1

        def fixture_sort_key(fixture: dict[str, str]) -> tuple[int, str]:
            return (
                fixture_order.get(fixture["fixture_id"], len(fixture_order)),
                fixture["fixture_id"],
            )

        wheel_colours: dict[str, list[dict[str, object]]] = {}
        wheel_overrides = self.colour_palettes()["wheel_overrides"]
        if self.patch_service is not None and self.fixture_profiles is not None:
            for entry in self.patch_service.patch.entries:
                if entry.fixture_id not in fixtures:
                    continue
                profile = self.fixture_profiles.get(entry.profile_id)
                if profile is None:
                    continue
                try:
                    source = json.loads(
                        Path(profile.source_file).read_text(encoding="utf-8")
                    )
                    wheels = source.get("_rekordbox", {}).get("wheels", {})
                except (AttributeError, OSError, TypeError, ValueError):
                    continue
                colours: list[dict[str, object]] = []
                for wheel_index, slots in wheels.items():
                    for slot in slots if isinstance(slots, list) else ():
                        rgb = slot.get("rgb") if isinstance(slot, dict) else None
                        if not (
                            isinstance(rgb, list)
                            and len(rgb) == 3
                            and all(isinstance(value, int) for value in rgb)
                        ):
                            continue
                        key = (
                            f"{entry.fixture_id}:{profile.profile_id}:{wheel_index}:"
                            f"{int(slot.get('position', 0))}"
                        )
                        hex_colour = str(
                            wheel_overrides.get(
                                key,
                                f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}",
                            )
                        )
                        overridden_rgb = [
                            int(hex_colour[index : index + 2], 16)
                            for index in (1, 3, 5)
                        ]
                        colours.append(
                            {
                                "key": key,
                                "wheel": int(wheel_index),
                                "position": int(slot.get("position", 0)),
                                "name": str(
                                    slot.get("identifier")
                                    or slot.get("name")
                                    or f"Position {slot.get('position', 0)}"
                                ),
                                "rgb": overridden_rgb,
                                "hex": hex_colour,
                            }
                        )
                wheel_colours[entry.fixture_id] = colours

        return {
            "group_key": group_key,
            "macros": macros,
            "fixtures": sorted(fixtures.values(), key=fixture_sort_key),
            "wheel_colours": wheel_colours,
            "usages": [
                {
                    "macro_path": macro_path,
                    "fixture_id": fixture_id,
                    "value": value,
                    "hex": f"#{(value & 0xFFFFFF):06X}",
                    "rgb": [
                        (value >> 16) & 0xFF,
                        (value >> 8) & 0xFF,
                        value & 0xFF,
                    ],
                    "occurrences": occurrences,
                }
                for (macro_path, fixture_id, value), occurrences in usages.items()
            ],
        }

    def replace_group_colour(
        self,
        group_key: str,
        old_value: int,
        new_value: int,
        macro_paths: list[str],
        fixture_ids: list[str],
    ) -> dict[str, int]:
        """Remplace une valeur Colour dans les macros et fixtures sélectionnées."""

        references = {
            reference.path: reference
            for reference in self.scenes()
            if reference.group_key == group_key and reference.status != "invalid"
        }
        selected_paths = set(macro_paths) & references.keys()
        selected_fixtures = set(fixture_ids)
        if not selected_paths or not selected_fixtures:
            raise ValueError("Sélection de macros ou de fixtures vide")
        source_files: set[Path] = set()
        for macro_path in selected_paths:
            adapted = self.adapter.load(Path(macro_path))
            source_files.update(
                item.source_path
                for item in adapted.fixture_scenes
                if item.definition.fixture_id in selected_fixtures
                and item.source_path is not None
            )
        pattern = re.compile(
            rf"""(\bcolour(?:left|right)\s*=\s*["']){re.escape(str(old_value))}(["'])"""
        )
        replacements = 0
        for source_file in source_files:
            content = source_file.read_text(encoding="utf-8")
            updated, count = pattern.subn(rf"\g<1>{new_value}\g<2>", content)
            if count:
                source_file.write_text(updated, encoding="utf-8")
                replacements += count
        self.adapted_scene = None
        self.engine = None
        return {"files_updated": len(source_files), "replacements": replacements}

    def colour_palettes(self) -> dict[str, object]:
        """Charge la palette éditable et les corrections locales des roues."""

        path = self.colour_palettes_path or (
            self.preferences_path.with_name(".simulator-colour-palettes.json")
            if self.preferences_path is not None else None
        )
        defaults: dict[str, object] = {
            "palette": list(DEFAULT_COLOUR_PALETTE),
            "wheel_overrides": {},
        }
        if path is None or not path.is_file():
            return defaults
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            return self._validate_colour_palettes(payload)
        except (OSError, TypeError, ValueError):
            return defaults

    def save_colour_palettes(self, payload: dict[str, Any]) -> dict[str, object]:
        """Persiste les couleurs personnalisées sans altérer les profils DMX."""

        validated = self._validate_colour_palettes(payload)
        path = self.colour_palettes_path or (
            self.preferences_path.with_name(".simulator-colour-palettes.json")
            if self.preferences_path is not None else None
        )
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(validated, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temporary.replace(path)
        return validated

    @staticmethod
    def _validate_colour_palettes(payload: dict[str, Any]) -> dict[str, object]:
        pattern = re.compile(r"^#[0-9A-Fa-f]{6}$")
        palette = payload.get("palette", DEFAULT_COLOUR_PALETTE)
        overrides = payload.get("wheel_overrides", {})
        if (
            not isinstance(palette, list)
            or not palette
            or not all(
                isinstance(colour, str) and pattern.fullmatch(colour)
                for colour in palette
            )
            or not isinstance(overrides, dict)
            or not all(
                isinstance(key, str)
                and isinstance(colour, str)
                and pattern.fullmatch(colour)
                for key, colour in overrides.items()
            )
        ):
            raise ValueError("Format de palette de couleurs invalide")
        # A projector can emit white, but not the three grey shades that used
        # to simulate brightness in the Gradient palette. Brightness belongs
        # to the dimmer channel, not to the colour palette.
        unsupported_greys = {"#D9D9D9", "#A0A0A0", "#606060"}
        projector_palette = [
            colour.upper()
            for colour in palette
            if colour.upper() not in unsupported_greys
        ] or ["#FFFFFF"]
        return {
            "palette": projector_palette,
            "wheel_overrides": {
                key: colour.upper() for key, colour in overrides.items()
            },
        }

    def save_all_xml_files(self) -> dict[str, object]:
        """Recopie l'espace XML complet dans le dossier ouvert initialement."""

        if self.xml_source_path is None:
            raise ValueError("Ouvrez d'abord un dossier XML local")
        self._write_group_aliases()
        self._apply_pending_deletions(self.xml_source_path)
        shutil.copytree(self.scene_root, self.xml_source_path, dirs_exist_ok=True)
        files_saved = sum(1 for path in self.scene_root.rglob("*") if path.is_file())
        self.pending_deletions.clear()
        return {
            "directory": str(self.xml_source_path),
            "files_saved": files_saved,
        }

    def save_all_xml_files_as(self, destination: Path) -> dict[str, object]:
        """Recopie l'espace XML complet dans un nouveau dossier choisi."""

        target = destination.expanduser().resolve()
        source = self.scene_root.resolve()
        if target == source or target.is_relative_to(source):
            raise ValueError(
                "Le dossier de destination doit être extérieur au dossier source"
            )
        target.mkdir(parents=True, exist_ok=True)
        self._write_group_aliases()
        self._apply_pending_deletions(target)
        shutil.copytree(self.scene_root, target, dirs_exist_ok=True)
        files_saved = sum(1 for path in self.scene_root.rglob("*") if path.is_file())
        self.xml_source_path = target
        self.pending_deletions.clear()
        return {"directory": str(target), "files_saved": files_saved}

    def source_status(self) -> dict[str, bool]:
        """Indique les destinations disponibles pour le workspace courant."""

        database = self._configured_macro_database()
        return {
            "save_requires_destination": self.xml_source_path is None,
            "can_export_to_rekordbox": bool(database and database.is_file()),
        }

    def export_to_rekordbox(self) -> dict[str, object]:
        """Réinjecte le workspace dans macro.db3 après une sauvegarde de sécurité."""

        database = self._configured_macro_database()
        if database is None or not database.is_file():
            raise ValueError(
                "Chargez un fichier macro.db3 local avant l'export vers Rekordbox"
            )
        backup = database.with_name(
            f"{database.name}.backup-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}"
        )
        with sqlite3.connect(database) as source_connection:
            with sqlite3.connect(backup) as backup_connection:
                source_connection.backup(backup_connection)
        service = MacroDatabaseService()
        deleted_ids = tuple(
            int(relative.name.split("-", 1)[0])
            for relative in self.pending_rekordbox_deletions
            if relative.name.split("-", 1)[0].isdigit()
        )
        try:
            imported = service.import_macros(database, self.scene_root)
            deleted = service.delete_macro_ids(database, deleted_ids)
        except Exception:
            shutil.copy2(backup, database)
            raise
        self.pending_rekordbox_deletions.clear()
        return {
            "macros_exported": len(imported.macros),
            "files_exported": imported.files_imported,
            "macros_deleted": len(deleted.macros),
            "backup_path": str(backup),
        }

    def _apply_pending_deletions(self, destination: Path) -> None:
        root = destination.expanduser().resolve()
        for relative in self.pending_deletions:
            target = root / relative
            if target.parent != root:
                raise ValueError("Suppression extérieure au dossier de destination")
            if target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()

    def _load_group_aliases(self, root: Path) -> dict[str, str]:
        path = root / GROUP_ALIASES_FILE
        if not path.is_file():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            aliases = payload.get("aliases", {})
            return {
                str(source): str(target)
                for source, target in aliases.items()
                if str(source).strip() and str(target).strip()
            }
        except (OSError, TypeError, ValueError):
            return {}

    def _write_group_aliases(self) -> None:
        if not self.scene_root.is_dir():
            return
        path = self.scene_root / GROUP_ALIASES_FILE
        if self.group_aliases:
            path.write_text(
                json.dumps(
                    {"schema_version": 1, "aliases": self.group_aliases},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        else:
            path.unlink(missing_ok=True)

    def require_engine(self) -> PlaybackEngine:
        """Retourne le moteur actif ou une erreur explicite de chargement."""

        if self.engine is None:
            raise ValueError("Aucune scène chargée")
        return self.engine

    def rekordbox_macro_assignments(self) -> dict[str, object]:
        """Expose les affectations de la base actuellement chargée."""

        database = self._configured_macro_database()
        if database is None or not database.is_file():
            raise ValueError(
                "Chargez le fichier macro.db3 local de Rekordbox avant l'édition"
            )
        assignments = MacroDatabaseService().macro_assignments(database)
        return {
            "database_path": str(database),
            "intensities": sorted(
                {item.intensity for item in assignments},
                key=lambda value: {"LOW": 0, "MID": 1, "HIGH": 2}.get(value, 99),
            ),
            "moods": sorted(
                {item.mood for item in assignments},
                key=lambda value: (
                    (
                        "COOL",
                        "NATURAL",
                        "HOT",
                        "SUBTLE",
                        "WARM",
                        "VIVID",
                        "CLUB1",
                        "CLUB2",
                        "AMBIENT",
                    ).index(value)
                    if value
                    in {
                        "COOL",
                        "NATURAL",
                        "HOT",
                        "SUBTLE",
                        "WARM",
                        "VIVID",
                        "CLUB1",
                        "CLUB2",
                        "AMBIENT",
                    }
                    else 99
                ),
            ),
            "assignments": [asdict(item) for item in assignments],
        }

    def publish_rekordbox_macro_assignments(
        self,
        payload: dict[str, Any],
    ) -> dict[str, object]:
        """Valide puis publie les choix du panneau Edit Group."""

        database = self._configured_macro_database()
        if database is None or not database.is_file():
            raise ValueError(
                "Chargez le fichier macro.db3 local de Rekordbox avant la publication"
            )
        raw_updates = payload.get("assignments")
        if not isinstance(raw_updates, list):
            raise ValueError("assignments doit être une liste")
        try:
            updates = tuple(
                MacroAssignmentUpdate(
                    macro_pattern_id=int(item["macro_pattern_id"]),
                    phase=int(item["phase"]),
                    macro_id=int(item["macro_id"]),
                    initial_macro_id=int(item["initial_macro_id"]),
                )
                for item in raw_updates
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("Affectation de macro invalide") from error
        result = MacroDatabaseService().publish_macro_assignments(database, updates)
        return {
            "assignments_updated": result.assignments_updated,
            "backup_path": str(result.backup_path),
        }

    def _configured_macro_database(self) -> Path | None:
        if self.macro_database_path is not None:
            return (
                self.macro_database_path / "macro.db3"
                if self.macro_database_path.is_dir()
                else self.macro_database_path
            )
        configured = self.preferences().macro_database_path.strip()
        if configured:
            path = Path(configured).expanduser().resolve()
            return path / "macro.db3" if path.is_dir() else path
        return detect_rekordbox_paths().macro_database

    def rekordbox_paths(self) -> dict[str, object]:
        detected = detect_rekordbox_paths()
        preferences = self.preferences()
        lighting = (
            self.rekordbox_lighting_path
            or (
                Path(preferences.rekordbox_lighting_path).expanduser()
                if preferences.rekordbox_lighting_path.strip()
                else detected.lighting_directory
            )
        )
        macro = self._configured_macro_database() or detected.macro_database
        fixture = (
            Path(preferences.rekordbox_fixture_database_path).expanduser()
            if preferences.rekordbox_fixture_database_path.strip()
            else (
                (lighting / "master.db3")
                if lighting and (lighting / "master.db3").is_file()
                else (
                    (lighting / "master.db")
                    if lighting and (lighting / "master.db").is_file()
                    else detected.fixture_database
                )
            )
        )
        payload = detected.payload()
        payload.update(
            {
                "lighting_directory": str(lighting) if lighting else None,
                "macro_database": str(macro) if macro else None,
                "user_database": (
                    str(lighting / "user.db3")
                    if lighting and (lighting / "user.db3").is_file()
                    else None
                ),
                "fixture_database": str(fixture) if fixture else None,
            }
        )
        payload["complete"] = all(
            payload[key] for key in (
                "macro_database", "user_database", "fixture_database"
            )
        )
        return payload

    def direct_control_service(self) -> DirectControlService:
        paths = self.rekordbox_paths()
        lighting = paths.get("lighting_directory")
        if not lighting:
            raise ValueError("Répertoire Rekordbox Lighting introuvable")
        return DirectControlService(
            Path(str(lighting)),
            fixture_database=(
                Path(str(paths["fixture_database"]))
                if paths.get("fixture_database")
                else None
            ),
            macro_database=(
                Path(str(paths["macro_database"]))
                if paths.get("macro_database")
                else None
            ),
        )

    def preferences(self) -> ApplicationPreferences:
        """Charge les préférences persistantes ou les valeurs par défaut."""

        if self.preferences_path is None or not self.preferences_path.is_file():
            return ApplicationPreferences()
        try:
            return ApplicationPreferences.model_validate_json(
                self.preferences_path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            return ApplicationPreferences()

    def save_preferences(
        self, preferences: ApplicationPreferences
    ) -> ApplicationPreferences:
        """Persiste les préférences dans le support applicatif."""

        configured_database = preferences.macro_database_path.strip()
        self.macro_database_path = (
            Path(configured_database).expanduser().resolve()
            if configured_database
            else None
        )
        self.rekordbox_lighting_path = (
            Path(preferences.rekordbox_lighting_path).expanduser().resolve()
            if preferences.rekordbox_lighting_path.strip()
            else None
        )
        if self.preferences_path is not None:
            self.preferences_path.parent.mkdir(parents=True, exist_ok=True)
            # Several setup controls may persist their value at the same time.
            # Give every request its own temporary file so concurrent atomic
            # replacements cannot steal one another's source file.
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.preferences_path.parent,
                prefix=f".{self.preferences_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                json.dump(
                    preferences.model_dump(),
                    temporary_file,
                    ensure_ascii=False,
                    indent=2,
                )
                temporary_file.write("\n")
                temporary = Path(temporary_file.name)
            try:
                temporary.replace(self.preferences_path)
            finally:
                temporary.unlink(missing_ok=True)
        if self.engine is not None:
            self.engine.configure_prism(
                link_rotate_with_prism=preferences.link_rotate_with_prism,
                force_prism_for_mh=preferences.force_prism_for_mh,
            )
        self.configure_osc(preferences)
        return preferences

    def require_dmx_services(
        self,
    ) -> tuple[DmxInterfaceStore, PatchService, FixtureProfileRepository]:
        if (
            self.dmx_interface_store is None
            or self.patch_service is None
            or self.fixture_profiles is None
        ):
            raise ValueError("Les services DMX ne sont pas configurés")
        return (
            self.dmx_interface_store,
            self.patch_service,
            self.fixture_profiles,
        )

    def connect_dmx(self) -> None:
        interface, patch, profiles = self.require_dmx_services()
        config = interface.config
        if not config.enabled:
            raise ValueError("La sortie DMX doit être explicitement autorisée")
        self.disconnect_dmx()
        output: DmxTransport
        if config.interface_type is DmxInterfaceType.ARTNET:
            output = ArtNetOutput(config)
        elif config.interface_type is DmxInterfaceType.OPEN_DMX_USB:
            require_ftdi_usb_device(config.usb_device or "")
            output = OpenDmxUsbOutput(config)
        elif config.interface_type is DmxInterfaceType.ENTTEC_DMX_USB_PRO:
            require_ftdi_usb_device(config.usb_device or "")
            output = EnttecDmxUsbProOutput(config)
        else:
            raise ValueError("Aucune interface DMX n'est sélectionnée")
        engine = DmxOutputEngine(
            DmxMapper(
                profiles,
                self.dmx_dimmer_levels,
                {
                    placement.fixture_id: (
                        placement.pan_limit_min,
                        placement.pan_limit_max,
                        placement.tilt_limit_min,
                        placement.tilt_limit_max,
                    )
                    for placement in self.placement_store.profile.fixtures
                },
            ),
            patch.patch,
            output,
            refresh_rate=config.refresh_rate,
        )
        try:
            if config.interface_type in {
                DmxInterfaceType.OPEN_DMX_USB,
                DmxInterfaceType.ENTTEC_DMX_USB_PRO,
            }:
                output.connect()
            if isinstance(output, EnttecDmxUsbProOutput):
                output.verify_protocol()
            engine.start()
        except Exception:
            output.disconnect()
            raise
        self.dmx_output_engine = engine
        if self.moving_head_test is not None:
            engine.set_moving_head_test(*self.moving_head_test)

    def disconnect_dmx(self) -> None:
        if self.dmx_output_engine is not None:
            self.dmx_output_engine.stop()
            self.dmx_output_engine = None
        self.direct_control_active.clear()

    def submit_dmx_frame(self, frame: SceneFrame) -> None:
        self.latest_frame = frame
        if self.dmx_output_engine is not None:
            self.dmx_output_engine.submit(frame)

    def refresh_dmx_movement_limits(self) -> None:
        """Actualise les limites physiques sans reconnecter l’interface DMX."""

        if self.dmx_output_engine is None:
            return
        self.dmx_output_engine.mapper.set_movement_limits(
            {
                placement.fixture_id: (
                    placement.pan_limit_min,
                    placement.pan_limit_max,
                    placement.tilt_limit_min,
                    placement.tilt_limit_max,
                )
                for placement in self.placement_store.profile.fixtures
            }
        )

    def remote_display_url(self, request: Request) -> str:
        """Construit une URL LAN sans dépendre d'un service externe."""

        candidates: list[str] = []
        probe: socket.socket | None = None
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            probe.connect(("192.0.2.1", 9))
            candidates.append(str(probe.getsockname()[0]))
        except OSError:
            pass
        finally:
            if probe is not None:
                probe.close()
        try:
            candidates.extend(
                address[4][0]
                for address in socket.getaddrinfo(
                    socket.gethostname(), None, family=socket.AF_INET
                )
            )
        except OSError:
            pass
        host = next(
            (value for value in candidates if not value.startswith("127.")),
            request.url.hostname or "127.0.0.1",
        )
        port = request.url.port
        authority = f"{host}:{port}" if port else host
        return f"{request.url.scheme}://{authority}/remote"

    def set_dmx_dimmer_levels(self, payload: dict[str, Any]) -> dict[str, float]:
        levels = dict(self.dmx_dimmer_levels)
        for group in DMX_DIMMER_GROUPS:
            if group not in payload:
                continue
            value = float(payload[group])
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"Le dimmer {group} doit être compris entre 0 et 1")
            levels[group] = value
        self.dmx_dimmer_levels = levels
        if self.dmx_output_engine is not None:
            self.dmx_output_engine.mapper.set_dimmer_levels(levels)
        return dict(levels)


def _editor_fixture_capabilities(
    service: SimulatorService,
    fixture_id: str,
) -> dict[str, object]:
    """Déduit les pistes éditables du référentiel logique Rekordbox.

    Le patch physique enrichit les roues de gobos et de couleurs, mais il ne
    doit jamais retirer une piste XML prise en charge par une fixture logique.
    Le Macro Editor édite la cible Rekordbox, indépendamment du matériel patché.
    """

    logical_fixture = rekordbox_fixture(fixture_id)
    logical_channels = (
        logical_fixture.fixture.channels if logical_fixture is not None else frozenset()
    )
    is_legacy_moving_head = fixture_id.casefold().startswith("mh-")
    logical_capabilities = {
        "position": (
            {LogicalChannel.PAN, LogicalChannel.TILT} <= logical_channels
            or is_legacy_moving_head
        ),
        "rotate": (
            LogicalChannel.ROTATE in logical_channels or is_legacy_moving_head
        ),
        "gobo": LogicalChannel.GOBO in logical_channels or is_legacy_moving_head,
    }
    if service.patch_service is None or service.fixture_profiles is None:
        return {
            "capabilities": logical_capabilities,
            "capability_source": "rekordbox_logical",
            "gobos": [],
            "colour_wheel": [],
        }

    entries = [
        entry
        for entry in service.patch_service.patch.entries
        if entry.fixture_id == fixture_id
    ]
    gobo_choices: dict[int, dict[str, object]] = {}
    colour_wheel: dict[str, dict[str, object]] = {}
    wheel_overrides = service.colour_palettes()["wheel_overrides"]
    for entry in entries:
        profile = service.fixture_profiles.get(entry.profile_id)
        mode = profile.mode(entry.mode) if profile is not None else None
        if profile is None or mode is None:
            continue
        gobo_wheels = profile_gobo_wheels(profile)
        for wheel in gobo_wheels:
            for slot in wheel["slots"]:
                display_index = max(1, slot["position"] - 1)
                gobo_index = display_index * 10
                choice = gobo_choices.setdefault(
                    gobo_index,
                    {
                        "value": gobo_index,
                        "label": f"Gobo {display_index}",
                        "image_url": None,
                    },
                )
                key = f'{wheel["wheel"]}:{slot["position"]}'
                filename = entry.gobo_images.get(key)
                if filename and choice["image_url"] is None:
                    choice["image_url"] = _gobo_image_url(
                        service.patch_service.path.parent,
                        entry.entry_id,
                        key,
                        filename,
                    )
        try:
            profile_source = json.loads(
                Path(profile.source_file).read_text(encoding="utf-8")
            )
            wheels = profile_source.get("_rekordbox", {}).get("wheels", {})
        except (AttributeError, OSError, TypeError, ValueError):
            wheels = {}
        for wheel_index, slots in wheels.items() if isinstance(wheels, dict) else ():
            for slot in slots if isinstance(slots, list) else ():
                rgb = slot.get("rgb") if isinstance(slot, dict) else None
                if not (
                    isinstance(rgb, list)
                    and len(rgb) == 3
                    and all(isinstance(value, int) for value in rgb)
                ):
                    continue
                key = (
                    f"{entry.fixture_id}:{profile.profile_id}:{wheel_index}:"
                    f"{int(slot.get('position', 0))}"
                )
                default_hex = f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"
                hex_colour = str(wheel_overrides.get(key, default_hex)).upper()
                colour_wheel.setdefault(
                    hex_colour,
                    {
                        "hex": hex_colour,
                        "name": str(
                            slot.get("identifier")
                            or slot.get("name")
                            or f"Position {slot.get('position', 0)}"
                        ),
                    },
                )

    return {
        "capabilities": logical_capabilities,
        "capability_source": "rekordbox_logical",
        "gobos": [gobo_choices[key] for key in sorted(gobo_choices)],
        "colour_wheel": list(colour_wheel.values()),
    }


def create_router(service: SimulatorService) -> APIRouter:
    """Construit le routeur API du jalon A."""

    if service.patch_service is not None:
        try:
            service.patch_service.patch = enrich_patch_fixture_labels(
                service.patch_service.patch,
                service.rekordbox_lighting_path or DEFAULT_REKORDBOX_LIGHTING_DIRECTORY,
            )
        except (OSError, sqlite3.DatabaseError, ValueError):
            pass

    router = APIRouter(prefix="/api")

    @router.get("/about")
    def about() -> dict[str, str]:
        """Expose les métadonnées publiques de cette version de l'application."""

        return {
            "version": APP_VERSION,
            "designer": "David ROGÉ",
        }

    @router.get("/preferences", response_model=ApplicationPreferences)
    def preferences() -> ApplicationPreferences:
        return service.preferences()

    @router.get("/rekordbox/paths")
    def rekordbox_paths() -> dict[str, object]:
        return service.rekordbox_paths()

    @router.put("/preferences", response_model=ApplicationPreferences)
    def save_preferences(
        payload: ApplicationPreferences,
    ) -> ApplicationPreferences:
        return service.save_preferences(payload)

    @router.get("/osc/status")
    def osc_status() -> dict[str, object]:
        return service.osc_status()

    @router.get("/remote/status")
    def remote_status(request: Request) -> dict[str, object]:
        preferences = service.preferences()
        return {
            "enabled": preferences.remote_display_enabled,
            "url": service.remote_display_url(request),
            "frame_available": service.latest_frame is not None,
        }

    @router.get("/remote/frame")
    def remote_frame() -> dict[str, object]:
        if not service.preferences().remote_display_enabled:
            raise HTTPException(status_code=403, detail="Remote display is disabled")
        return {
            "frame": (
                service.latest_frame.model_dump(mode="json")
                if service.latest_frame is not None
                else None
            )
        }

    @router.get("/remote/qrcode")
    def remote_qrcode(request: Request) -> Response:
        try:
            import qrcode
            import qrcode.image.svg
        except ImportError as error:
            raise HTTPException(
                status_code=503, detail="QR code support unavailable"
            ) from error
        output = io.BytesIO()
        image = qrcode.make(
            service.remote_display_url(request),
            image_factory=qrcode.image.svg.SvgPathImage,
        )
        image.save(output)
        return Response(content=output.getvalue(), media_type="image/svg+xml")

    @router.get("/dmx/status")
    def dmx_status() -> dict[str, object]:
        interface, patch, _ = service.require_dmx_services()
        status = (
            service.dmx_output_engine.status()
            if service.dmx_output_engine is not None
            else None
        )
        return {
            "interface_type": interface.config.interface_type.value,
            "enabled": interface.config.enabled,
            "connected": status.connected if status else False,
            "running": status.running if status else False,
            "output_active": status.output_active if status else False,
            "patched_fixtures": len(patch.patch.entries),
            "frames_sent": status.frames_sent if status else 0,
            "frames_lost": status.frames_lost if status else 0,
            "last_frame_age": status.last_frame_age if status else None,
            "last_error": status.last_error if status else None,
        }

    @router.get("/dmx/dimmers")
    def dmx_dimmers() -> dict[str, float]:
        return dict(service.dmx_dimmer_levels)

    @router.put("/dmx/dimmers")
    def save_dmx_dimmers(payload: dict[str, Any]) -> dict[str, float]:
        try:
            return service.set_dmx_dimmer_levels(payload)
        except (TypeError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post("/dmx/connect")
    def connect_dmx() -> dict[str, object]:
        try:
            service.connect_dmx()
        except (OSError, RuntimeError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return dmx_status()

    @router.post("/dmx/test")
    def test_dmx_connection(payload: dict[str, Any]) -> dict[str, object]:
        try:
            config = interface_config_from_payload(payload)
            if config.interface_type is DmxInterfaceType.ARTNET:
                output: DmxTransport = ArtNetOutput(config)
            elif config.interface_type is DmxInterfaceType.OPEN_DMX_USB:
                device = require_ftdi_usb_device(config.usb_device or "")
                output = OpenDmxUsbOutput(config)
            elif config.interface_type is DmxInterfaceType.ENTTEC_DMX_USB_PRO:
                device = require_ftdi_usb_device(config.usb_device or "")
                output = EnttecDmxUsbProOutput(config)
            else:
                raise ValueError("Sélectionnez une interface DMX à tester")
            output.connect()
            try:
                firmware_version = (
                    output.verify_protocol()
                    if isinstance(output, EnttecDmxUsbProOutput)
                    else None
                )
                bytes_sent = output.blackout({0})
            finally:
                output.disconnect()
        except (OSError, RuntimeError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        result: dict[str, object] = {
            "interface_type": config.interface_type.value,
            "bytes_sent": bytes_sent,
        }
        if config.interface_type in {
            DmxInterfaceType.OPEN_DMX_USB,
            DmxInterfaceType.ENTTEC_DMX_USB_PRO,
        }:
            result.update(
                {
                    "hardware_verification": (
                        "protocol_verified"
                        if config.interface_type is DmxInterfaceType.ENTTEC_DMX_USB_PRO
                        else "ftdi_compatible"
                    ),
                    "device_description": device.description,
                    "serial_number": device.serial_number,
                }
            )
        if firmware_version is not None:
            result["firmware_version"] = firmware_version
        return result

    @router.post("/dmx/disconnect")
    def disconnect_dmx() -> dict[str, object]:
        service.disconnect_dmx()
        return dmx_status()

    @router.post("/dmx/moving-head-test")
    def update_moving_head_test(payload: MovingHeadTestRequest) -> dict[str, object]:
        """Pilote une entrée de lyre physique sans modifier la lecture courante."""

        _, patch, profiles = service.require_dmx_services()
        entry = next(
            (item for item in patch.patch.entries if item.entry_id == payload.entry_id),
            None,
        )
        if entry is None or not entry.enabled:
            raise HTTPException(status_code=404, detail="Lyre de test introuvable")
        profile = profiles.get(entry.profile_id)
        categories = " ".join(profile.categories if profile else ()).upper()
        if "MOVING" not in categories and "HEAD" not in categories:
            raise HTTPException(
                status_code=400,
                detail="L’appareil sélectionné n’est pas une lyre",
            )
        state = FixtureState(
            fixture_id=entry.fixture_id,
            fixture_type=FixtureType.MOVING_HEAD,
            dimmer=1,
            colour_rgb=(255, 255, 255),
            pan=payload.pan,
            tilt=payload.tilt,
            strobe_hz=0,
            active=True,
        )
        service.moving_head_test = (entry.entry_id, state)
        if service.dmx_output_engine is not None:
            service.dmx_output_engine.set_moving_head_test(entry.entry_id, state)
        return {
            "entry_id": entry.entry_id,
            "pan": payload.pan,
            "tilt": payload.tilt,
            "dimmer": 1,
            "dmx_connected": service.dmx_output_engine is not None,
        }

    @router.delete("/dmx/moving-head-test")
    def stop_moving_head_test() -> dict[str, bool]:
        service.moving_head_test = None
        if service.dmx_output_engine is not None:
            service.dmx_output_engine.set_moving_head_test(None, None)
        return {"active": False}

    @router.post("/dmx/blackout")
    def blackout_dmx() -> dict[str, object]:
        if service.dmx_output_engine is None:
            raise HTTPException(
                status_code=409, detail="La sortie DMX n'est pas connectée"
            )
        try:
            service.dmx_output_engine.blackout()
        except (OSError, RuntimeError, ValueError) as error:
            raise HTTPException(status_code=500, detail=str(error)) from error
        return dmx_status()

    @router.get("/dmx/universes")
    def dmx_universes() -> dict[str, object]:
        snapshots = (
            service.dmx_output_engine.universe_snapshots()
            if service.dmx_output_engine is not None
            else {}
        )
        return {
            "universes": [
                {
                    "universe": number,
                    "channels": list(values),
                }
                for number, values in sorted(snapshots.items())
            ]
        }

    @router.get("/dmx/interfaces")
    def dmx_interfaces() -> dict[str, object]:
        interface, _, _ = service.require_dmx_services()
        payload = asdict(interface.config)
        payload["interface_type"] = interface.config.interface_type.value
        return payload

    @router.get("/dmx/usb/devices")
    def dmx_usb_devices() -> dict[str, object]:
        try:
            devices = list_open_dmx_usb_devices()
        except (OSError, RuntimeError) as error:
            raise HTTPException(status_code=500, detail=str(error)) from error
        return {"devices": [device.payload() for device in devices]}

    @router.put("/dmx/interface")
    def save_dmx_interface(payload: dict[str, Any]) -> dict[str, object]:
        interface, patch, _ = service.require_dmx_services()
        try:
            config = interface_config_from_payload(payload)
            errors = patch.validate(patch.patch, config.interface_type)
            if errors:
                raise ValueError("; ".join(errors))
            service.disconnect_dmx()
            interface.save(config)
        except (TypeError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except OSError as error:
            raise HTTPException(
                status_code=500,
                detail=f"Impossible d'enregistrer la configuration DMX : {error}",
            ) from error
        response = asdict(config)
        response["interface_type"] = config.interface_type.value
        return response

    @router.get("/fixture-profiles")
    def fixture_profiles() -> list[dict[str, object]]:
        _, _, profiles = service.require_dmx_services()
        return [_profile_payload(profile) for profile in profiles.profiles()]

    @router.get("/fixture-profiles/{profile_id:path}")
    def fixture_profile(profile_id: str) -> dict[str, object]:
        _, _, profiles = service.require_dmx_services()
        profile = profiles.get(profile_id)
        if profile is None:
            raise HTTPException(status_code=404, detail="Profil de fixture introuvable")
        return _profile_payload(profile)

    @router.get("/dmx/patch")
    def dmx_patch() -> dict[str, object]:
        _, patch, _ = service.require_dmx_services()
        return patch_payload(patch.patch)

    @router.get("/visual-rig")
    def visual_rig() -> dict[str, Any]:
        """Construit les instances 3D depuis le patch physique actif."""

        _, patch, profiles = service.require_dmx_services()
        return visual_rig_payload(
            patch.patch,
            profiles,
            service.placement_store,
        )

    @router.get("/dmx/gobos")
    def dmx_gobos() -> dict[str, object]:
        _, patch, _ = service.require_dmx_services()
        return {
            "fixtures": [
                {
                    "fixture_id": entry.entry_id,
                    "source_fixture_id": entry.fixture_id,
                    "wheel": int(key.split(":")[0]),
                    "images": {
                        key.split(":")[1]: _gobo_image_url(
                            patch.path.parent,
                            entry.entry_id,
                            key,
                            filename,
                        )
                        for key, filename in entry.gobo_images.items()
                    },
                }
                for entry in patch.patch.entries
                if entry.enabled
                and entry.gobo_images
                and (key := next(iter(entry.gobo_images)))
            ]
        }

    @router.put("/dmx/patch/gobos/{entry_id}/{wheel}/{slot}")
    async def upload_gobo_image(
        entry_id: str,
        wheel: int,
        slot: int,
        request: Request,
    ) -> dict[str, object]:
        interface, patch, profiles = service.require_dmx_services()
        entry = next(
            (item for item in patch.patch.entries if item.entry_id == entry_id),
            None,
        )
        if entry is None:
            raise HTTPException(status_code=404, detail="Entrée de patch introuvable")
        profile = profiles.get(entry.profile_id)
        available = (
            {
                (item["wheel"], gobo["position"])
                for item in profile_gobo_wheels(profile)
                for gobo in item["slots"]
            }
            if profile is not None
            else set()
        )
        if (wheel, slot) not in available:
            raise HTTPException(status_code=400, detail="Emplacement de gobo invalide")
        content = await request.body()
        if not content or len(content) > 5 * 1024 * 1024:
            raise HTTPException(
                status_code=400,
                detail="L'image doit avoir une taille comprise entre 1 octet et 5 Mo",
            )
        content, extension, media_type = _prepare_gobo_image(content)
        image_root = patch.path.parent / "gobos"
        image_root.mkdir(parents=True, exist_ok=True)
        token = hashlib.sha256(entry.entry_id.encode("utf-8")).hexdigest()[:20]
        filename = f"{token}-{wheel}-{slot}.{extension}"
        temporary = image_root / f"{filename}.tmp"
        temporary.write_bytes(content)
        temporary.replace(image_root / filename)
        key = f"{wheel}:{slot}"
        target_ids = {
            item.entry_id
            for item in patch.patch.entries
            if item.entry_id == entry.entry_id
            or (
                entry.gobo_apply_to_identical
                and item.profile_id == entry.profile_id
                and item.mode == entry.mode
            )
        }
        updated_entries = []
        selected_images: dict[str, str] = {}
        for item in patch.patch.entries:
            if item.entry_id not in target_ids:
                updated_entries.append(item)
                continue
            images = dict(item.gobo_images)
            images[key] = filename
            updated_entries.append(replace(item, gobo_images=images))
            if item.entry_id == entry.entry_id:
                selected_images = images
        updated_patch = replace(
            patch.patch,
            entries=tuple(updated_entries),
        )
        patch.save(updated_patch, interface.config.interface_type)
        return {
            "entry_id": entry.entry_id,
            "wheel": wheel,
            "slot": slot,
            "url": f"/api/dmx/patch/gobos/{entry.entry_id}/{wheel}/{slot}",
            "media_type": media_type,
            "gobo_images": selected_images,
            "updated_entries": len(target_ids),
        }

    @router.get("/dmx/patch/gobos/{entry_id}/{wheel}/{slot}")
    def gobo_image(entry_id: str, wheel: int, slot: int) -> FileResponse:
        _, patch, _ = service.require_dmx_services()
        entry = next(
            (item for item in patch.patch.entries if item.entry_id == entry_id),
            None,
        )
        filename = entry.gobo_images.get(f"{wheel}:{slot}") if entry else None
        image = patch.path.parent / "gobos" / filename if filename else None
        if image is None or not image.is_file():
            raise HTTPException(status_code=404, detail="Image de gobo introuvable")
        return FileResponse(image)

    @router.delete("/dmx/patch/gobos/{entry_id}/{wheel}/{slot}")
    def delete_gobo_image(
        entry_id: str,
        wheel: int,
        slot: int,
    ) -> dict[str, object]:
        interface, patch, _ = service.require_dmx_services()
        entry = next(
            (item for item in patch.patch.entries if item.entry_id == entry_id),
            None,
        )
        if entry is None:
            raise HTTPException(status_code=404, detail="Entrée de patch introuvable")
        key = f"{wheel}:{slot}"
        target_ids = {
            item.entry_id
            for item in patch.patch.entries
            if item.entry_id == entry.entry_id
            or (
                entry.gobo_apply_to_identical
                and item.profile_id == entry.profile_id
                and item.mode == entry.mode
            )
        }
        removed_filenames: set[str] = set()
        updated_entries = []
        selected_images: dict[str, str] = {}
        for item in patch.patch.entries:
            if item.entry_id not in target_ids:
                updated_entries.append(item)
                continue
            images = dict(item.gobo_images)
            filename = images.pop(key, None)
            if filename:
                removed_filenames.add(filename)
            updated_entries.append(replace(item, gobo_images=images))
            if item.entry_id == entry.entry_id:
                selected_images = images
        updated_patch = replace(
            patch.patch,
            entries=tuple(updated_entries),
        )
        patch.save(updated_patch, interface.config.interface_type)
        referenced = {
            filename
            for item in updated_patch.entries
            for filename in item.gobo_images.values()
        }
        for filename in removed_filenames - referenced:
            (patch.path.parent / "gobos" / filename).unlink(missing_ok=True)
        return {
            "deleted": bool(removed_filenames),
            "gobo_images": selected_images,
            "updated_entries": len(target_ids),
        }

    @router.put("/dmx/patch")
    def save_dmx_patch(payload: dict[str, Any]) -> dict[str, object]:
        interface, patch, _ = service.require_dmx_services()
        try:
            profile = patch_from_payload(payload)
            service.disconnect_dmx()
            patch.save(profile, interface.config.interface_type)
        except (KeyError, TypeError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return patch_payload(profile)

    @router.post("/dmx/patch/validate")
    def validate_dmx_patch(payload: dict[str, Any]) -> dict[str, object]:
        interface, patch, _ = service.require_dmx_services()
        try:
            profile = patch_from_payload(payload)
            errors = patch.validate(profile, interface.config.interface_type)
        except (KeyError, TypeError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"valid": not errors, "errors": errors}

    @router.post("/dmx/patch/auto-address")
    def auto_address_dmx_patch(payload: dict[str, Any]) -> dict[str, int]:
        _, patch, _ = service.require_dmx_services()
        try:
            universe = int(payload.get("universe", 0))
            channel_count = int(payload["channel_count"])
            candidate_patch = (
                patch_from_payload(payload["patch"]) if "patch" in payload else None
            )
            address = patch.next_address(universe, channel_count, candidate_patch)
        except (KeyError, TypeError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"universe": universe, "address": address}

    @router.post("/dmx/patch/import/rekordbox")
    def import_rekordbox_patch() -> dict[str, object]:
        _, patch, profiles = service.require_dmx_services()
        # Le moteur conserve le patch et les profils chargés au moment de sa
        # connexion. Il faut donc l'arrêter avant de remplacer les profils
        # Rekordbox, notamment lorsque les données d'une roue de couleurs ont
        # été enrichies.
        service.disconnect_dmx()
        importer = RekordboxLightingImporter(profiles, patch)
        try:
            paths = service.rekordbox_paths()
            result = importer.import_databases(
                Path(str(paths["user_database"])),
                Path(str(paths["fixture_database"])),
                Path(str(paths["macro_database"])),
            )
        except (OSError, TypeError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return _rekordbox_import_payload(result)

    @router.get("/rekordbox/direct-control")
    def rekordbox_direct_control() -> dict[str, Any]:
        try:
            result = service.direct_control_service().load()
            for action in result["actions"]:
                action["active"] = (
                    action["button_num"] in service.direct_control_active
                )
            if service.patch_service is not None:
                display_names = patch_entry_display_names(service.patch_service.patch)
                patch_entries = {
                    entry.entry_id: entry
                    for entry in service.patch_service.patch.entries
                }
                for fixture in result["fixtures"]:
                    entry_id = f"rekordbox-{result['venue_id']}-{fixture['id']}"
                    matching = patch_entries.get(entry_id)
                    if matching is None:
                        fixture["enabled"] = True
                        fixture["visual_fixture_id"] = None
                        fixture["logical_fixture_id"] = None
                        continue
                    fixture.update(
                        {
                            "enabled": matching.enabled,
                            "visual_fixture_id": matching.entry_id,
                            "logical_fixture_id": matching.fixture_id,
                            "logical_fixture_label": matching.fixture_label,
                            "display_name": display_names[matching.entry_id],
                            "mode": matching.mode,
                            "universe": matching.universe + 1,
                            "address": matching.address,
                            "channel_count": matching.channel_count,
                            "channels": [
                                channel
                                for channel in fixture["channels"]
                                if int(channel["number"]) <= matching.channel_count
                            ],
                        }
                    )
            return result
        except (OSError, sqlite3.DatabaseError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post("/rekordbox/direct-control")
    def publish_rekordbox_direct_control(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            direct_controls = service.direct_control_service()
            current = direct_controls.load()
            deactivated_buttons = sorted(service.direct_control_active)
            if service.dmx_output_engine is not None:
                for button in deactivated_buttons:
                    action = next(
                        item
                        for item in current["actions"]
                        if item["button_num"] == button
                    )
                    service.dmx_output_engine.set_direct_control(
                        button, False, action["assignments"]
                    )
            service.direct_control_active.clear()
            return {
                **direct_controls.publish(payload),
                "deactivated_buttons": deactivated_buttons,
            }
        except (
            KeyError,
            OSError,
            sqlite3.DatabaseError,
            TypeError,
            ValueError,
        ) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post("/rekordbox/direct-control/{button}/toggle")
    def toggle_rekordbox_direct_control(
        button: int, request: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if not 1 <= button <= 9:
            raise HTTPException(
                status_code=400,
                detail="Le bouton doit être compris entre 1 et 9",
            )
        try:
            controls = service.direct_control_service().load()
            action = next(
                item for item in controls["actions"] if item["button_num"] == button
            )
            active = (
                bool(request["active"])
                if request is not None and "active" in request
                else button not in service.direct_control_active
            )
            deactivated_buttons: list[int] = []
            if active:
                deactivated_buttons = conflicting_action_buttons(
                    action,
                    controls["actions"],
                    controls["fixtures"],
                    service.direct_control_active,
                )
                for conflicting_button in deactivated_buttons:
                    conflicting_action = next(
                        item
                        for item in controls["actions"]
                        if item["button_num"] == conflicting_button
                    )
                    if service.dmx_output_engine is not None:
                        service.dmx_output_engine.set_direct_control(
                            conflicting_button,
                            False,
                            conflicting_action["assignments"],
                        )
                    service.direct_control_active.discard(conflicting_button)
            if service.dmx_output_engine is not None:
                service.dmx_output_engine.set_direct_control(
                    button, active, action["assignments"]
                )
            if active:
                service.direct_control_active.add(button)
            else:
                service.direct_control_active.discard(button)
            return {
                "button_num": button,
                "active": active,
                "name": action["name"],
                "deactivated_buttons": deactivated_buttons,
            }
        except (OSError, sqlite3.DatabaseError, StopIteration, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.get("/placements", response_model=PlacementProfilePayload)
    def placements() -> dict[str, object]:
        """Retourne le dernier profil actif, déjà migré en version 2."""

        _, patch, profiles = service.require_dmx_services()
        return visual_rig_payload(
            patch.patch,
            profiles,
            service.placement_store,
        )["placements"]

    @router.put("/placements", response_model=PlacementProfilePayload)
    def replace_placements(payload: dict[str, Any]) -> dict[str, object]:
        """Charge un profil complet v1 ou v2 et le persiste en version 2."""

        try:
            profile = profile_from_payload(payload)
            service.placement_store.save(profile)
            _, patch, profiles = service.require_dmx_services()
            synced = visual_rig_payload(
                patch.patch,
                profiles,
                service.placement_store,
            )["placements"]
            service.refresh_dmx_movement_limits()
        except (KeyError, TypeError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return synced

    @router.put("/placements/{fixture_id}", response_model=FixturePlacementPayload)
    def update_placement(
        fixture_id: str, payload: FixturePlacementPayload
    ) -> dict[str, object]:
        """Valide et persiste toutes les orientations d'une fixture."""

        if payload.fixture_id != fixture_id:
            raise HTTPException(status_code=400, detail="fixture_id incohérent")
        try:
            fixture = _placement_from_payload(payload)
            service.placement_store.update(fixture)
            service.refresh_dmx_movement_limits()
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return asdict(fixture)

    @router.post(
        "/placements/{fixture_id}/orient",
        response_model=FixturePlacementPayload,
    )
    def orient_placement(
        fixture_id: str, payload: OrientationTargetPayload
    ) -> dict[str, object]:
        """Calcule côté métier l'orientation neutre vers une cible."""

        fixtures = {
            fixture.fixture_id: fixture
            for fixture in service.placement_store.profile.fixtures
        }
        if fixture_id not in fixtures:
            raise HTTPException(status_code=404, detail="Fixture inconnue")
        fixture = fixtures[fixture_id]
        try:
            orientation = calculate_orientation_towards_target(
                fixture.position,
                Vector3(payload.target.x, payload.target.y, payload.target.z),
            )
            updated = replace(fixture, beam_orientation=orientation)
            service.placement_store.update(updated)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return asdict(updated)

    @router.get("/health")
    def health() -> dict[str, str]:
        """Indique que le backend local est disponible."""

        return {"status": "ok"}

    @router.get("/scenes", response_model=list[SceneReference])
    def scenes() -> list[SceneReference]:
        """Retourne les macros disponibles sous la racine configurée."""

        return service.scenes()

    @router.post("/scenes/groups/rename", response_model=list[SceneReference])
    def rename_scene_group(payload: dict[str, str]) -> list[SceneReference]:
        """Renomme le groupe courant dans l'espace XML sans publier immédiatement."""

        try:
            return service.rename_group(payload["current_name"], payload["next_name"])
        except (KeyError, OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.delete("/scenes/groups/{group_name}", response_model=list[SceneReference])
    def remove_scene_group(group_name: str) -> list[SceneReference]:
        """Supprime le groupe dans l'espace de travail, jamais dans la source."""

        try:
            return service.remove_group(group_name)
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post("/scenes/macros/remove", response_model=list[SceneReference])
    def remove_scene_macro(payload: dict[str, str]) -> list[SceneReference]:
        """Marque une macro comme supprimée jusqu'à la sauvegarde du workspace."""

        try:
            return service.remove_macro(Path(payload["path"]))
        except (KeyError, OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.get("/scenes/groups/colours")
    def scene_group_colours(group_key: str = Query(min_length=1)) -> dict[str, object]:
        """Retourne toutes les couleurs utilisées dans le groupe demandé."""

        try:
            return service.group_colours(group_key)
        except ValueError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.put("/scenes/groups/colours")
    def replace_scene_group_colour(payload: dict[str, Any]) -> dict[str, int]:
        """Applique un remplacement de couleur à la sélection courante."""

        try:
            return service.replace_group_colour(
                str(payload["group_key"]),
                int(payload["old_value"]),
                int(payload["new_value"]),
                [str(path) for path in payload["macro_paths"]],
                [str(fixture) for fixture in payload["fixture_ids"]],
            )
        except (KeyError, OSError, TypeError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.get("/colour-palettes")
    def colour_palettes() -> dict[str, object]:
        return service.colour_palettes()

    @router.put("/colour-palettes")
    def save_colour_palettes(payload: dict[str, Any]) -> dict[str, object]:
        try:
            return service.save_colour_palettes(payload)
        except (OSError, TypeError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post("/scenes/source/save")
    def save_all_xml_files() -> dict[str, object]:
        """Enregistre l'espace de travail dans le dossier XML ouvert."""

        try:
            return service.save_all_xml_files()
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.get("/scenes/source/status")
    def scene_source_status() -> dict[str, bool]:
        """Expose les actions de sauvegarde disponibles pour la source."""

        return service.source_status()

    @router.post("/scenes/source/save-as")
    def save_all_xml_files_as(payload: dict[str, str]) -> dict[str, object]:
        """Enregistre l'espace XML dans le dossier choisi par l'utilisateur."""

        try:
            return service.save_all_xml_files_as(Path(payload["path"]))
        except (KeyError, OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post("/scenes/source/export-rekordbox")
    def export_scenes_to_rekordbox() -> dict[str, object]:
        """Publie les XML du workspace dans la base Rekordbox chargée."""

        try:
            return service.export_to_rekordbox()
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.get("/rekordbox/macro-assignments")
    def rekordbox_macro_assignments() -> dict[str, object]:
        """Retourne la matrice globale utilisée par Macro Mapping."""

        try:
            return service.rekordbox_macro_assignments()
        except (OSError, sqlite3.DatabaseError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post("/rekordbox/macro-assignments")
    def publish_rekordbox_macro_assignments(
        payload: dict[str, Any],
    ) -> dict[str, object]:
        """Sauvegarde et publie les affectations choisies."""

        try:
            return service.publish_rekordbox_macro_assignments(payload)
        except (OSError, sqlite3.DatabaseError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post("/scenes/source", response_model=list[SceneReference])
    def set_scene_source(payload: dict[str, str]) -> list[SceneReference]:
        """Change la source des macros et renvoie immédiatement ses groupes."""

        try:
            path = payload["path"]
            if not path.strip():
                raise ValueError("Le chemin de la source est vide")
            return service.set_source(Path(path))
        except (KeyError, OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post("/scenes/source/database", response_model=list[SceneReference])
    async def upload_scene_database(request: Request) -> list[SceneReference]:
        """Charge un macro.db3 envoyé par un champ fichier HTML."""

        try:
            content = await request.body()
            if not content:
                raise ValueError("Le fichier macro.db3 est vide")
            return service.set_uploaded_database(content)
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post(
        "/scenes/source/rekordbox",
        response_model=list[SceneReference],
    )
    def load_default_rekordbox_database() -> list[SceneReference]:
        """Ouvre directement la base Rekordbox de l'utilisateur courant."""

        database = service._configured_macro_database()
        if database is None or not database.is_file():
            raise HTTPException(
                status_code=404,
                detail="La base macro.db3 Rekordbox est introuvable",
            )
        try:
            return service.set_source(database)
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post("/scenes/source/xml", response_model=list[SceneReference])
    def upload_scene_xml(payload: dict[str, Any]) -> list[SceneReference]:
        """Charge les fichiers du dossier sélectionné dans le navigateur."""

        try:
            files = payload["files"]
            if not isinstance(files, list) or not files:
                raise ValueError("Le dossier ne contient aucun fichier")
            return service.set_uploaded_xml_files(files)
        except (KeyError, OSError, TypeError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post("/scenes/load", response_model=SceneSummary)
    def load_scene(request: LoadSceneRequest) -> SceneSummary:
        """Charge une macro locale dans le moteur de simulation."""

        try:
            return service.load(Path(request.path))
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.get("/scenes/debug")
    def debug_fixtures() -> list[dict[str, object]]:
        """Expose la correspondance entre fixtures 3D et fichiers Rekordbox."""

        if service.adapted_scene is None:
            return []
        patch_labels: dict[str, list[str]] = {}
        patch_instances: dict[str, list[dict[str, str]]] = {}
        if service.patch_service is not None:
            display_names = patch_entry_display_names(service.patch_service.patch)
            for entry in service.patch_service.patch.entries:
                if not entry.enabled:
                    continue
                label = display_names[entry.entry_id]
                patch_labels.setdefault(entry.fixture_id, []).append(label)
                patch_instances.setdefault(entry.fixture_id, []).append(
                    {
                        "instance_id": entry.entry_id,
                        "label": label,
                    }
                )
        return [
            {
                "fixture_id": item.definition.fixture_id,
                "filename": item.source_path.name,
                "patch_label": ", ".join(
                    patch_labels.get(
                        item.definition.fixture_id,
                        [item.definition.fixture_id],
                    )
                ),
                "label": (
                    rekordbox_fixture(item.definition.fixture_id).fixture.label
                    if rekordbox_fixture(item.definition.fixture_id) is not None
                    else item.definition.fixture_id
                ),
                "category": (
                    rekordbox_fixture(item.definition.fixture_id).fixture.category.value
                    if rekordbox_fixture(item.definition.fixture_id) is not None
                    else "EFFECT"
                ),
                "instances": patch_instances.get(
                    item.definition.fixture_id,
                    [
                        {
                            "instance_id": item.definition.fixture_id,
                            "label": item.definition.fixture_id,
                        }
                    ],
                ),
                **_editor_fixture_capabilities(
                    service,
                    item.definition.fixture_id,
                ),
            }
            for item in service.adapted_scene.fixture_scenes
            if item.source_path is not None
        ]

    @router.get("/scenes/debug/{fixture_id}")
    def fixture_xml(fixture_id: str) -> dict[str, str]:
        """Retourne le XML source de la fixture dans la macro active."""

        if service.adapted_scene is None:
            raise HTTPException(status_code=404, detail="Aucune macro chargée")
        fixture = next(
            (
                item
                for item in service.adapted_scene.fixture_scenes
                if item.definition.fixture_id == fixture_id
            ),
            None,
        )
        if fixture is None or fixture.source_path is None:
            raise HTTPException(
                status_code=404,
                detail=f"Aucun XML disponible pour {fixture_id}",
            )
        try:
            xml = fixture.source_path.read_text(encoding="utf-8-sig")
        except OSError as error:
            raise HTTPException(
                status_code=500,
                detail=f"Lecture XML impossible : {error}",
            ) from error
        return {
            "fixture_id": fixture_id,
            "filename": fixture.source_path.name,
            "xml": xml,
        }

    @router.get("/scenes/editor/{fixture_id}", response_model=MacroEditorDocument)
    def macro_editor_document(fixture_id: str) -> MacroEditorDocument:
        """Retourne les pistes XML transposées sans conversion en flottants."""

        try:
            return service.editor_document(fixture_id)
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.get("/scenes/composition/groups", response_model=tuple[FixtureGroup, ...])
    def macro_editor_groups() -> tuple[FixtureGroup, ...]:
        """Retourne les seize groupes de fixtures de la macro active."""

        try:
            return service.editor_groups()
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.put("/scenes/composition/groups", response_model=tuple[FixtureGroup, ...])
    def save_macro_editor_groups(
        groups: tuple[FixtureGroup, ...],
    ) -> tuple[FixtureGroup, ...]:
        """Sauvegarde immédiatement les seize groupes de fixtures."""

        try:
            return service.save_editor_groups(groups)
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.put("/scenes/editor/{fixture_id}", response_model=MacroEditorDocument)
    def update_macro_editor_document(
        fixture_id: str, document: MacroEditorDocument
    ) -> MacroEditorDocument:
        """Valide et persiste une révision complète du document éditable."""

        try:
            return service.update_editor_document(fixture_id, document)
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post(
        "/scenes/editor-tools/movement-preset",
        response_model=MovementBlockPayload,
    )
    def compile_movement_preset(
        request: MovementPresetRequest,
    ) -> MovementBlockPayload:
        """Compile un preset, notamment sinusoïdal, au format Rekordbox."""

        return convert_movement_preset(request)

    @router.get("/scenes/current", response_model=SceneSummary)
    def current_scene() -> SceneSummary:
        """Retourne les informations de la scène actuellement chargée."""

        try:
            engine = service.require_engine()
        except ValueError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        assert service.adapted_scene is not None
        return SceneSummary(
            path=str(service.adapted_scene.source_path),
            duration_beats=engine.duration_beats,
            fixture_count=len(service.adapted_scene.fixtures),
        )

    @router.get("/scenes/frame", response_model=SceneFrame)
    def frame(
        time: float = Query(ge=0.0), bpm: float = Query(default=128.0, gt=0.0)
    ) -> SceneFrame:
        """Évalue la scène chargée à un instant donné en beats."""

        try:
            scene_frame = service.require_engine().evaluate(time, bpm)
            service.submit_dmx_frame(scene_frame)
            return scene_frame
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @router.post("/playback/play", response_model=PlaybackState)
    def play(
        speed: float = Query(default=1.0, gt=0.0), loop: bool = Query(default=False)
    ) -> PlaybackState:
        """Démarre le transport local."""

        try:
            return service.require_engine().play(speed=speed, loop=loop)
        except ValueError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.post("/playback/pause", response_model=PlaybackState)
    def pause() -> PlaybackState:
        """Met le transport local en pause."""

        try:
            return service.require_engine().pause()
        except ValueError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.post("/playback/stop", response_model=PlaybackState)
    def stop() -> PlaybackState:
        """Arrête le transport et revient au début."""

        try:
            return service.require_engine().stop()
        except ValueError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    @router.post("/playback/seek", response_model=PlaybackState)
    def seek(time: float = Query(ge=0.0)) -> PlaybackState:
        """Déplace le transport à une position en beats."""

        try:
            return service.require_engine().seek(time)
        except ValueError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error

    return router


def _placement_from_payload(payload: FixturePlacementPayload) -> FixturePlacement:
    return FixturePlacement(
        fixture_id=payload.fixture_id,
        position=Vector3(**payload.position.model_dump()),
        mounting_rotation=Vector3(**payload.mounting_rotation.model_dump()),
        mounting_rotation_order=payload.mounting_rotation_order.upper(),
        beam_orientation=Vector3(**payload.beam_orientation.model_dump()),
        beam_angle=payload.beam_angle,
        beam_length=payload.beam_length,
        beam_density=payload.beam_density,
        prism_intensity=payload.prism_intensity,
        prism_ray_step=payload.prism_ray_step,
        strobe_intensity=payload.strobe_intensity,
        pan_center=payload.pan_center,
        pan_max=payload.pan_max,
        tilt_center=payload.tilt_center,
        tilt_max=payload.tilt_max,
        pan_limit_min=payload.pan_limit_min,
        pan_limit_max=payload.pan_limit_max,
        tilt_limit_min=payload.tilt_limit_min,
        tilt_limit_max=payload.tilt_limit_max,
        ray_count=payload.ray_count,
        ray_thickness=payload.ray_thickness,
        rotation_speed=payload.rotation_speed,
        hidden=payload.hidden,
        pan_offset=payload.pan_offset,
        tilt_offset=payload.tilt_offset,
        invert_pan=payload.invert_pan,
        invert_tilt=payload.invert_tilt,
    )


def _profile_payload(profile: FixtureProfile) -> dict[str, object]:
    """Sérialise la vue normalisée sans exposer son source complet."""

    return {
        "profile_id": profile.profile_id,
        "manufacturer": profile.manufacturer,
        "model": profile.model,
        "categories": profile.categories,
        "modes": [asdict(mode) for mode in profile.modes],
        "source_file": profile.source_file,
        "warnings": profile.warnings,
        "gobo_wheels": profile_gobo_wheels(profile),
    }


def _gobo_image_format(content: bytes) -> tuple[str, str]:
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "webp", "image/webp"
    if content.lstrip().startswith(b"<"):
        return "svg", "image/svg+xml"
    raise HTTPException(
        status_code=400,
        detail="Formats de gobo acceptés : SVG, PNG, JPEG ou WebP",
    )


def _gobo_image_url(
    support_root: Path,
    entry_id: str,
    key: str,
    filename: str,
) -> str:
    image = support_root / "gobos" / filename
    revision = image.stat().st_mtime_ns if image.is_file() else 0
    return f"/api/dmx/patch/gobos/{entry_id}/{key.replace(':', '/')}" f"?v={revision}"


def _prepare_gobo_image(content: bytes) -> tuple[bytes, str, str]:
    extension, media_type = _gobo_image_format(content)
    if extension != "svg":
        return content, extension, media_type
    return _sanitize_gobo_svg(content), extension, media_type


def _sanitize_gobo_svg(content: bytes) -> bytes:
    allowed_elements = {
        "svg",
        "g",
        "defs",
        "clipPath",
        "mask",
        "use",
        "path",
        "circle",
        "ellipse",
        "rect",
        "line",
        "polyline",
        "polygon",
    }
    allowed_attributes = {
        "viewBox",
        "width",
        "height",
        "x",
        "y",
        "x1",
        "y1",
        "x2",
        "y2",
        "cx",
        "cy",
        "r",
        "rx",
        "ry",
        "d",
        "points",
        "fill",
        "fill-rule",
        "stroke",
        "stroke-width",
        "stroke-linecap",
        "stroke-linejoin",
        "transform",
        "opacity",
        "id",
        "href",
        "clip-path",
        "mask",
        "style",
    }
    allowed_style_properties = {
        "fill",
        "fill-opacity",
        "fill-rule",
        "stroke",
        "stroke-opacity",
        "stroke-width",
        "stroke-linecap",
        "stroke-linejoin",
        "opacity",
        "paint-order",
    }
    try:
        root = ET.fromstring(content)
    except ET.ParseError as error:
        raise HTTPException(status_code=400, detail="Fichier SVG invalide") from error
    if root.tag.rsplit("}", 1)[-1] != "svg":
        raise HTTPException(
            status_code=400,
            detail="La racine du fichier doit être SVG",
        )
    elements = list(root.iter())
    if len(elements) > 2000:
        raise HTTPException(status_code=400, detail="Le fichier SVG est trop complexe")
    for element in elements:
        tag = element.tag.rsplit("}", 1)[-1]
        if tag not in allowed_elements:
            raise HTTPException(
                status_code=400,
                detail=f"Élément SVG non autorisé : {tag}",
            )
        cleaned: dict[str, str] = {}
        for raw_name, value in element.attrib.items():
            name = raw_name.rsplit("}", 1)[-1]
            if name not in allowed_attributes or name.lower().startswith("on"):
                continue
            if name == "style":
                declarations = []
                for declaration in value.split(";"):
                    property_name, separator, property_value = declaration.partition(
                        ":"
                    )
                    property_name = property_name.strip().lower()
                    property_value = property_value.strip()
                    if (
                        separator
                        and property_name in allowed_style_properties
                        and _safe_svg_style_value(property_value)
                    ):
                        declarations.append(f"{property_name}:{property_value}")
                if declarations:
                    cleaned["style"] = ";".join(declarations)
                continue
            normalised = value.strip().lower()
            if "javascript:" in normalised or "data:" in normalised:
                continue
            if name == "href" and not value.strip().startswith("#"):
                continue
            if "url(" in normalised and "url(#" not in normalised:
                continue
            cleaned[name] = value
        element.attrib.clear()
        element.attrib.update(cleaned)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _safe_svg_style_value(value: str) -> bool:
    normalised = value.lower()
    return not any(
        forbidden in normalised
        for forbidden in ("javascript:", "data:", "http:", "https:", "url(")
    )


def _rekordbox_import_payload(result: RekordboxImportResult) -> dict[str, object]:
    return {
        "venue_id": result.venue_id,
        "venue_name": result.venue_name,
        "fixture_count": result.fixture_count,
        "profile_count": result.profile_count,
        "universe_count": result.universe_count,
        "unsupported_fixture_ids": result.unsupported_fixture_ids,
        "patch": {
            **patch_payload(result.patch),
        },
    }


def create_websocket_router(service: SimulatorService) -> APIRouter:
    """Construit la diffusion temps réel sans modifier les contrats HTTP."""

    router = APIRouter()

    @router.websocket("/ws/playback")
    async def playback_stream(websocket: WebSocket) -> None:
        """Diffuse des ``SceneFrame`` JSON à la fréquence demandée par le client.

        Les commandes de transport restent volontairement les endpoints HTTP du
        jalon A. Ce socket n'est qu'un canal d'observation de l'état courant.
        """

        await websocket.accept()
        try:
            engine = service.require_engine()
        except ValueError as error:
            await websocket.send_json({"detail": str(error)})
            await websocket.close(code=1008)
            return

        bpm = _bounded_float(websocket.query_params.get("bpm"), 128.0, 1.0, 400.0)
        fps = _bounded_float(websocket.query_params.get("fps"), 30.0, 1.0, 60.0)
        previous_time = monotonic()
        try:
            while True:
                # Une sauvegarde depuis l'éditeur recharge le moteur. Le flux doit
                # suivre cette nouvelle instance au lieu de conserver l'ancienne.
                engine = service.require_engine()
                current_time = monotonic()
                engine.advance(current_time - previous_time, bpm)
                previous_time = current_time
                frame = engine.evaluate(
                    engine.state.position_beats,
                    bpm,
                    movement_time_beats=engine.movement_position_beats,
                )
                service.submit_dmx_frame(frame)
                await websocket.send_json(frame.model_dump(mode="json"))
                await asyncio.sleep(1 / fps)
        except WebSocketDisconnect:
            return

    @router.websocket("/ws/remote")
    async def remote_stream(websocket: WebSocket) -> None:
        """Diffuse la dernière frame calculée sans avancer un second lecteur."""

        await websocket.accept()
        if not service.preferences().remote_display_enabled:
            await websocket.send_json({"detail": "Remote display is disabled"})
            await websocket.close(code=1008)
            return
        fps = _bounded_float(websocket.query_params.get("fps"), 30.0, 1.0, 60.0)
        try:
            while True:
                frame = service.latest_frame
                if frame is not None:
                    await websocket.send_json(
                        {
                            "frame": frame.model_dump(mode="json"),
                            "scene_path": (
                                str(service.adapted_scene.source_path)
                                if service.adapted_scene is not None
                                else None
                            ),
                            "direct_control_active": sorted(
                                service.direct_control_active
                            ),
                        }
                    )
                await asyncio.sleep(1 / fps)
        except WebSocketDisconnect:
            return

    return router


def _bounded_float(
    raw_value: str | None, default: float, minimum: float, maximum: float
) -> float:
    """Lit une option WebSocket numérique sans rendre le flux fragile."""

    try:
        value = float(raw_value) if raw_value is not None else default
    except ValueError:
        return default
    return min(max(value, minimum), maximum)
