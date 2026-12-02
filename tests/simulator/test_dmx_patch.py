"""Tests du patch DMX versionné."""

from __future__ import annotations

from pathlib import Path

import pytest

from simulator.backend.dmx.models import (
    DmxInterfaceType,
    PatchEntry,
    PatchProfile,
)
from simulator.backend.dmx.patch import PatchService, patch_entry_display_names
from simulator.backend.dmx.profiles import FixtureProfileRepository


def _service(tmp_path: Path) -> PatchService:
    profiles = FixtureProfileRepository(tmp_path / "fixtures")
    profiles.import_payload(
        {
            "name": "RGB Par",
            "modes": [
                {
                    "name": "4-channel",
                    "shortName": "4ch",
                    "channels": ["Dimmer", "Red", "Green", "Blue"],
                }
            ],
        },
        manufacturer_key="acme",
        fixture_key="rgb-par",
    )
    return PatchService(tmp_path / "dmx-patch.json", profiles)


def _entry(entry_id: str, address: int, universe: int = 0) -> PatchEntry:
    return PatchEntry(
        entry_id=entry_id,
        fixture_id="par-1",
        profile_id="acme/rgb-par",
        mode="4ch",
        universe=universe,
        address=address,
        channel_count=4,
    )


def test_saves_and_reloads_a_valid_patch(tmp_path: Path) -> None:
    service = _service(tmp_path)
    patch = PatchProfile(entries=(_entry("physical-1", 1), _entry("physical-2", 5)))

    service.save(patch)

    assert PatchService(service.path, service.profiles).patch == patch


def test_display_names_add_an_index_only_for_repeated_logical_fixtures() -> None:
    patch = PatchProfile(
        entries=(
            _entry("second-par", 20),
            PatchEntry(
                "single-bar", "bar-1", "acme/rgb-par", "4ch", 0, 10, 4
            ),
            _entry("first-par", 1),
        )
    )

    assert patch_entry_display_names(patch) == {
        "first-par": "par-1#1",
        "single-bar": "bar-1",
        "second-par": "par-1#2",
    }


def test_rejects_overlaps_missing_profiles_and_wrong_modes(tmp_path: Path) -> None:
    service = _service(tmp_path)
    overlap = PatchProfile(entries=(_entry("one", 1), _entry("two", 4)))
    missing = PatchProfile(
        entries=(
            PatchEntry(
                entry_id="missing",
                fixture_id="par-1",
                profile_id="unknown/profile",
                mode="4ch",
                universe=0,
                address=10,
                channel_count=4,
            ),
        )
    )

    assert "Chevauchement" in " ".join(service.validate(overlap))
    assert "indisponible" in " ".join(service.validate(missing))

    wrong_mode = PatchProfile(
        entries=(
            PatchEntry(
                entry_id="wrong",
                fixture_id="par-1",
                profile_id="acme/rgb-par",
                mode="16ch",
                universe=0,
                address=10,
                channel_count=4,
            ),
        )
    )
    assert "absent" in " ".join(service.validate(wrong_mode))


def test_auto_address_finds_gaps_and_reports_full_universe(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.patch = PatchProfile(entries=(_entry("one", 1), _entry("two", 9)))

    assert service.next_address(0, 4) == 5

    service.patch = PatchProfile(
        entries=(
            PatchEntry(
                entry_id="full",
                fixture_id="par-1",
                profile_id="acme/rgb-par",
                mode="4ch",
                universe=0,
                address=1,
                channel_count=512,
            ),
        )
    )
    with pytest.raises(ValueError, match="Aucune plage libre"):
        service.next_address(0, 1)


def test_open_dmx_usb_accepts_only_universe_zero(tmp_path: Path) -> None:
    service = _service(tmp_path)
    patch = PatchProfile(entries=(_entry("remote", 1, universe=1),))

    assert "univers 0" in " ".join(
        service.validate(patch, DmxInterfaceType.OPEN_DMX_USB)
    )
