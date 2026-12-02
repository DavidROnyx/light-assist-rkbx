"""Tests des règles temps réel et de sécurité du moteur DMX."""

from __future__ import annotations

from simulator.backend.dmx.engine import DmxOutputEngine
from simulator.backend.dmx.models import PatchEntry, PatchProfile
from simulator.backend.dmx.universe import DmxUniverse
from simulator.backend.schemas import (
    FixtureState,
    FixtureType,
    PlaybackStatus,
    SceneFrame,
)


def test_worker_repeats_latest_frame_then_blackouts_after_timeout() -> None:
    mapper = FakeMapper()
    transport = FakeTransport()
    engine = DmxOutputEngine(
        mapper,  # type: ignore[arg-type]
        _patch(),
        transport,
        frame_timeout=2,
    )
    transport.connect()
    frame = _frame()

    engine.submit(frame)
    submitted_at = engine._latest_frame_at  # noqa: SLF001
    assert submitted_at is not None
    engine._tick(submitted_at + 1)  # noqa: SLF001
    engine._tick(submitted_at + 3)  # noqa: SLF001

    assert mapper.frames == [frame]
    assert transport.sent[0][0].get(1) == 200
    assert transport.sent[1][0].get(1) == 0
    assert engine.universe_snapshots()[0][0] == 0
    assert engine.status().frames_sent == 2
    assert engine.status().output_active is False


def test_stop_always_sends_blackout_and_disconnects() -> None:
    transport = FakeTransport()
    engine = DmxOutputEngine(
        FakeMapper(),  # type: ignore[arg-type]
        _patch(),
        transport,
    )
    transport.connect()

    engine.stop()

    assert transport.blackouts == [{0}]
    assert engine.universe_snapshots()[0] == bytes(512)
    assert transport.connected is False


def test_stopped_playback_frame_is_sent_as_blackout() -> None:
    mapper = FakeMapper()
    transport = FakeTransport()
    engine = DmxOutputEngine(
        mapper,  # type: ignore[arg-type]
        _patch(),
        transport,
    )
    transport.connect()
    engine.submit(_frame(PlaybackStatus.STOPPED))
    submitted_at = engine._latest_frame_at  # noqa: SLF001

    assert submitted_at is not None
    engine._tick(submitted_at)  # noqa: SLF001

    assert mapper.frames == []
    assert not any(transport.sent[0][0].snapshot())


def test_direct_control_overrides_a_stopped_frame() -> None:
    transport = FakeTransport()
    engine = DmxOutputEngine(FakeMapper(), _patch(), transport)  # type: ignore[arg-type]
    transport.connect()
    engine.submit(_frame(PlaybackStatus.STOPPED))
    engine.set_direct_control(1, True, [{"dmx_ch": 1, "value_on": 123, "value_off": 0}])
    submitted_at = engine._latest_frame_at  # noqa: SLF001

    assert submitted_at is not None
    engine._tick(submitted_at)  # noqa: SLF001

    assert transport.sent[0][0].get(1) == 123
    assert engine.status().output_active is True


def test_most_recent_active_direct_control_wins_shared_channels() -> None:
    transport = FakeTransport()
    engine = DmxOutputEngine(FakeMapper(), _patch(), transport)  # type: ignore[arg-type]
    transport.connect()
    gobo1 = [{"dmx_ch": 1, "value_on": 110, "value_off": 0}]
    gobo2 = [{"dmx_ch": 1, "value_on": 30, "value_off": 0}]

    engine.set_direct_control(1, True, gobo1)
    engine.set_direct_control(2, True, gobo2)
    engine._tick(1)  # noqa: SLF001
    engine.set_direct_control(1, False, gobo1)
    engine._tick(2)  # noqa: SLF001
    engine.set_direct_control(1, True, gobo1)
    engine._tick(3)  # noqa: SLF001

    assert [frame[0].get(1) for frame in transport.sent] == [30, 30, 110]


def test_disabling_direct_control_restores_previous_layer() -> None:
    transport = FakeTransport()
    engine = DmxOutputEngine(FakeMapper(), _patch(), transport)  # type: ignore[arg-type]
    transport.connect()
    gobo1 = [{"dmx_ch": 1, "value_on": 110, "value_off": 0}]
    gobo2 = [{"dmx_ch": 1, "value_on": 30, "value_off": 0}]

    engine.set_direct_control(2, True, gobo2)
    engine._tick(1)  # noqa: SLF001
    engine.set_direct_control(1, True, gobo1)
    engine._tick(2)  # noqa: SLF001
    engine.set_direct_control(1, False, gobo1)
    engine._tick(3)  # noqa: SLF001
    engine.set_direct_control(2, False, gobo2)
    engine._tick(4)  # noqa: SLF001

    assert [frame[0].get(1) for frame in transport.sent] == [30, 110, 30, 0]


class FakeMapper:
    def __init__(self) -> None:
        self.frames: list[SceneFrame] = []

    def map_frame(
        self,
        frame: SceneFrame,
        patch: PatchProfile,
    ) -> dict[int, DmxUniverse]:
        self.frames.append(frame)
        universe = DmxUniverse(0)
        universe.set(1, 200)
        return {0: universe}


class FakeTransport:
    def __init__(self) -> None:
        self.connected = False
        self.sent: list[dict[int, DmxUniverse]] = []
        self.blackouts: list[set[int]] = []

    def connect(self) -> None:
        self.connected = True

    def send(self, universes: dict[int, DmxUniverse]) -> int:
        self.sent.append(universes)
        return 512 * len(universes)

    def blackout(self, universe_numbers: set[int]) -> int:
        self.blackouts.append(universe_numbers)
        return 512 * len(universe_numbers)

    def disconnect(self) -> None:
        self.connected = False


def _patch() -> PatchProfile:
    return PatchProfile(
        entries=(
            PatchEntry(
                entry_id="par",
                fixture_id="par-1",
                profile_id="generic/par",
                mode="1ch",
                universe=0,
                address=1,
                channel_count=1,
            ),
        )
    )


def _frame(status: PlaybackStatus = PlaybackStatus.PLAYING) -> SceneFrame:
    return SceneFrame(
        time_beats=0,
        time_seconds=0,
        beat_number=0,
        fixtures=(
            FixtureState(
                fixture_id="par-1",
                fixture_type=FixtureType.PAR,
                dimmer=1,
                colour_rgb=(255, 0, 0),
                pan=0,
                tilt=0,
                strobe_hz=0,
                active=True,
            ),
        ),
        playback_status=status,
    )
