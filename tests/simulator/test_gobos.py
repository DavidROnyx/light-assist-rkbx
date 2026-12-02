"""Tests de l'extraction et du mapping des gobos Rekordbox."""

from __future__ import annotations

from pathlib import Path

from simulator.backend.dmx.gobos import gobo_dmx_value, profile_gobo_wheels
from simulator.backend.dmx.mapper import DmxMapper
from simulator.backend.dmx.models import PatchEntry, PatchProfile
from simulator.backend.dmx.profiles import FixtureProfileRepository
from simulator.backend.schemas import (
    FixtureState,
    FixtureType,
    PlaybackStatus,
    SceneFrame,
)


def test_extracts_gobo_slots_and_their_dmx_values(tmp_path: Path) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    profile = profiles.import_payload(
        {
            "name": "Moving Spot",
            "modes": [
                {
                    "name": "2ch",
                    "channels": ["Dimmer", "Gobo Wheel"],
                }
            ],
            "_rekordbox": {
                "channels": [
                    {
                        "number": 1,
                        "type": "8Bit",
                        "name": "Dimmer",
                        "default_level": 0,
                        "capabilities": [
                            {
                                "function": "SetLightIntensityLevel",
                                "start_level": 0,
                                "end_level": 255,
                            }
                        ],
                    },
                    {
                        "number": 2,
                        "type": "8Bit",
                        "name": "Gobo Wheel",
                        "default_level": 0,
                        "capabilities": [
                            _wheel_capability(0, 9, 1),
                            _wheel_capability(10, 19, 2),
                            _wheel_capability(20, 29, 3),
                        ],
                    },
                ],
                "wheels": {
                    "2": [
                        {"position": 1, "slot_type": 0, "name": "", "rgb": None},
                        {"position": 2, "slot_type": 2, "name": "", "rgb": None},
                        {"position": 3, "slot_type": 2, "name": "", "rgb": None},
                    ]
                },
            },
        },
        manufacturer_key="acme",
        fixture_key="moving-spot",
    )

    wheels = profile_gobo_wheels(profile)

    assert wheels[0]["wheel"] == 2
    assert [slot["name"] for slot in wheels[0]["slots"]] == [
        "Gobo 1",
        "Gobo 2",
    ]
    assert gobo_dmx_value(profile, 2, 3) == (2, 24)
    patch = PatchProfile(
        entries=(
            PatchEntry(
                entry_id="spot",
                fixture_id="mh-1",
                profile_id=profile.profile_id,
                mode="2ch",
                universe=0,
                address=20,
                channel_count=2,
            ),
        )
    )
    frame = SceneFrame(
        time_beats=0,
        time_seconds=0,
        beat_number=0,
        fixtures=(
            FixtureState(
                fixture_id="mh-1",
                fixture_type=FixtureType.MOVING_HEAD,
                dimmer=1,
                colour_rgb=(255, 255, 255),
                pan=0,
                tilt=0,
                strobe_hz=0,
                gobo_index=20,
                active=True,
            ),
        ),
        playback_status=PlaybackStatus.PLAYING,
    )

    universe = DmxMapper(profiles).map_frame(frame, patch)[0]

    assert universe.get(21) == 24


def _wheel_capability(start: int, end: int, position: int) -> dict[str, object]:
    return {
        "function": "SetWheelPosition",
        "start_level": start,
        "end_level": end,
        "wheel_index": 2,
        "start_level_position": float(position),
        "end_level_position": float(position),
    }
