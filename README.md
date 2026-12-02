# Light Assist RKBX

Light Assist RKBX is a standalone 3D and DMX simulator for lighting scenes created
for RB-compatible lighting workflows. It contains neither the Composer nor the
automatic lighting generator from the original application.

## Features

- 3D visualisation of XML lighting scenes
- scene and macro playback
- fixture placement and visual rig editing
- DMX output through Art-Net, Enttec DMX USB Pro, or Open DMX USB
- fixture patching and direct-control tools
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

