"""Tests d'import et de normalisation Open Fixture Library."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from simulator.backend.dmx.profiles import FixtureProfileRepository


def _ofl_fixture() -> dict[str, object]:
    return {
        "$schema": "https://raw.githubusercontent.com/OpenLightingProject/"
        "open-fixture-library/master/schemas/fixture.json",
        "name": "Test Spot 100",
        "categories": ["Moving Head"],
        "availableChannels": {
            "Dimmer": {
                "capability": {
                    "type": "Intensity",
                }
            }
        },
        "modes": [
            {
                "name": "8-channel",
                "shortName": "8ch",
                "channels": [
                    "Pan",
                    "Pan fine",
                    "Tilt",
                    "Tilt fine",
                    "Color",
                    "Gobo",
                    "Shutter",
                    "Dimmer",
                ],
            }
        ],
    }


def test_imports_source_json_and_exposes_normalised_modes(tmp_path: Path) -> None:
    repository = FixtureProfileRepository(tmp_path / "fixtures")

    profile = repository.import_payload(
        _ofl_fixture(),
        manufacturer_key="Acme Lighting",
        fixture_key="Test Spot 100",
    )

    assert profile.profile_id == "acme-lighting/test-spot-100"
    assert profile.model == "Test Spot 100"
    assert profile.mode("8ch").channel_count == 8  # type: ignore[union-attr]
    source = tmp_path / "fixtures" / "acme-lighting" / "test-spot-100.json"
    assert json.loads(source.read_text(encoding="utf-8")) == _ofl_fixture()
    assert repository.get(profile.profile_id) == profile


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"name": "Sans mode"},
        {"name": "Mode vide", "modes": [{"name": "1ch", "channels": []}]},
    ],
)
def test_rejects_unusable_ofl_profiles(
    tmp_path: Path, payload: dict[str, object]
) -> None:
    repository = FixtureProfileRepository(tmp_path / "fixtures")

    with pytest.raises(ValueError):
        repository.import_payload(
            payload,
            manufacturer_key="acme",
            fixture_key="invalid",
        )

    assert repository.profiles() == ()
