"""Tests du mapping déterministe des frames vers DMX512."""

from __future__ import annotations

from pathlib import Path

from simulator.backend.dmx.mapper import DmxMapper
from simulator.backend.dmx.models import PatchEntry, PatchProfile
from simulator.backend.dmx.profiles import FixtureProfileRepository
from simulator.backend.schemas import (
    FixtureState,
    FixtureType,
    PlaybackStatus,
    SceneFrame,
)


def test_maps_rekordbox_intensity_rgb_and_sixteen_bit_movement(
    tmp_path: Path,
) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    profile = profiles.import_payload(
        {
            "name": "Moving Wash",
            "modes": [
                {
                    "name": "7ch",
                    "channels": [
                        "Pan",
                        "Pan Fine",
                        "Tilt",
                        "Tilt Fine",
                        "Dimmer",
                        "Red",
                        "Blue",
                    ],
                }
            ],
            "_rekordbox": {
                "channels": [
                    _channel(1, "16BitMsb", "Pan", "Pan"),
                    _channel(2, "16BitLsb", "Pan Fine"),
                    _channel(3, "16BitMsb", "Tilt", "Tilt"),
                    _channel(4, "16BitLsb", "Tilt Fine"),
                    _channel(5, "8Bit", "Dimmer", "SetLightIntensityLevel"),
                    _channel(6, "8Bit", "Red", "SetRedLightLevel"),
                    _channel(7, "8Bit", "Blue", "SetBlueLightLevel"),
                ]
            },
        },
        manufacturer_key="acme",
        fixture_key="moving-wash",
    )
    patch = PatchProfile(
        entries=(
            PatchEntry(
                entry_id="wash-1",
                fixture_id="mh-1",
                profile_id=profile.profile_id,
                mode="7ch",
                universe=2,
                address=101,
                channel_count=7,
            ),
        )
    )
    frame = _frame(
        FixtureState(
            fixture_id="mh-1",
            fixture_type=FixtureType.MOVING_HEAD,
            dimmer=0.5,
            colour_rgb=(64, 32, 192),
            pan=128,
            tilt=64,
            strobe_hz=0,
            active=True,
        )
    )

    universe = DmxMapper(profiles).map_frame(frame, patch)[2]

    pan = round(128 / 255 * 65535)
    tilt = round(64 / 255 * 65535)
    assert universe.get(101) == pan >> 8
    assert universe.get(102) == pan & 0xFF
    assert universe.get(103) == tilt >> 8
    assert universe.get(104) == tilt & 0xFF
    assert universe.get(105) == 128
    assert universe.get(106) == 64
    assert universe.get(107) == 192


def test_rgbw_par_does_not_light_white_channel_for_pure_red(
    tmp_path: Path,
) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    profile = profiles.import_payload(
        {
            "name": "RGBW Par",
            "modes": [
                {
                    "name": "5ch",
                    "channels": ["Dimmer", "Red", "Green", "Blue", "White"],
                }
            ],
            "_rekordbox": {
                "channels": [
                    _channel(1, "8Bit", "Dimmer", "SetLightIntensityLevel"),
                    _channel(2, "8Bit", "Red", "SetRedLightLevel"),
                    _channel(3, "8Bit", "Green", "SetGreenLightLevel"),
                    _channel(4, "8Bit", "Blue", "SetBlueLightLevel"),
                    _channel(5, "8Bit", "White", "SetWhiteLightLevel"),
                ]
            },
        },
        manufacturer_key="acme",
        fixture_key="rgbw-par",
    )
    patch = PatchProfile(
        entries=(
            PatchEntry(
                entry_id="par-1",
                fixture_id="par-1",
                profile_id=profile.profile_id,
                mode="5ch",
                universe=0,
                address=1,
                channel_count=5,
            ),
        )
    )
    frame = _frame(
        FixtureState(
            fixture_id="par-1",
            fixture_type=FixtureType.PAR,
            dimmer=1,
            colour_rgb=(255, 0, 0),
            pan=0,
            tilt=0,
            strobe_hz=0,
            active=True,
        )
    )

    universe = DmxMapper(profiles).map_frame(frame, patch)[0]

    assert tuple(universe.get(channel) for channel in range(1, 6)) == (
        255,
        255,
        0,
        0,
        0,
    )


def test_rgbw_bar_without_master_dimmer_fades_rgb_and_keeps_white_off(
    tmp_path: Path,
) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    profile = profiles.import_payload(
        {
            "name": "RGBW Bar",
            "modes": [
                {
                    "name": "RGBW Mode",
                    "channels": ["Red", "Green", "Blue", "White"],
                }
            ],
            "_rekordbox": {
                "channels": [
                    _channel(1, "8Bit", "Red", "SetRedLightLevel"),
                    _channel(2, "8Bit", "Green", "SetGreenLightLevel"),
                    _channel(3, "8Bit", "Blue", "SetBlueLightLevel"),
                    _channel(4, "8Bit", "White", "SetWhiteLightLevel"),
                ]
            },
        },
        manufacturer_key="acme",
        fixture_key="rgbw-bar",
    )
    patch = PatchProfile(
        entries=(
            PatchEntry(
                entry_id="bar-1",
                fixture_id="bar-1",
                profile_id=profile.profile_id,
                mode="RGBW Mode",
                universe=0,
                address=1,
                channel_count=4,
            ),
        )
    )
    frame = _frame(
        FixtureState(
            fixture_id="bar-1",
            fixture_type=FixtureType.BAR,
            dimmer=0.5,
            colour_rgb=(255, 0, 0),
            pan=0,
            tilt=0,
            strobe_hz=0,
            active=True,
        )
    )

    universe = DmxMapper(profiles).map_frame(frame, patch)[0]

    assert tuple(universe.get(channel) for channel in range(1, 5)) == (
        128,
        0,
        0,
        0,
    )


def test_moving_head_channel_named_dimmer_is_not_treated_as_rgbw_white(
    tmp_path: Path,
) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    profile = profiles.import_payload(
        {
            "name": "Moving Head",
            "modes": [{"name": "2ch", "channels": ["Dimmer", "Strobe"]}],
            "_rekordbox": {
                "channels": [
                    _channel(1, "8Bit", "Dimmer", "SetWhiteLightLevel"),
                    _channel(2, "8Bit", "Strobe", "SetShutterOpen"),
                ]
            },
        },
        manufacturer_key="acme",
        fixture_key="moving-head",
    )
    patch = PatchProfile(
        entries=(
            PatchEntry(
                entry_id="mh-1",
                fixture_id="mh-1",
                profile_id=profile.profile_id,
                mode="2ch",
                universe=0,
                address=1,
                channel_count=2,
            ),
        )
    )
    frame = _frame(
        FixtureState(
            fixture_id="mh-1",
            fixture_type=FixtureType.MOVING_HEAD,
            dimmer=0.5,
            colour_rgb=(255, 0, 0),
            pan=0,
            tilt=0,
            strobe_hz=0,
            active=True,
        )
    )

    universe = DmxMapper(profiles).map_frame(frame, patch)[0]

    assert universe.get(1) == 128


def test_disabled_or_unavailable_logical_fixtures_remain_at_blackout(
    tmp_path: Path,
) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    profile = profiles.import_payload(
        {"name": "Dimmer", "modes": [{"name": "1ch", "channels": ["Dimmer"]}]},
        manufacturer_key="generic",
        fixture_key="dimmer",
    )
    patch = PatchProfile(
        entries=(
            PatchEntry(
                entry_id="disabled",
                fixture_id="par-1",
                profile_id=profile.profile_id,
                mode="1ch",
                universe=0,
                address=1,
                channel_count=1,
                enabled=False,
            ),
            PatchEntry(
                entry_id="missing",
                fixture_id="effect-1",
                profile_id=profile.profile_id,
                mode="1ch",
                universe=0,
                address=2,
                channel_count=1,
            ),
        )
    )

    assert DmxMapper(profiles).map_frame(_frame(), patch) == {}


def test_general_and_fixture_group_dimmers_are_multiplied(
    tmp_path: Path,
) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    profile = profiles.import_payload(
        {"name": "Dimmer", "modes": [{"name": "1ch", "channels": ["Dimmer"]}]},
        manufacturer_key="generic",
        fixture_key="dimmer",
    )
    patch = PatchProfile(
        entries=(
            PatchEntry(
                entry_id="par-1",
                fixture_id="par-1",
                profile_id=profile.profile_id,
                mode="1ch",
                universe=0,
                address=1,
                channel_count=1,
            ),
        )
    )
    frame = _frame(
        FixtureState(
            fixture_id="par-1",
            fixture_type=FixtureType.PAR,
            dimmer=1,
            colour_rgb=(255, 0, 0),
            pan=0,
            tilt=0,
            strobe_hz=0,
            active=True,
        )
    )

    universes = DmxMapper(
        profiles,
        {"general": 0.5, "par": 0.5},
    ).map_frame(frame, patch)

    assert universes[0].get(1) == 64


def test_maps_moving_head_rgb_to_nearest_physical_colour_wheel_slot(
    tmp_path: Path,
) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    profile = profiles.import_payload(
        {
            "name": "Spot",
            "modes": [{"name": "1ch", "channels": ["Color Wheel"]}],
            "_rekordbox": {
                "channels": [
                    {
                        "number": 1,
                        "type": "8Bit",
                        "name": "Color Wheel",
                        "default_level": 0,
                        "locate_level": 0,
                        "capabilities": [
                            _wheel_capability(0, 9, 1),
                            _wheel_capability(10, 19, 2),
                            _wheel_capability(20, 29, 3),
                        ],
                    }
                ],
                "wheels": {
                    "1": [
                        {"position": 1, "name": "White", "rgb": [255, 255, 255]},
                        {"position": 2, "name": "Red", "rgb": [213, 0, 0]},
                        {"position": 3, "name": "Blue", "rgb": [0, 0, 255]},
                    ]
                },
            },
        },
        manufacturer_key="acme",
        fixture_key="spot",
    )
    patch = PatchProfile(
        entries=(
            PatchEntry(
                entry_id="spot",
                fixture_id="mh-1",
                profile_id=profile.profile_id,
                mode="1ch",
                universe=0,
                address=1,
                channel_count=1,
            ),
        )
    )
    frame = _frame(
        FixtureState(
            fixture_id="mh-1",
            fixture_type=FixtureType.MOVING_HEAD,
            dimmer=1,
            colour_rgb=(240, 20, 10),
            pan=0,
            tilt=0,
            strobe_hz=0,
            active=True,
        )
    )

    universe = DmxMapper(profiles).map_frame(frame, patch)[0]

    assert universe.get(1) == 14


def test_rotate_state_activates_prism_and_maps_rotation_speed(
    tmp_path: Path,
) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    profile = profiles.import_payload(
        {
            "name": "Prism Spot",
            "modes": [{"name": "2ch", "channels": ["Prism", "Rotate"]}],
            "_rekordbox": {
                "channels": [
                    {
                        "number": 1,
                        "type": "8Bit",
                        "name": "Prism",
                        "default_level": 0,
                        "capabilities": [
                            _wheel_capability(0, 127, 1),
                            _wheel_capability(128, 255, 2),
                        ],
                    },
                    _channel(2, "8Bit", "Rotate", "Rotate"),
                ]
            },
        },
        manufacturer_key="acme",
        fixture_key="prism-spot",
    )
    patch = PatchProfile(
        entries=(
            PatchEntry(
                entry_id="spot",
                fixture_id="mh-1",
                profile_id=profile.profile_id,
                mode="2ch",
                universe=0,
                address=1,
                channel_count=2,
            ),
        )
    )
    state = FixtureState(
        fixture_id="mh-1",
        fixture_type=FixtureType.MOVING_HEAD,
        dimmer=1,
        colour_rgb=(255, 255, 255),
        pan=0,
        tilt=0,
        strobe_hz=0,
        prism_enabled=True,
        rotate_speed=0.5,
        active=True,
    )

    universe = DmxMapper(profiles).map_frame(_frame(state), patch)[0]

    assert universe.get(1) == 192
    assert universe.get(2) == 128


def _frame(*fixtures: FixtureState) -> SceneFrame:
    return SceneFrame(
        time_beats=0,
        time_seconds=0,
        beat_number=0,
        fixtures=fixtures,
        playback_status=PlaybackStatus.PLAYING,
    )


def _channel(
    number: int,
    channel_type: str,
    name: str,
    function: str | None = None,
) -> dict[str, object]:
    capabilities = (
        [
            {
                "function": function,
                "start_level": 0,
                "end_level": 65535 if function in {"Pan", "Tilt"} else 255,
                "start_level_position": 0,
                "end_level_position": 1,
            }
        ]
        if function
        else []
    )
    return {
        "number": number,
        "type": channel_type,
        "name": name,
        "default_level": 0,
        "locate_level": 0,
        "capabilities": capabilities,
    }


def _wheel_capability(start: int, end: int, position: int) -> dict[str, object]:
    return {
        "function": "SetWheelPosition",
        "start_level": start,
        "end_level": end,
        "wheel_index": 1,
        "start_level_position": position,
        "end_level_position": position,
    }
