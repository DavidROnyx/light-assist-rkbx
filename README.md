# Light Assist RKBX

Light Assist RKBX is a standalone 3D and DMX simulator for lighting scenes created
for RB-compatible lighting workflows. It contains neither the Composer nor the
automatic lighting generator from the original application.

## Features

- 3D visualisation of XML lighting scenes
- complete stage environment with desk, DJ deck, and turntables
- animated camera and detachable 3D view
- scene and macro playback
- current fixture placement, movement-test, and macro editing tools
- DMX output through Art-Net, Enttec DMX USB Pro, or Open DMX USB
- fixture patching and direct-control tools
- bundled first-run DMX patch and stage configuration from Lighting Assistant
- OSC monitoring and optional remote display
- local web interface; no cloud service is required

## Requirements

- Python 3.12 or newer
- a modern browser with WebGL support

## Install and run

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/light-assist-rkbx run /path/to/your/lighting/library
```

The interface opens at <http://127.0.0.1:8000>. Use `--no-open` to prevent the
browser from opening automatically.

## Native applications

The native build embeds the web interface, images, the `Gobos` directory, and
the models from `3D models/` used by the desk and DJ deck.

On first launch, the bundled patch, fixture profiles, Gobos, and stage layout
are copied into the writable application data directory. Existing user
configuration is always preserved.
Build outputs are written to `dist/` and are intentionally excluded from Git.

On macOS:

```bash
./build_macos_app.sh
```

This creates `dist/Light Assist RKBX.app` with Nuitka and applies an ad-hoc
signature suitable for local execution.

On Windows, from PowerShell:

```powershell
.\build_windows.ps1
```

This creates `dist\Light Assist RKBX.exe` with PyInstaller. Pass
`-CleanEnvironment` to recreate the dedicated build environment.

The GitHub Actions workflow can also build both platforms manually or whenever
a version tag matching `v*` is pushed. Its outputs are downloadable workflow
artifacts; tagged builds are additionally attached to the GitHub release.

For development:

```bash
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/pytest
```

## Project scope

The small `src/rblg` package is limited to XML parsing, serialisation, and
database interoperability required by the simulator. It does not contain scene,
palette, movement, brightness, or library generation code.

The application is an independent community project and is not affiliated with
or endorsed by AlphaTheta Corporation. Rekordbox is a trademark of its
respective owner.

## License

Copyright (C) 2026 Light Assist RKBX contributors.

Licensed under the GNU General Public License version 3 only. See [LICENSE](LICENSE).

