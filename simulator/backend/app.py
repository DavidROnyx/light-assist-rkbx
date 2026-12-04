"""Fabrique FastAPI du simulateur local."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from simulator.backend.api import (
    SimulatorService,
    create_router,
    create_websocket_router,
)
from simulator.backend.dmx.interface import DmxInterfaceStore
from simulator.backend.dmx.patch import PatchService
from simulator.backend.dmx.profiles import FixtureProfileRepository
from simulator.backend.placement import PlacementProfileStore
from simulator.backend.runtime_paths import ApplicationDataPaths
from simulator.backend.scene_adapter import SceneAdapter
from simulator.backend.storage import ApplicationStorageManager
from simulator.version import APP_VERSION


def create_app(
    scene_root: Path = Path("data"),
    initial_macro: Path | None = None,
    placement_path: Path | None = None,
    preferences_path: Path | None = None,
    dmx_interface_path: Path | None = None,
    dmx_patch_path: Path | None = None,
    fixture_profiles_path: Path | None = None,
    rekordbox_lighting_path: Path | None = None,
    data_root: Path | None = None,
    storage_location_path: Path | None = None,
) -> FastAPI:
    """Construit l'application locale avec une macro facultativement préchargée."""

    effective_root, detected_macro = _resolve_scene_root(scene_root)
    data_paths = ApplicationDataPaths(data_root) if data_root is not None else None
    if data_paths is not None:
        data_paths.initialise()
    placement_file = (
        placement_path
        or (data_paths.config / "placement.json" if data_paths else None)
        or effective_root / ".simulator-placement.json"
    )
    patch_file = (
        dmx_patch_path
        or (data_paths.config / "dmx" / "patch.json" if data_paths else None)
        or effective_root / ".simulator-dmx-patch.json"
    )
    fixture_profiles_root = (
        fixture_profiles_path
        or (data_paths.config / "assets" / "fixtures" if data_paths else None)
        or effective_root / ".simulator-fixtures"
    )
    if data_paths is not None:
        _install_default_configuration(
            placement_file=placement_file,
            patch_file=patch_file,
            fixture_profiles_root=fixture_profiles_root,
            preferences_file=(
                preferences_path or data_paths.config / "preferences.json"
            ),
        )
    profiles = FixtureProfileRepository(
        fixture_profiles_root
    )
    service = SimulatorService(
        scene_root=effective_root,
        adapter=SceneAdapter(),
        placement_store=PlacementProfileStore(placement_file),
        preferences_path=(
            preferences_path
            or (data_paths.config / "preferences.json" if data_paths else None)
            or effective_root / ".simulator-preferences.json"
        ),
        colour_palettes_path=(
            data_paths.config / "colour-palettes.json" if data_paths else None
        ),
        dmx_interface_store=DmxInterfaceStore(
            dmx_interface_path
            or (data_paths.config / "dmx" / "interface.json" if data_paths else None)
            or effective_root / ".simulator-dmx-interface.json"
        ),
        patch_service=PatchService(
            patch_file,
            profiles,
        ),
        fixture_profiles=profiles,
        rekordbox_lighting_path=rekordbox_lighting_path,
    )
    macro_to_load = initial_macro or detected_macro
    if macro_to_load is not None:
        service.load(macro_to_load)
    app = FastAPI(title="Light Assist RKBX", version=APP_VERSION)

    @app.middleware("http")
    async def disable_frontend_source_cache(request: Request, call_next):
        response = await call_next(request)
        if (
            request.url.path == "/"
            or request.url.path == "/remote"
            or request.url.path == "/remote.html"
            or request.url.path == "/3d-view"
            or request.url.path.startswith("/src/")
            or request.url.path == "/api/about"
        ):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.include_router(create_router(service))
    app.include_router(create_websocket_router(service))
    storage_manager = (
        ApplicationStorageManager(data_paths.root, storage_location_path)
        if data_paths is not None and storage_location_path is not None
        else None
    )

    @app.get("/api/storage")
    def storage_status() -> dict[str, object]:
        if storage_manager is None:
            raise HTTPException(status_code=404, detail="Stockage configurable indisponible")
        return storage_manager.status()

    @app.post("/api/storage/migrate")
    async def migrate_storage(request: Request) -> dict[str, object]:
        if storage_manager is None:
            raise HTTPException(status_code=404, detail="Stockage configurable indisponible")
        payload = await request.json()
        destination = str(payload.get("path", "")).strip()
        if not destination:
            raise HTTPException(status_code=400, detail="Le répertoire de destination est requis")
        try:
            return storage_manager.migrate(Path(destination))
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
    service.configure_osc()
    app.router.add_event_handler("shutdown", service.disconnect_dmx)
    app.router.add_event_handler("shutdown", service.osc_receiver.stop)
    frontend_dir = Path(__file__).resolve().parents[1] / "frontend"
    project_images_dir = Path(__file__).resolve().parents[2] / "images"
    packaged_images_dir = Path(__file__).resolve().parents[1] / "assets" / "images"
    images_dir = (
        project_images_dir if project_images_dir.is_dir() else packaged_images_dir
    )
    models_3d_dir = Path(__file__).resolve().parents[2] / "3D models"

    @app.get("/remote", include_in_schema=False)
    def remote_display() -> FileResponse:
        return FileResponse(frontend_dir / "remote.html")

    @app.get("/3d-view", include_in_schema=False)
    def detached_3d_view() -> FileResponse:
        return FileResponse(frontend_dir / "detached-3d.html")

    app.mount("/images", StaticFiles(directory=images_dir), name="images")
    app.mount("/3d-models", StaticFiles(directory=models_3d_dir), name="3d-models")
    app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
    return app


def _install_default_configuration(
    *,
    placement_file: Path,
    patch_file: Path,
    fixture_profiles_root: Path,
    preferences_file: Path,
) -> None:
    """Installe les réglages fournis uniquement lors de la première ouverture."""

    defaults = Path(__file__).resolve().parents[1] / "assets" / "defaults"
    if not defaults.is_dir():
        return
    for source, destination in (
        (defaults / "placement.json", placement_file),
        (defaults / "dmx-patch.json", patch_file),
        (defaults / "preferences.json", preferences_file),
    ):
        if source.is_file() and not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    _replace_known_incorrect_stage_default(defaults / "placement.json", placement_file)
    _copy_missing_tree(defaults / "fixtures", fixture_profiles_root)
    _copy_missing_tree(defaults / "gobos", patch_file.parent / "gobos")


def _replace_known_incorrect_stage_default(source: Path, destination: Path) -> None:
    """Corrige uniquement le profil livré avant l'audit, jamais un profil modifié."""

    incorrect_default_sha256 = (
        "0a7ec48098c024e67664034ee1d3c67dbb105f1d106b084f04319f8732011a11"
    )
    if not source.is_file() or not destination.is_file():
        return
    current_digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    if current_digest != incorrect_default_sha256:
        return
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    shutil.copy2(source, temporary)
    temporary.replace(destination)


def _copy_missing_tree(source_root: Path, destination_root: Path) -> None:
    if not source_root.is_dir():
        return
    for source in source_root.rglob("*"):
        if not source.is_file():
            continue
        destination = destination_root / source.relative_to(source_root)
        if destination.exists():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def _resolve_scene_root(configured_path: Path) -> tuple[Path, Path | None]:
    """Accepte une bibliothèque ou directement un répertoire de macro."""

    if not configured_path.is_dir():
        return configured_path, None
    has_direct_files = any(
        path.is_file() and not path.name.startswith(".")
        for path in configured_path.iterdir()
    )
    has_direct_directories = any(
        path.is_dir() and not path.name.startswith(".")
        for path in configured_path.iterdir()
    )
    if has_direct_files and not has_direct_directories:
        return configured_path.parent, configured_path
    return configured_path, None


app = create_app()
