"""Point d'entrée de l'application de bureau autonome."""

from __future__ import annotations

import os
import shutil
import socket
import sys
import threading
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import uvicorn
import webview

from simulator.backend.app import create_app

APP_NAME = "Light Assist RKBX"
APP_SUPPORT_DIRECTORY = "LightAssistRKBX"
MACRO_PATH_ENVIRONMENT_VARIABLE = "RBLG_MACRO_PATH"


class DesktopApi:
    """Pont minimal donnant au frontend accès aux dialogues natifs."""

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

    def quit_application(self) -> None:
        """Ferme la fenêtre principale à la demande du menu."""

        webview.windows[0].destroy()


def main() -> None:
    """Démarre FastAPI puis ouvre son interface dans une fenêtre native."""

    resources = _resource_root()
    scene_root = _scene_root(resources)
    placement_path = _placement_path(resources)
    preferences_path = _preferences_path()
    support_directory = _support_directory()
    port = _available_port()
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(
                scene_root=scene_root,
                placement_path=placement_path,
                preferences_path=preferences_path,
                dmx_interface_path=support_directory / "dmx-interface.json",
                dmx_patch_path=support_directory / "dmx-patch.json",
                fixture_profiles_path=support_directory / "fixtures",
            ),
            host="127.0.0.1",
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

    webview.create_window(
        APP_NAME,
        address,
        js_api=DesktopApi(),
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
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        base = (
            Path(local_app_data)
            if local_app_data
            else Path.home() / "AppData" / "Local"
        )
    else:
        base = Path.home() / "Library" / "Application Support"
    support = base / APP_SUPPORT_DIRECTORY
    support.mkdir(parents=True, exist_ok=True)
    return support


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
