# Simulator parity review — Lighting Assistant for Rekordbox 0.8.0

This repository was audited against source commit `54e62587`, the commit that
published version 0.8.0 of the original application. The intended product
boundary is deliberately narrow: preserve the complete simulator and remove
the Composer feature family.

## Audited surface

- stage, desk, DJ deck, turntables, fixtures, gobos, beams, and camera animation;
- 2D/3D placement, grid snapping, fixture orientation, and movement testing;
- scene and macro playback, OSC transport, DMX monitor, and dimmers;
- macro editing, fixture grouping, direct control, and colour adjustment;
- setup, patching, fixture profiles, remote display, and detached 3D view;
- native resource bundling, first-run configuration, and application-data paths;
- HTTP routes, preferences, desktop launcher, and macOS/Windows builds.

The specialised simulator modules were compared file-by-file. Integration
files were then reviewed by behaviour because those are also where Composer
was connected to the original application.

## Corrections made during the review

- restored OSC playback/phrase synchronisation and its setup visibility;
- restored remote-display state handling and local-render suspension;
- restored camera-animation refresh at 60 fps and visual-frame refreshes;
- restored persisted Rekordbox paths and the 0.8.0 movement tilt range;
- restored the DMX dimmer/monitor visibility preferences;
- made Add/Remove DJ Stand update the stage and controls correctly;
- aligned Detach 3D, Scene Setup, and DMX Dimmer in one action stack;
- corrected 2D snapping so the dragged fixture itself lands on grid lines;
- retained the bundled 18-entry patch, 33-object stage, fixture profiles, and
  seven gobos without overwriting an existing user configuration.

Automated regression checks cover these integration points and the absence of
Composer routes and frontend modules.

## Intentional differences from 0.8.0

- Composer, Composer 2, composition generation, and their UI/API modules are absent.
- The standalone product name is **Light Assist RKBX**.
- The detached 3D view uses a simulator-generic endpoint and window name.
- Native builds include the simulator resources and standalone defaults.
- The project is distributed independently under GPL-3.0-only.

No other simulator feature is intentionally removed.
