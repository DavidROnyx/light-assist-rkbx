# Simulator review — version 0.8.0

The simulator was audited against source commit `54e62587`, which published
version 0.8.0 of Lighting Assistant for Rekordbox.

## Audited surface

- stage, desk, DJ deck, turntables, fixtures, gobos, beams, and camera animation;
- 2D/3D placement, grid interaction, fixture orientation, and movement testing;
- scene and macro playback, OSC transport, DMX monitor, and dimmers;
- macro editing, fixture grouping, direct control, and colour adjustment;
- setup, patching, fixture profiles, remote display, and detached 3D view;
- native resource bundling, first-run configuration, and application-data paths;
- HTTP routes, preferences, desktop launcher, and macOS/Windows builds.

The shared simulator modules in the native application were compared directly
with the reference bundle. Beam, fixture, scene, movement, and placement modules
are preserved byte for byte.

## Runtime alignment

- the bundled stage contains 33 objects and an 18-entry DMX patch;
- fixture profiles and seven custom gobos are installed on first launch;
- PAN/TILT limits and fixture positions match the reference stage profile;
- existing customised profiles are preserved;
- the previously distributed default profile is upgraded automatically after a
  backup when its exact checksum is recognised.

Automated regression checks cover the simulator controls, native defaults,
resource installation, API contracts, and persistent configuration.
