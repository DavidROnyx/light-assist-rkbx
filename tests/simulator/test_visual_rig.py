"""Tests du rig 3D derive du patch physique."""

from __future__ import annotations

from dataclasses import replace

from simulator.backend.dmx.models import PatchEntry, PatchProfile
from simulator.backend.dmx.profiles import FixtureProfileRepository
from simulator.backend.placement import PlacementProfileStore
from simulator.backend.visual_rig import visual_rig_payload


def test_visual_rig_keeps_distinct_physical_types_for_one_logical_source(
    tmp_path,
) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    par = profiles.import_payload(
        {
            "name": "Physical PAR",
            "categories": ["PAR"],
            "modes": [{"name": "10ch", "channels": [None] * 10}],
        },
        manufacturer_key="acme",
        fixture_key="par",
    )
    bar = profiles.import_payload(
        {
            "name": "Physical BAR",
            "categories": ["BAR"],
            "modes": [{"name": "12ch", "channels": [None] * 12}],
        },
        manufacturer_key="acme",
        fixture_key="bar",
    )
    patch = PatchProfile(
        entries=(
            PatchEntry("physical-par", "bar-1", par.profile_id, "10ch", 0, 1, 10),
            PatchEntry("physical-bar", "bar-1", bar.profile_id, "12ch", 0, 20, 12),
        )
    )
    store = PlacementProfileStore(tmp_path / "placements.json")

    rig = visual_rig_payload(patch, profiles, store)

    assert [
        (item["fixture_id"], item["source_fixture_id"], item["fixture_type"])
        for item in rig["fixtures"]
    ] == [
        ("physical-par", "bar-1", "par"),
        ("physical-bar", "bar-1", "bar"),
    ]
    assert [item["label"] for item in rig["fixtures"]] == [
        "bar-1#1",
        "bar-1#2",
    ]
    assert {
        item["fixture_id"]
        for item in rig["placements"]["fixtures"]
        if not item["fixture_id"].startswith("truss-")
    } == {"physical-par", "physical-bar"}
    positions = [
        tuple(item["position"].values())
        for item in rig["placements"]["fixtures"]
        if item["fixture_id"].startswith("physical-")
    ]
    assert len(set(positions)) == 2


def test_visual_rig_preserves_a_physical_placement_across_reloads(tmp_path) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    profile = profiles.import_payload(
        {
            "name": "PAR",
            "categories": ["PAR"],
            "modes": [{"name": "1ch", "channels": ["Dimmer"]}],
        },
        manufacturer_key="acme",
        fixture_key="par",
    )
    patch = PatchProfile(
        entries=(PatchEntry("device-17", "par-1", profile.profile_id, "1ch", 0, 1, 1),)
    )
    store = PlacementProfileStore(tmp_path / "placements.json")
    first = visual_rig_payload(patch, profiles, store)
    placement = store.profile.fixtures[0]
    store.update(replace(placement, position=placement.position.__class__(9, 8, 7)))

    second = visual_rig_payload(patch, profiles, store)

    assert first["fixtures"][0]["fixture_id"] == "device-17"
    assert second["placements"]["fixtures"][0]["position"] == {"x": 9, "y": 8, "z": 7}


def test_visual_rig_includes_effect_name_in_the_physical_label(tmp_path) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    profile = profiles.import_payload(
        {
            "name": "Moving Head",
            "categories": ["Moving Head"],
            "modes": [{"name": "2ch", "channels": ["Dimmer", "Color"]}],
        },
        manufacturer_key="acme",
        fixture_key="moving-head",
    )
    patch = PatchProfile(
        entries=(
            PatchEntry(
                "physical-effect",
                "effect-1",
                profile.profile_id,
                "2ch",
                0,
                10,
                2,
                fixture_label="Effect 1",
            ),
        )
    )

    rig = visual_rig_payload(
        patch,
        profiles,
        PlacementProfileStore(tmp_path / "placements.json"),
    )

    assert rig["fixtures"][0]["label"] == "effect-1"


def test_visual_rig_includes_bar_source_name_on_a_physical_par(tmp_path) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    profile = profiles.import_payload(
        {
            "name": "PAR 16",
            "categories": ["PAR"],
            "modes": [{"name": "4ch", "channels": [None] * 4}],
        },
        manufacturer_key="generic",
        fixture_key="par-16",
    )
    patch = PatchProfile(
        entries=(
            PatchEntry(
                "physical-par",
                "bar-1",
                profile.profile_id,
                "4ch",
                0,
                89,
                4,
                fixture_label="Bar Light 1",
            ),
        )
    )

    rig = visual_rig_payload(
        patch,
        profiles,
        PlacementProfileStore(tmp_path / "placements.json"),
    )

    assert rig["fixtures"][0]["label"] == "bar-1"


def test_visual_rig_excludes_disabled_patch_entries(tmp_path) -> None:
    profiles = FixtureProfileRepository(tmp_path / "profiles")
    profile = profiles.import_payload(
        {
            "name": "PAR",
            "categories": ["PAR"],
            "modes": [{"name": "1ch", "channels": ["Dimmer"]}],
        },
        manufacturer_key="acme",
        fixture_key="par",
    )
    patch = PatchProfile(
        entries=(
            PatchEntry("visible", "par-1", profile.profile_id, "1ch", 0, 1, 1),
            PatchEntry(
                "disabled",
                "par-2",
                profile.profile_id,
                "1ch",
                0,
                2,
                1,
                enabled=False,
            ),
        )
    )

    rig = visual_rig_payload(
        patch,
        profiles,
        PlacementProfileStore(tmp_path / "placements.json"),
    )

    assert [item["fixture_id"] for item in rig["fixtures"]] == ["visible"]
    assert {
        item["fixture_id"]
        for item in rig["placements"]["fixtures"]
        if not item["fixture_id"].startswith("truss-")
    } == {"visible"}
