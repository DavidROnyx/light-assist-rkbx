"""Construction du rig visuel physique a partir du patch DMX."""

from __future__ import annotations

from dataclasses import asdict, replace
from typing import Any

from simulator.backend.dmx.models import FixtureProfile, PatchEntry, PatchProfile
from simulator.backend.dmx.patch import patch_entry_display_names
from simulator.backend.dmx.profiles import FixtureProfileRepository
from simulator.backend.placement import (
    FixturePlacement,
    PlacementProfile,
    PlacementProfileStore,
    Vector3,
)


def visual_fixture_type(entry: PatchEntry, profile: FixtureProfile | None) -> str:
    """Convertit les categories physiques en type de modele 3D disponible."""

    categories = " ".join(profile.categories if profile else ()).upper()
    if "MOVING" in categories or "HEAD" in categories:
        return "moving_head"
    if "BAR" in categories or "BATTEN" in categories:
        return "bar"
    if "STROBE" in categories:
        return "strobe"
    if "MIRROR" in categories or entry.fixture_id.startswith("mirrorball-"):
        return "mirrorball"
    if entry.fixture_id.startswith("strobe-"):
        return "strobe"
    return "par"


def visual_rig_payload(
    patch: PatchProfile,
    profiles: FixtureProfileRepository,
    placements: PlacementProfileStore,
) -> dict[str, Any]:
    """Retourne les instances physiques et synchronise leurs placements."""

    enabled = tuple(entry for entry in patch.entries if entry.enabled)
    display_names = patch_entry_display_names(patch)
    if not enabled:
        profile = placements.profile
        return {
            "fixtures": [],
            "placements": {
                "schema_version": profile.schema_version,
                "fixtures": [asdict(item) for item in profile.fixtures],
            },
        }
    current = {item.fixture_id: item for item in placements.profile.fixtures}
    scenic_objects = tuple(
        item
        for item in placements.profile.fixtures
        if item.fixture_id.startswith(("truss-", "dj-stand-"))
    )
    counters: dict[str, int] = {}
    physical_placements: list[FixturePlacement] = []
    occupied_positions: set[tuple[float, float, float]] = set()
    fixtures: list[dict[str, Any]] = []
    for entry in enabled:
        profile = profiles.get(entry.profile_id)
        fixture_type = visual_fixture_type(entry, profile)
        counters[fixture_type] = counters.get(fixture_type, 0) + 1
        placement = current.get(entry.entry_id)
        if placement is None:
            template = current.get(entry.fixture_id)
            placement = _placement_for_entry(
                entry.entry_id,
                fixture_type,
                counters[fixture_type],
                template,
            )
            placement = _separate_overlapping_placement(
                placement,
                occupied_positions,
            )
        occupied_positions.add(
            (placement.position.x, placement.position.y, placement.position.z)
        )
        physical_placements.append(placement)
        fixtures.append(
            {
                "fixture_id": entry.entry_id,
                "label": display_names[entry.entry_id],
                "source_fixture_id": entry.fixture_id,
                "source_fixture_label": entry.fixture_label,
                "fixture_type": fixture_type,
                "profile_id": entry.profile_id,
                "manufacturer": profile.manufacturer if profile else "",
                "model": profile.model if profile else entry.profile_id,
                "mode": entry.mode,
                "universe": entry.universe,
                "address": entry.address,
                "channel_count": entry.channel_count,
            }
        )
    synced = PlacementProfile(fixtures=(*physical_placements, *scenic_objects))
    if synced != placements.profile:
        placements.save(synced)
    return {
        "fixtures": fixtures,
        "placements": {
            "schema_version": synced.schema_version,
            "fixtures": [asdict(item) for item in synced.fixtures],
        },
    }
def _placement_for_entry(
    fixture_id: str,
    fixture_type: str,
    index: int,
    template: FixturePlacement | None,
) -> FixturePlacement:
    if template is not None:
        payload = asdict(template)
        payload["fixture_id"] = fixture_id
        return FixturePlacement(
            **{
                **payload,
                "position": Vector3(**payload["position"]),
                "mounting_rotation": Vector3(**payload["mounting_rotation"]),
                "beam_orientation": Vector3(**payload["beam_orientation"]),
            }
        )
    columns = 6
    x = ((index - 1) % columns - (columns - 1) / 2) * 1.8
    row = (index - 1) // columns
    y = {"moving_head": 4.0, "strobe": 4.0, "mirrorball": 5.0}.get(fixture_type, 1.2)
    z = 3.0 - row * 1.4
    return FixturePlacement(
        fixture_id=fixture_id,
        position=Vector3(x, y, z),
        beam_angle=120.0 if fixture_type == "strobe" else 14.0,
    )


def _separate_overlapping_placement(
    placement: FixturePlacement,
    occupied: set[tuple[float, float, float]],
) -> FixturePlacement:
    position = placement.position
    candidate = (position.x, position.y, position.z)
    offset = 0
    while candidate in occupied:
        offset += 1
        candidate = (position.x + offset * 0.6, position.y, position.z)
    if not offset:
        return placement
    return replace(
        placement,
        position=Vector3(*candidate),
    )
