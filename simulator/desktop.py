"""Point d'entrée de l'application de bureau autonome."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import uvicorn
import webview

from simulator.backend.app import create_app
from simulator.backend.runtime_paths import (
    ApplicationDataPaths,
    user_support_directory,
)
from simulator.backend.storage import configured_data_directory

APP_NAME = "Light Assist RKBX"
MACRO_PATH_ENVIRONMENT_VARIABLE = "RBLG_MACRO_PATH"


class DesktopApi:
    """Pont minimal donnant au frontend accès aux dialogues natifs."""

    def __init__(self) -> None:
        self.address = ""
        self.detached_3d_window = None
        self._detached_3d_open = False

    def choose_macro_source(self, source_type: str) -> str | None:
        window = webview.windows[0]
        if source_type == "directory":
            result = window.create_file_dialog(webview.FOLDER_DIALOG)
        elif source_type == "database":
            result = window.create_file_dialog(
                webview.OPEN_DIALOG,
                file_types=("Base Rekordbox (*.db3)",),
                allow_multiple=False,
            )
        else:
            raise ValueError("Type de source inconnu")
        if not result:
            return None
        return str(result[0] if isinstance(result, (list, tuple)) else result)

    def choose_save_directory(self) -> str | None:
        """Choisit le dossier recevant une copie de l'espace XML."""

        result = webview.windows[0].create_file_dialog(webview.FOLDER_DIALOG)
        if not result:
            return None
        return str(result[0] if isinstance(result, (list, tuple)) else result)

    def open_directory(self, path: str) -> None:
        directory = Path(path).expanduser()
        if not directory.is_dir():
            raise ValueError("Répertoire introuvable")
        if sys.platform == "win32":
            os.startfile(directory)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(directory)])
        else:
            subprocess.Popen(["xdg-open", str(directory)])

    def quit_application(self) -> None:
        """Ferme la fenêtre principale à la demande du menu."""

        webview.windows[0].destroy()

    def open_detached_3d(self) -> bool:
        """Ouvre la vue 3D dans une vraie fenêtre native pywebview.

        WKWebView ne crée volontairement aucune fenêtre pour ``window.open``.
        Le pont natif est donc indispensable dans le bundle macOS.
        """

        if self._detached_3d_open:
            return True
        if not self.address:
            return False
        window = webview.create_window(
            "3D view",
            f"{self.address}/?detached3d=1",
            js_api=self,
            width=1100,
            height=750,
            min_size=(640, 420),
            background_color="#101725",
        )
        self.detached_3d_window = window
        self._detached_3d_open = True

        def closed() -> None:
            self._detached_3d_open = False
            self.detached_3d_window = None

        window.events.closed += closed
        return True

    def close_detached_3d(self) -> None:
        window = self.detached_3d_window
        if window is not None and self._detached_3d_open:
            window.destroy()

    def detached_3d_is_open(self) -> bool:
        return self._detached_3d_open


def main() -> None:
    """Démarre FastAPI puis ouvre son interface dans une fenêtre native."""

    resources = _resource_root()
    scene_root = _scene_root(resources)
    support_directory = _support_directory()
    location_path = support_directory / "storage-location.json"
    data_directory = configured_data_directory(location_path)
    _migrate_legacy_data(resources, support_directory, data_directory)
    port = _available_port()
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(
                scene_root=scene_root,
                data_root=data_directory,
                storage_location_path=location_path,
            ),
            host="0.0.0.0",
            port=port,
            log_level="warning",
            access_log=False,
        )
    )
    server.install_signal_handlers = lambda: None
    server_thread = threading.Thread(
        target=server.run,
        name="light-assist-rkbx-backend",
        daemon=True,
    )
    server_thread.start()
    address = f"http://127.0.0.1:{port}"
    _wait_until_ready(address, server_thread)

    desktop_api = DesktopApi()
    desktop_api.address = address
    webview.create_window(
        APP_NAME,
        address,
        js_api=desktop_api,
        width=1440,
        height=900,
        min_size=(1050, 680),
        background_color="#101725",
    )
    try:
        webview.start(gui=_webview_backend(), debug=False)
    finally:
        server.should_exit = True
        server_thread.join(timeout=3)


def _resource_root() -> Path:
    bundled_root = getattr(sys, "_MEIPASS", None)
    if bundled_root is not None:
        return Path(bundled_root)
    return Path(__file__).resolve().parents[1]


def _scene_root(resources: Path) -> Path:
    configured = os.environ.get(MACRO_PATH_ENVIRONMENT_VARIABLE)
    if configured:
        candidate = Path(configured).expanduser()
        if candidate.is_dir():
            return candidate
    return resources / "data"


def _placement_path(resources: Path) -> Path:
    support = _support_directory()
    support.mkdir(parents=True, exist_ok=True)
    destination = support / "placement.json"
    bundled_profile = resources / "data" / ".simulator-placement.json"
    if not destination.exists() and bundled_profile.is_file():
        shutil.copy2(bundled_profile, destination)
    return destination


def _preferences_path() -> Path:
    return _support_directory() / "preferences.json"


def _support_directory() -> Path:
    support = user_support_directory()
    support.mkdir(parents=True, exist_ok=True)
    return support


def _migrate_legacy_data(resources: Path, support: Path, data_root: Path) -> None:
    """Copie une seule fois les réglages antérieurs vers la nouvelle racine."""

    paths = ApplicationDataPaths(data_root)
    paths.initialise()
    files = {
        support / "placement.json": paths.config / "placement.json",
        support / "preferences.json": paths.config / "preferences.json",
        support / "dmx-interface.json": paths.config / "dmx" / "interface.json",
        support / "dmx-patch.json": paths.config / "dmx" / "patch.json",
        support / ".simulator-colour-palettes.json": (
            paths.config / "colour-palettes.json"
        ),
        resources / "data" / ".simulator-placement.json": paths.config / "placement.json",
    }
    for source, destination in files.items():
        if destination.exists() or not source.is_file():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(destination.suffix + ".tmp")
        shutil.copy2(source, temporary)
        temporary.replace(destination)
    legacy_profiles = support / "fixtures"
    destination_profiles = paths.config / "assets" / "fixtures"
    if legacy_profiles.is_dir():
        shutil.copytree(legacy_profiles, destination_profiles, dirs_exist_ok=True)


def _webview_backend() -> str:
    """Sélectionne le moteur natif disponible sur la plateforme courante."""

    return "edgechromium" if sys.platform == "win32" else "cocoa"


def _available_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _wait_until_ready(address: str, server_thread: threading.Thread) -> None:
    deadline = time.monotonic() + 15
    health_url = f"{address}/api/health"
    while time.monotonic() < deadline:
        if not server_thread.is_alive():
            raise RuntimeError("Le backend s'est arrêté pendant son démarrage")
        try:
            with urlopen(health_url, timeout=0.5) as response:
                if response.status == 200:
                    return
        except (OSError, URLError):
            time.sleep(0.1)
    raise RuntimeError("Le backend n'a pas démarré dans le délai prévu")


if __name__ == "__main__":
    main()
