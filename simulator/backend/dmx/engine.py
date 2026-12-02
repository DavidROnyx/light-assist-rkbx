"""Worker temps réel indépendant de FastAPI et de la boucle graphique."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from time import monotonic
from typing import Protocol

from simulator.backend.dmx.mapper import DmxMapper
from simulator.backend.dmx.models import PatchProfile
from simulator.backend.dmx.universe import DmxUniverse
from simulator.backend.schemas import FixtureState, PlaybackStatus, SceneFrame


class DmxTransport(Protocol):
    @property
    def connected(self) -> bool: ...

    def connect(self) -> None: ...

    def send(self, universes: dict[int, DmxUniverse]) -> int: ...

    def blackout(self, universe_numbers: set[int]) -> int: ...

    def disconnect(self) -> None: ...


@dataclass(frozen=True, slots=True)
class DmxEngineStatus:
    running: bool
    connected: bool
    output_active: bool
    frames_sent: int
    frames_lost: int
    last_error: str | None
    last_frame_age: float | None


class DmxOutputEngine:
    """Émet la dernière frame à cadence stable et applique le timeout sécurité."""

    def __init__(
        self,
        mapper: DmxMapper,
        patch: PatchProfile,
        transport: DmxTransport,
        *,
        refresh_rate: int = 30,
        frame_timeout: float = 2.0,
    ) -> None:
        if refresh_rate < 1:
            raise ValueError("La cadence DMX doit être positive")
        if frame_timeout <= 0:
            raise ValueError("Le timeout DMX doit être positif")
        self.mapper = mapper
        self.patch = patch
        self.transport = transport
        self.refresh_rate = refresh_rate
        self.frame_timeout = frame_timeout
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._latest_frame: SceneFrame | None = None
        self._latest_frame_at: float | None = None
        self._frames_sent = 0
        self._frames_lost = 0
        self._last_error: str | None = None
        self._output_active = False
        self._last_universes: dict[int, bytes] = {}
        self._direct_overrides: dict[int, dict[int, int]] = {}
        self._moving_head_test: tuple[str, FixtureState] | None = None

    def start(self) -> None:
        if self.running:
            return
        self.transport.connect()
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="dmx-output",
            daemon=True,
        )
        self._thread.start()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def submit(self, frame: SceneFrame) -> None:
        with self._lock:
            self._latest_frame = frame
            self._latest_frame_at = monotonic()

    def set_direct_control(
        self, button: int, active: bool, assignments: list[dict[str, object]]
    ) -> None:
        """Applique les valeurs ON/OFF du Direct Control sur l'univers principal."""

        values: dict[int, int] = {}
        for assignment in assignments:
            value = int(assignment["value_on"])
            if value >= 0:
                values[int(assignment["dmx_ch"])] = value
        with self._lock:
            if active:
                # Réinsérer le bouton lui donne la priorité d'activation la
                # plus récente sur les canaux partagés.
                self._direct_overrides.pop(button, None)
                if values:
                    self._direct_overrides[button] = values
            else:
                # Retirer la couche révèle l'action active précédente ou la
                # frame de lecture sous-jacente.
                self._direct_overrides.pop(button, None)

    def set_moving_head_test(
        self, entry_id: str | None, state: FixtureState | None
    ) -> None:
        """Force une seule entrée physique après le rendu normal de la frame."""

        with self._lock:
            self._moving_head_test = (
                (entry_id, state)
                if entry_id is not None and state is not None
                else None
            )

    def blackout(self) -> None:
        with self._lock:
            self._latest_frame = None
            self._latest_frame_at = None
            self._output_active = False
            self._last_universes = {
                number: bytes(512) for number in self._universe_numbers()
            }
        self.transport.blackout(self._universe_numbers())

    def stop(self) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=max(1.0, 2 / self.refresh_rate))
        self._thread = None
        try:
            self.transport.blackout(self._universe_numbers())
        finally:
            self.transport.disconnect()
            with self._lock:
                self._output_active = False
                self._last_universes = {
                    number: bytes(512) for number in self._universe_numbers()
                }

    def status(self) -> DmxEngineStatus:
        now = monotonic()
        with self._lock:
            age = (
                now - self._latest_frame_at
                if self._latest_frame_at is not None
                else None
            )
            return DmxEngineStatus(
                running=self.running,
                connected=self.transport.connected,
                output_active=self._output_active,
                frames_sent=self._frames_sent,
                frames_lost=self._frames_lost,
                last_error=self._last_error,
                last_frame_age=age,
            )

    def universe_snapshots(self) -> dict[int, bytes]:
        """Retourne une copie atomique des derniers univers calculés."""

        with self._lock:
            return dict(self._last_universes)

    def _run(self) -> None:
        interval = 1 / self.refresh_rate
        deadline = monotonic()
        while not self._stop_event.is_set():
            now = monotonic()
            self._tick(now)
            deadline += interval
            delay = deadline - monotonic()
            if delay <= 0:
                with self._lock:
                    self._frames_lost += 1
                deadline = monotonic()
                continue
            self._stop_event.wait(delay)

    def _tick(self, now: float) -> None:
        with self._lock:
            frame = self._latest_frame
            frame_at = self._latest_frame_at
            direct_overrides = {
                button: dict(values)
                for button, values in self._direct_overrides.items()
            }
            moving_head_test = self._moving_head_test
        active = frame is not None and frame_at is not None
        active = active and now - frame_at <= self.frame_timeout
        active = active and frame.playback_status is not PlaybackStatus.STOPPED
        try:
            if active and frame is not None:
                universes = self.mapper.map_frame(frame, self.patch)
            else:
                universes = {
                    number: DmxUniverse(number) for number in self._universe_numbers()
                }
            if direct_overrides:
                universe = universes.setdefault(0, DmxUniverse(0))
                for button in direct_overrides:
                    for address, value in direct_overrides[button].items():
                        universe.set(address, value)
            if moving_head_test is not None:
                entry_id, test_state = moving_head_test
                entry = next(
                    (item for item in self.patch.entries if item.entry_id == entry_id),
                    None,
                )
                if entry is not None and entry.enabled:
                    test_frame = SceneFrame(
                        time_beats=0,
                        time_seconds=0,
                        beat_number=0,
                        fixtures=(test_state,),
                        playback_status=PlaybackStatus.PLAYING,
                    )
                    test_patch = PatchProfile(entries=(entry,))
                    test_mapper = getattr(
                        self.mapper,
                        "map_test_frame",
                        self.mapper.map_frame,
                    )
                    test_universes = test_mapper(test_frame, test_patch)
                    test_universe = test_universes.get(entry.universe)
                    if test_universe is not None:
                        universe = universes.setdefault(
                            entry.universe, DmxUniverse(entry.universe)
                        )
                        for address in range(entry.address, entry.last_address + 1):
                            universe.set(address, test_universe.get(address))
            snapshots = {
                number: universe.snapshot() for number, universe in universes.items()
            }
            self.transport.send(universes)
            with self._lock:
                self._last_universes = snapshots
                self._frames_sent += 1
                self._output_active = bool(
                    active or direct_overrides or moving_head_test is not None
                )
                self._last_error = None
        except (OSError, RuntimeError, ValueError) as error:
            with self._lock:
                self._frames_lost += 1
                self._output_active = False
                self._last_error = str(error)

    def _universe_numbers(self) -> set[int]:
        return {entry.universe for entry in self.patch.entries if entry.enabled}
