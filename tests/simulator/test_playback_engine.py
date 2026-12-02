"""Tests déterministes du moteur temporel."""

from pathlib import Path

import pytest

from simulator.backend.playback_engine import PlaybackEngine
from simulator.backend.scene_adapter import AdaptedScene, SceneAdapter
from simulator.backend.schemas import PlaybackStatus


def test_playback_engine_interpolates_intensity_colour_and_strobe(
    tmp_path: Path,
) -> None:
    """La frame à mi-course interpole toutes les données XML connues."""

    engine = PlaybackEngine(_adapted_macro(tmp_path))

    frame = engine.evaluate(2.0, bpm=120)

    assert frame.time_seconds == pytest.approx(1.0)
    assert frame.beat_number == 3
    assert len(frame.fixtures) == 12
    assert all(fixture.dimmer == pytest.approx(0.5) for fixture in frame.fixtures)
    assert all(fixture.colour_rgb == (128, 0, 128) for fixture in frame.fixtures)
    assert all(fixture.strobe_hz == pytest.approx(5.0) for fixture in frame.fixtures)


def test_playback_engine_transport_and_loop_are_deterministic(tmp_path: Path) -> None:
    """Seek, stop et boucle normalisent la position selon la durée de la macro."""

    engine = PlaybackEngine(_adapted_macro(tmp_path))

    assert engine.play(loop=True).loop is True
    assert engine.seek(5).position_beats == 1
    assert engine.play(speed=2).speed == 2
    assert engine.advance(0.5, bpm=120).position_beats == pytest.approx(3)
    assert engine.stop().position_beats == 0
    with pytest.raises(ValueError, match="BPM"):
        engine.evaluate(0, bpm=0)


def test_play_restarts_from_zero_after_reaching_the_end(tmp_path: Path) -> None:
    """Lecture relance une macro terminée sans imposer un nouveau chargement."""

    engine = PlaybackEngine(_adapted_macro(tmp_path))
    engine.seek(engine.duration_beats)

    state = engine.play()

    assert state.position_beats == 0
    assert state.status is PlaybackStatus.PLAYING


def test_playback_engine_exposes_the_active_gobo_index(tmp_path: Path) -> None:
    optional = (
        '<Position><MovementBlock xleft="0" xright="4" pattern="Circle" '
        'width="0" height="0" offset_x="128" offset_y="64" round_angle="0" '
        'offset_angle="0" period_time="8000" frequency_x="1" frequency_y="1" '
        'phase_x="0" phase_y="0" type="Loop" direction="Forward"/></Position>'
        "<Rotate/>"
        '<Gobo><GoboBlock xleft="0" goboindex="10" xright="2"/>'
        '<GoboBlock xleft="2" goboindex="20" xright="4"/></Gobo>'
    )
    engine = PlaybackEngine(_adapted_macro(tmp_path, optional))

    assert {fixture.gobo_index for fixture in engine.evaluate(1, 120).fixtures} == {
        10
    }
    assert {fixture.gobo_index for fixture in engine.evaluate(3, 120).fixtures} == {
        20
    }


def test_rotate_block_activates_prism_and_interpolates_its_speed(
    tmp_path: Path,
) -> None:
    optional = (
        "<Position/>"
        '<Rotate><RotateBlock xleft="1" rotateleft="0.2" '
        'xright="3" rotateright="0.8"/></Rotate>'
        "<Gobo/>"
    )
    engine = PlaybackEngine(_adapted_macro(tmp_path, optional))

    before = engine.evaluate(0, 120).fixtures
    middle = engine.evaluate(2, 120).fixtures

    assert all(not fixture.prism_enabled for fixture in before)
    assert all(fixture.rotate_speed == 0 for fixture in before)
    assert all(fixture.prism_enabled for fixture in middle)
    assert all(fixture.rotate_speed == pytest.approx(0.5) for fixture in middle)


def test_playback_returns_to_zero_and_stops_at_the_end(tmp_path: Path) -> None:
    """Une lecture non bouclée replace immédiatement la timeline au début."""

    engine = PlaybackEngine(_adapted_macro(tmp_path))
    engine.play(loop=False)

    state = engine.advance(2, bpm=120)

    assert state.position_beats == 0
    assert state.status is PlaybackStatus.STOPPED


def test_loop_crosses_the_end_without_stopping(tmp_path: Path) -> None:
    """Une boucle reste en lecture et normalise sa position après la fin."""

    engine = PlaybackEngine(_adapted_macro(tmp_path))
    engine.play(loop=True)

    state = engine.advance(2.5, bpm=120)

    assert state.position_beats == pytest.approx(1)
    assert state.status is PlaybackStatus.PLAYING
    assert state.loop is True
    assert engine.movement_position_beats == pytest.approx(5)


def test_loop_keeps_a_continuous_motor_phase(tmp_path: Path) -> None:
    """La timeline reboucle sans remettre la phase PAN/TILT à zéro."""

    movement = """<Position><MovementBlock xleft="0" xright="4" pattern="Square" width="35" height="50" offset_x="170" offset_y="52" round_angle="0" offset_angle="0" period_time="6000" frequency_x="2" frequency_y="3" phase_x="90" phase_y="0" type="Loop" relative="0" direction="Forward"/></Position>"""
    engine = PlaybackEngine(_adapted_macro(tmp_path, movement))
    engine.play(loop=True)
    engine.advance(2.5, bpm=120)

    continuous = next(
        fixture
        for fixture in engine.evaluate(
            engine.state.position_beats,
            bpm=120,
            movement_time_beats=engine.movement_position_beats,
        ).fixtures
        if fixture.fixture_id == "mh-1"
    )
    reset = next(
        fixture
        for fixture in engine.evaluate(engine.state.position_beats, bpm=120).fixtures
        if fixture.fixture_id == "mh-1"
    )

    assert engine.state.position_beats == pytest.approx(1)
    assert (continuous.pan, continuous.tilt) != pytest.approx((reset.pan, reset.tilt))


def test_playback_engine_animates_circle_pan_and_tilt(tmp_path: Path) -> None:
    """Un cercle Pioneer déplace réellement la tête selon sa période."""

    movement = """<Position><MovementBlock xleft="0" xright="40" pattern="Circle" width="60" height="40" offset_x="64" offset_y="64" round_angle="0" offset_angle="0" period_time="8000" frequency_x="1" frequency_y="1" phase_x="0" phase_y="90" type="Loop" direction="Forward"/></Position>"""
    engine = PlaybackEngine(_adapted_macro(tmp_path, movement))

    start = next(
        fixture
        for fixture in engine.evaluate(0, bpm=120).fixtures
        if fixture.fixture_id == "mh-1"
    )
    quarter_cycle = next(
        fixture
        for fixture in engine.evaluate(4, bpm=120).fixtures
        if fixture.fixture_id == "mh-1"
    )

    assert (start.pan, start.tilt) == pytest.approx((74, 102))
    assert (quarter_cycle.pan, quarter_cycle.tilt) == pytest.approx((125.428571, 62))


def test_playback_engine_animates_backward_square(tmp_path: Path) -> None:
    """Le motif Square parcourt son périmètre dans le sens demandé."""

    movement = """<Position><MovementBlock xleft="0" xright="32" pattern="Square" width="35" height="50" offset_x="170" offset_y="52" round_angle="0" offset_angle="160" period_time="6000" frequency_x="2" frequency_y="3" phase_x="90" phase_y="0" type="Loop" relative="0" direction="Backward"/></Position>"""
    engine = PlaybackEngine(_adapted_macro(tmp_path, movement))

    positions = [
        next(
            fixture
            for fixture in engine.evaluate(time, bpm=120).fixtures
            if fixture.fixture_id == "mh-1"
        )
        for time in (0, 1.5, 3)
    ]

    assert len({(position.pan, position.tilt) for position in positions}) == 3
    assert all(150 <= position.pan <= 210 for position in positions)
    assert all(0 <= position.tilt <= 100 for position in positions)


@pytest.mark.parametrize("pattern", ["Diamond", "Line", "Line2", "Lissajous"])
def test_playback_engine_animates_all_observed_pioneer_patterns(
    tmp_path: Path,
    pattern: str,
) -> None:
    movement = f"""<Position><MovementBlock xleft="0" xright="32" pattern="{pattern}" width="44" height="44" offset_x="64" offset_y="64" round_angle="25" offset_angle="40" period_time="6000" frequency_x="2" frequency_y="3" phase_x="90" phase_y="0" type="Loop" direction="Forward"/></Position>"""
    engine = PlaybackEngine(_adapted_macro(tmp_path, movement))

    positions = [
        next(
            fixture
            for fixture in engine.evaluate(time, bpm=120).fixtures
            if fixture.fixture_id == "mh-1"
        )
        for time in (0, 1, 2, 3)
    ]

    assert len({(position.pan, position.tilt) for position in positions}) > 1


def _macro_xml() -> str:
    return """<LightingEditModel ver="1.0"><Brightness><PointBlock xleft="0" xright="4"><Point x="0" y="0" type="1"/><Point x="4" y="1" type="3"/></PointBlock></Brightness><Colour><ColourBlock xleft="0" colourleft="-65536" xright="4" colourright="-16776961"/></Colour><Strobe><StrobeBlock xleft="0" strobeleft="0" xright="4" stroberight="1"/></Strobe></LightingEditModel>"""


def _adapted_macro(tmp_path: Path, optional_components: str = "") -> AdaptedScene:
    source = tmp_path / "100020-Test"
    source.mkdir()
    for fixture_type in ("Moving Head", "Par Light", "Bar Light"):
        for index in range(1, 5):
            (source / f"{index}-{fixture_type} {index}").write_text(
                _macro_xml().replace(
                    "</LightingEditModel>",
                    f"{optional_components}</LightingEditModel>",
                ),
                encoding="utf-8",
            )
    return SceneAdapter().load(source)
