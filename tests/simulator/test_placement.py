"""Tests des profils de placement et de leur migration."""

from __future__ import annotations

import json

import pytest

from simulator.backend.placement import (
    FixturePlacement,
    PlacementProfile,
    PlacementProfileStore,
    Vector3,
    calculate_orientation_towards_target,
    default_placement_profile,
    profile_from_payload,
)


def test_profile_saves_and_restores_all_orientation_fields(tmp_path) -> None:
    """Montage, faisceau et corrections survivent à un aller-retour JSON."""

    path = tmp_path / "placement.json"
    fixture = FixturePlacement(
        "mh-1",
        Vector3(1, 2, 3),
        mounting_rotation=Vector3(180, 20, -10),
        mounting_rotation_order="ZXY",
        beam_orientation=Vector3(-90, 5, 2),
        prism_intensity=18,
        prism_ray_step=60,
        pan_offset=12,
        tilt_offset=-15,
        invert_pan=True,
        invert_tilt=True,
    )
    store = PlacementProfileStore(path)
    store.save(PlacementProfile(fixtures=(fixture,)))

    restored = PlacementProfileStore(path).profile.fixtures[0]

    assert restored == fixture
    assert json.loads(path.read_text(encoding="utf-8"))["schema_version"] == 2


def test_pan_tilt_offsets_and_inversions_are_applied() -> None:
    fixture = FixturePlacement(
        "mh-1",
        Vector3(),
        pan_offset=10,
        tilt_offset=-5,
        invert_pan=True,
        invert_tilt=True,
    )

    assert fixture.corrected_pan_tilt(30, -20) == pytest.approx((-20, 15))


def test_orientation_towards_horizontal_and_vertical_targets() -> None:
    origin = Vector3(0, 4, 0)

    assert calculate_orientation_towards_target(origin, Vector3(0, 4, 5)) == Vector3(
        -90, 0, 0
    )
    assert calculate_orientation_towards_target(origin, Vector3(0, 0, 0)) == Vector3(
        0, 0, 0
    )
    assert calculate_orientation_towards_target(origin, Vector3(0, 8, 0)) == Vector3(
        0, 0, 180
    )


def test_orientation_rejects_a_target_at_the_fixture_position() -> None:
    with pytest.raises(ValueError, match="confondue"):
        calculate_orientation_towards_target(Vector3(1, 2, 3), Vector3(1, 2, 3))


def test_version_one_rotation_is_migrated_to_mounting_rotation() -> None:
    profile = profile_from_payload(
        {
            "schema_version": 1,
            "fixtures": [
                {
                    "fixture_id": "par-1",
                    "position": {"x": 1, "y": 2, "z": 3},
                    "rotation": {"x": 10, "y": 20, "z": 30},
                }
            ],
        }
    )

    fixture = profile.fixtures[0]
    assert fixture.mounting_rotation == Vector3(10, 20, 30)
    assert fixture.beam_orientation == Vector3()
    assert fixture.pan_offset == 0
    assert fixture.invert_tilt is False


def test_all_default_mounting_orientations_are_zero() -> None:
    """L'orientation propre des modèles ne doit pas polluer le placement."""

    profile = default_placement_profile()

    assert all(
        fixture.mounting_rotation == Vector3() and fixture.beam_orientation == Vector3()
        for fixture in profile.fixtures
    )
    assert {fixture.fixture_id for fixture in profile.fixtures} >= {
        "bar-5",
        "bar-6",
        "strobe-1",
        "strobe-2",
    }
