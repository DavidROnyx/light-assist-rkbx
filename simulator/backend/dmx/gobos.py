"""Extraction des roues de gobos importées depuis Rekordbox."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, TypedDict

from simulator.backend.dmx.models import FixtureProfile


class GoboSlotPayload(TypedDict):
    position: int
    name: str
    dmx_value: int | None


class GoboWheelPayload(TypedDict):
    wheel: int
    slots: list[GoboSlotPayload]


def profile_gobo_wheels(profile: FixtureProfile) -> list[GoboWheelPayload]:
    """Retourne les roues contenant des slots Rekordbox de type gobo."""

    try:
        source = json.loads(Path(profile.source_file).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return []
    metadata = source.get("_rekordbox")
    if not isinstance(metadata, dict):
        return []
    raw_wheels = metadata.get("wheels")
    channels = metadata.get("channels")
    if not isinstance(raw_wheels, dict) or not isinstance(channels, list):
        return []
    ranges = _gobo_dmx_ranges(channels)
    gobo_wheel_indexes = _gobo_wheel_indexes(channels)
    wheels: list[GoboWheelPayload] = []
    for raw_index, raw_slots in raw_wheels.items():
        if not isinstance(raw_slots, list):
            continue
        wheel_index = int(raw_index)
        if wheel_index not in gobo_wheel_indexes:
            continue
        slots = [
            slot
            for slot in raw_slots
            if isinstance(slot, dict)
            and int(slot.get("slot_type", 0)) == 2
        ]
        if not any(int(slot.get("slot_type", 0)) == 2 for slot in slots):
            continue
        wheels.append(
            {
                "wheel": wheel_index,
                "slots": [
                    {
                        "position": int(slot.get("position", 0)),
                        "name": str(slot.get("name") or "").strip()
                        or (
                            "Open"
                            if int(slot.get("position", 0)) == 1
                            else f"Gobo {int(slot.get('position', 0)) - 1}"
                        ),
                        "dmx_value": ranges.get(
                            (wheel_index, int(slot.get("position", 0)))
                        ),
                    }
                    for slot in slots
                    if int(slot.get("position", 0)) > 0
                ],
            }
        )
    return wheels


def gobo_dmx_value(
    profile: FixtureProfile,
    wheel_index: int,
    slot_position: int,
) -> tuple[int, int] | None:
    """Retourne le numéro de canal et le centre de la plage DMX du slot."""

    try:
        source = json.loads(Path(profile.source_file).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    metadata = source.get("_rekordbox")
    channels = metadata.get("channels") if isinstance(metadata, dict) else None
    if not isinstance(channels, list):
        return None
    for channel in channels:
        if not isinstance(channel, dict):
            continue
        number = int(channel.get("number", 0))
        capabilities = channel.get("capabilities")
        if not isinstance(capabilities, list):
            continue
        for capability in capabilities:
            if not isinstance(capability, dict):
                continue
            if (
                capability.get("function") == "SetWheelPosition"
                and int(capability.get("wheel_index", 0)) == wheel_index
                and int(float(capability.get("start_level_position", 0)))
                == slot_position
            ):
                start = int(capability.get("start_level", 0))
                end = int(capability.get("end_level", start))
                return number, round((start + end) / 2)
    return None


def _gobo_dmx_ranges(channels: list[Any]) -> dict[tuple[int, int], int]:
    ranges: dict[tuple[int, int], int] = {}
    for channel in channels:
        if not isinstance(channel, dict):
            continue
        capabilities = channel.get("capabilities")
        if not isinstance(capabilities, list):
            continue
        for capability in capabilities:
            if not isinstance(capability, dict):
                continue
            wheel = int(capability.get("wheel_index", 0))
            position = int(float(capability.get("start_level_position", 0)))
            if capability.get("function") != "SetWheelPosition" or wheel < 1:
                continue
            start = int(capability.get("start_level", 0))
            end = int(capability.get("end_level", start))
            ranges[(wheel, position)] = round((start + end) / 2)
    return ranges


def _gobo_wheel_indexes(channels: list[Any]) -> set[int]:
    indexes: set[int] = set()
    for channel in channels:
        if not isinstance(channel, dict):
            continue
        if "gobo" not in str(channel.get("name", "")).lower():
            continue
        capabilities = channel.get("capabilities")
        if not isinstance(capabilities, list):
            continue
        indexes.update(
            int(capability.get("wheel_index", 0))
            for capability in capabilities
            if isinstance(capability, dict)
            and capability.get("function") == "SetWheelPosition"
            and int(capability.get("wheel_index", 0)) > 0
        )
    return indexes
