"""Fabrique FastAPI du simulateur local."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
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
from simulator.backend.scene_adapter import SceneAdapter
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
) -> FastAPI:
    """Construit l'application locale avec une macro facultativement préchargée."""

    effective_root, detected_macro = _resolve_scene_root(scene_root)
    profiles = FixtureProfileRepository(
        fixture_profiles_path or effective_root / ".simulator-fixtures"
    )
    service = SimulatorService(
        scene_root=effective_root,
        adapter=SceneAdapter(),
        placement_store=PlacementProfileStore(
            placement_path or effective_root / ".simulator-placement.json"
        ),
        preferences_path=(
            preferences_path or effective_root / ".simulator-preferences.json"
        ),
        dmx_interface_store=DmxInterfaceStore(
            dmx_interface_path or effective_root / ".simulator-dmx-interface.json"
        ),
        patch_service=PatchService(
            dmx_patch_path or effective_root / ".simulator-dmx-patch.json",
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
        if request.url.path == "/" or request.url.path.startswith("/src/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.include_router(create_router(service))
    app.include_router(create_websocket_router(service))
    app.router.add_event_handler("shutdown", service.disconnect_dmx)
    frontend_dir = Path(__file__).resolve().parents[1] / "frontend"
    project_images_dir = Path(__file__).resolve().parents[2] / "images"
    packaged_images_dir = Path(__file__).resolve().parents[1] / "assets" / "images"
    images_dir = (
        project_images_dir if project_images_dir.is_dir() else packaged_images_dir
    )
    app.mount("/images", StaticFiles(directory=images_dir), name="images")
    app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
    return app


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
