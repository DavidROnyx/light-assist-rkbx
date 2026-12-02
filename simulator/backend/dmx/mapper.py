"""Conversion d'une frame logique vers les univers DMX patchés."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from simulator.backend.dmx.gobos import gobo_dmx_value, profile_gobo_wheels
from simulator.backend.dmx.models import FixtureProfile, PatchProfile
from simulator.backend.dmx.profiles import FixtureProfileRepository
from simulator.backend.dmx.universe import DmxUniverse
from simulator.backend.schemas import FixtureState, SceneFrame

_INTENSITY_FUNCTIONS = {"SetLightIntensityLevel"}
_COLOR_FUNCTIONS = {
    "SetRedLightLevel": 0,
    "SetGreenLightLevel": 1,
    "SetBlueLightLevel": 2,
}
_DIMMER_GROUPS = {
    "moving_head": "mh",
    "par": "par",
    "bar": "bar",
    "strobe": "strobe",
    "mirrorball": "mirrorball",
}


class DmxMapper:
    """Applique un patch validé à une frame sans état ni entrée-sortie."""

    def __init__(
        self,
        profiles: FixtureProfileRepository,
        dimmer_levels: dict[str, float] | None = None,
        movement_limits: dict[str, tuple[float, float, float, float]] | None = None,
    ) -> None:
        self.profiles = profiles
        self._source_cache: dict[str, tuple[int, dict[str, Any]]] = {}
        self._gobo_cache: dict[
            str,
            tuple[int, dict[int, tuple[int, int]]] | None,
        ] = {}
        self._dimmer_levels = dict(dimmer_levels or {})
        self._movement_limits = dict(movement_limits or {})

    def set_dimmer_levels(self, levels: dict[str, float]) -> None:
        self._dimmer_levels = dict(levels)

    def set_movement_limits(
        self,
        limits: dict[str, tuple[float, float, float, float]],
    ) -> None:
        self._movement_limits = dict(limits)

    def map_frame(
        self,
        frame: SceneFrame,
        patch: PatchProfile,
        *,
        apply_dimmer_levels: bool = True,
        apply_movement_limits: bool = True,
    ) -> dict[int, DmxUniverse]:
        universes: dict[int, DmxUniverse] = {}
        states = {fixture.fixture_id: fixture for fixture in frame.fixtures}
        for entry in patch.entries:
            if not entry.enabled:
                continue
            profile = self.profiles.get(entry.profile_id)
            state = states.get(entry.fixture_id)
            if profile is None or state is None:
                continue
            limits = (
                self._movement_limits.get(entry.entry_id)
                if apply_movement_limits
                else None
            )
            if limits is not None and state.fixture_type.value == "moving_head":
                pan_min, pan_max, tilt_min, tilt_max = limits
                state = state.model_copy(
                    update={
                        "pan": _map_axis_to_limits(state.pan, pan_min, pan_max),
                        "tilt": _map_axis_to_limits(state.tilt, tilt_min, tilt_max),
                    }
                )
            if apply_dimmer_levels:
                state = state.model_copy(
                    update={"dimmer": state.dimmer * self._dimmer_scale(state)}
                )
            universe = universes.setdefault(
                entry.universe,
                DmxUniverse(entry.universe),
            )
            self._map_fixture(
                universe,
                entry.address,
                profile,
                entry.mode,
                state,
            )
            gobo_mapping = self._gobo_mapping(profile)
            if gobo_mapping is not None:
                _, slots = gobo_mapping
                slot = max(1, state.gobo_index // 10 + 1)
                gobo = slots.get(slot)
                if gobo is not None:
                    channel, value = gobo
                    universe.set(entry.address + channel - 1, value)
        return universes

    def map_test_frame(
        self,
        frame: SceneFrame,
        patch: PatchProfile,
    ) -> dict[int, DmxUniverse]:
        """Mappe un diagnostic physique sans appliquer les masters dimmer."""

        return self.map_frame(
            frame,
            patch,
            apply_dimmer_levels=False,
            apply_movement_limits=False,
        )

    def _gobo_mapping(
        self,
        profile: FixtureProfile,
    ) -> tuple[int, dict[int, tuple[int, int]]] | None:
        if profile.profile_id in self._gobo_cache:
            return self._gobo_cache[profile.profile_id]
        wheels = profile_gobo_wheels(profile)
        if not wheels:
            self._gobo_cache[profile.profile_id] = None
            return None
        wheel = wheels[0]["wheel"]
        positions = {1, *(slot["position"] for slot in wheels[0]["slots"])}
        slots = {
            position: value
            for position in positions
            if (value := gobo_dmx_value(profile, wheel, position)) is not None
        }
        mapping = (wheel, slots)
        self._gobo_cache[profile.profile_id] = mapping
        return mapping

    def _dimmer_scale(self, state: FixtureState) -> float:
        group = _DIMMER_GROUPS.get(state.fixture_type.value, "")
        general = self._dimmer_levels.get("general", 1.0)
        specific = self._dimmer_levels.get(group, 1.0)
        return max(0.0, min(1.0, general * specific))

    def _map_fixture(
        self,
        universe: DmxUniverse,
        start_address: int,
        profile: FixtureProfile,
        mode_name: str,
        state: FixtureState,
    ) -> None:
        source = self._profile_source(profile)
        metadata = source.get("_rekordbox")
        if not isinstance(metadata, dict):
            self._map_named_channels(
                universe,
                start_address,
                profile,
                mode_name,
                state,
            )
            return
        channels = metadata.get("channels", ())
        wheels = metadata.get("wheels", {})
        if not isinstance(channels, list):
            return
        if not isinstance(wheels, dict):
            wheels = {}
        has_master_dimmer = any(
            _is_master_dimmer(channel)
            for channel in channels
            if isinstance(channel, dict)
        )
        colour_scale = 1.0 if has_master_dimmer else state.dimmer
        for channel in channels:
            if not isinstance(channel, dict):
                continue
            number = int(channel.get("number", 0))
            if number < 1:
                continue
            value = self._channel_value(channel, state, wheels, colour_scale)
            universe.set(start_address + number - 1, value)

    def _channel_value(
        self,
        channel: dict[str, Any],
        state: FixtureState,
        wheels: dict[str, Any],
        colour_scale: float,
    ) -> int:
        channel_type = str(channel.get("type", "8Bit"))
        channel_name = str(channel.get("name", "")).lower()
        capabilities = channel.get("capabilities", ())
        functions = _channel_functions(channel)
        if "Pan" in functions:
            return _axis_byte(state.pan, channel_type)
        if "Tilt" in functions:
            return _axis_byte(state.tilt, channel_type)
        if channel_type == "16BitLsb":
            name = str(channel.get("name", "")).lower()
            if "pan" in name:
                return _axis_byte(state.pan, channel_type)
            if "tilt" in name:
                return _axis_byte(state.tilt, channel_type)
        if "prism" in channel_name and "rotate" not in channel_name:
            return _wheel_position_value(
                capabilities,
                2 if state.prism_enabled else 1,
            )
        if "rotate" in channel_name:
            return _capability_span_value(capabilities, state.rotate_speed)
        if "SetWheelPosition" in functions:
            wheel_value = _colour_wheel_value(
                capabilities,
                wheels,
                state.colour_rgb,
            )
            if wheel_value is not None:
                return wheel_value
        if _is_white_master_dimmer(channel):
            return _capability_value(
                capabilities,
                "SetWhiteLightLevel",
                state.dimmer,
            )
        for function, component in _COLOR_FUNCTIONS.items():
            if function in functions:
                return _capability_value(
                    capabilities,
                    function,
                    state.colour_rgb[component] / 255 * colour_scale,
                )
        if "SetWhiteLightLevel" in functions:
            # Sur un fixture RGBW, le blanc est une composante de couleur et
            # non le dimmer général. La part blanche commune aux trois
            # composantes est donc nulle pour une couleur saturée telle que
            # (255, 0, 0).
            white = min(state.colour_rgb) / 255 * colour_scale
            return _capability_value(
                capabilities,
                "SetWhiteLightLevel",
                white,
            )
        if state.strobe_hz > 0 and "SetShutterStrobe" in functions:
            return _capability_value(
                capabilities,
                "SetShutterStrobe",
                min(1.0, state.strobe_hz / 20.0),
            )
        for function in _INTENSITY_FUNCTIONS:
            if function in functions:
                return _capability_value(capabilities, function, state.dimmer)
        if "SetShutterOpen" in functions and state.dimmer > 0:
            return _capability_value(capabilities, "SetShutterOpen", 1.0)
        default = int(channel.get("default_level", 0))
        if channel_type == "16BitMsb":
            return max(0, min(255, default >> 8))
        return max(0, min(255, default))

    def _map_named_channels(
        self,
        universe: DmxUniverse,
        start_address: int,
        profile: FixtureProfile,
        mode_name: str,
        state: FixtureState,
    ) -> None:
        mode = profile.mode(mode_name)
        if mode is None:
            return
        has_master_dimmer = any(
            "dimmer" in (name or "").lower()
            or "intensity" in (name or "").lower()
            for name in mode.channels
        )
        colour_scale = 1.0 if has_master_dimmer else state.dimmer
        for offset, name in enumerate(mode.channels):
            normalised = (name or "").lower()
            value = 0
            if "dimmer" in normalised or "intensity" in normalised:
                value = round(state.dimmer * 255)
            elif normalised in {"red", "r"}:
                value = round(state.colour_rgb[0] * colour_scale)
            elif normalised in {"green", "g"}:
                value = round(state.colour_rgb[1] * colour_scale)
            elif normalised in {"blue", "b"}:
                value = round(state.colour_rgb[2] * colour_scale)
            elif normalised == "pan":
                value = round(state.pan)
            elif normalised == "tilt":
                value = round(state.tilt)
            universe.set(start_address + offset, max(0, min(255, value)))

    def _profile_source(self, profile: FixtureProfile) -> dict[str, Any]:
        path = Path(profile.source_file)
        modified_at = path.stat().st_mtime_ns
        cached = self._source_cache.get(profile.source_file)
        if cached is None or cached[0] != modified_at:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Le profil de fixture doit être un objet JSON")
            self._source_cache[profile.source_file] = (modified_at, payload)
            return payload
        return cached[1]


def _map_axis_to_limits(value: float, minimum: float, maximum: float) -> float:
    """Projette une commande logique 0–255 dans la plage physique configurée."""

    normalised = max(0.0, min(255.0, value)) / 255.0
    return minimum + (maximum - minimum) * normalised


def _channel_functions(channel: dict[str, Any]) -> set[str]:
    capabilities = channel.get("capabilities", ())
    return {
        str(capability.get("function"))
        for capability in capabilities
        if isinstance(capability, dict)
    }


def _is_master_dimmer(channel: dict[str, Any]) -> bool:
    functions = _channel_functions(channel)
    return bool(functions & _INTENSITY_FUNCTIONS) or _is_white_master_dimmer(
        channel
    )


def _is_white_master_dimmer(channel: dict[str, Any]) -> bool:
    if "SetWhiteLightLevel" not in _channel_functions(channel):
        return False
    name = " ".join(str(channel.get("name", "")).lower().split())
    return name in {"dimmer", "master dimmer", "total dimmer", "intensity"}


def _axis_byte(value: float, channel_type: str) -> int:
    sixteen_bit = round(max(0.0, min(255.0, value)) / 255 * 65535)
    return sixteen_bit & 0xFF if channel_type == "16BitLsb" else sixteen_bit >> 8


def _capability_value(
    capabilities: list[dict[str, Any]],
    function: str,
    normalised: float,
) -> int:
    matches = [
        capability
        for capability in capabilities
        if str(capability.get("function")) == function
    ]
    if not matches:
        return 0
    target = max(0.0, min(1.0, normalised))
    ranged = [
        capability
        for capability in matches
        if float(capability.get("start_level_position", 0))
        <= target
        <= float(capability.get("end_level_position", 0))
    ]
    capability = ranged[0] if ranged else matches[-1 if target > 0 else 0]
    start = int(capability.get("start_level", 0))
    end = int(capability.get("end_level", start))
    position_start = float(capability.get("start_level_position", 0))
    position_end = float(capability.get("end_level_position", position_start))
    if position_end > position_start:
        ratio = (target - position_start) / (position_end - position_start)
    else:
        ratio = target
    return max(0, min(255, round(start + (end - start) * ratio)))


def _wheel_position_value(
    capabilities: list[dict[str, Any]],
    position: int,
) -> int:
    selected = next(
        (
            capability
            for capability in capabilities
            if capability.get("function") == "SetWheelPosition"
            and round(float(capability.get("start_level_position", 0)))
            == position
        ),
        None,
    )
    if selected is None:
        return 0
    start = int(selected.get("start_level", 0))
    end = int(selected.get("end_level", start))
    return max(0, min(255, round((start + end) / 2)))


def _capability_span_value(
    capabilities: list[dict[str, Any]],
    normalised: float,
) -> int:
    if not capabilities:
        return round(max(0.0, min(1.0, normalised)) * 255)
    start = min(int(item.get("start_level", 0)) for item in capabilities)
    end = max(int(item.get("end_level", start)) for item in capabilities)
    return max(
        0,
        min(
            255,
            round(start + (end - start) * max(0.0, min(1.0, normalised))),
        ),
    )


def _colour_wheel_value(
    capabilities: list[dict[str, Any]],
    wheels: dict[str, Any],
    target: tuple[int, int, int],
) -> int | None:
    positions = [
        capability
        for capability in capabilities
        if capability.get("function") == "SetWheelPosition"
        and int(capability.get("wheel_index", 0)) > 0
    ]
    for capability in positions:
        wheel_index = str(int(capability.get("wheel_index", 0)))
        slots = wheels.get(wheel_index, ())
        coloured = [
            slot
            for slot in slots
            if isinstance(slot, dict)
            and isinstance(slot.get("rgb"), list)
            and len(slot["rgb"]) == 3
        ]
        if not coloured:
            continue
        nearest = min(
            coloured,
            key=lambda slot: sum(
                (int(slot["rgb"][index]) - target[index]) ** 2 for index in range(3)
            ),
        )
        selected = next(
            (
                item
                for item in positions
                if int(item.get("wheel_index", 0)) == int(wheel_index)
                and round(float(item.get("start_level_position", 0)))
                == int(nearest["position"])
            ),
            None,
        )
        if selected is None:
            continue
        start = int(selected.get("start_level", 0))
        end = int(selected.get("end_level", start))
        return max(0, min(255, round((start + end) / 2)))
    return None
