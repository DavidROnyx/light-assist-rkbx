"""Tests de l'adaptation entre LightingScene et rig virtuel."""

from pathlib import Path

from simulator.backend.scene_adapter import SceneAdapter
from simulator.backend.schemas import FixtureType


def test_scene_adapter_loads_macro_through_core_parser_and_creates_twelve_fixtures(
    tmp_path: Path,
) -> None:
    """Le rig initial contient quatre fixtures de chacun des trois types."""

    source = tmp_path / "100020-Test"
    source.mkdir()
    for fixture_type in ("Moving Head", "Par Light", "Bar Light"):
        for index in range(1, 5):
            (source / f"{index}-{fixture_type} {index}").write_text(
                _macro_xml(), encoding="utf-8"
            )

    adapted = SceneAdapter().load(source)

    assert adapted.scene.duration == 4
    assert len(adapted.fixtures) == 12
    assert (
        sum(item.fixture_type is FixtureType.MOVING_HEAD for item in adapted.fixtures)
        == 4
    )
    assert sum(item.fixture_type is FixtureType.PAR for item in adapted.fixtures) == 4
    assert sum(item.fixture_type is FixtureType.BAR for item in adapted.fixtures) == 4


def test_scene_adapter_maps_standard_and_simple_variants_to_distinct_keys(
    tmp_path: Path,
) -> None:
    source = tmp_path / "100020-Test"
    source.mkdir()
    for filename in (
        "1-Par Light 1",
        "2-Par Light 2",
        "101-Par Light 1 (Simple)",
        "102-Par Light 2 (Simple)",
    ):
        (source / filename).write_text(_macro_xml(), encoding="utf-8")

    adapted = SceneAdapter().load(source)
    sources = {
        fixture.definition.fixture_id: fixture.source_path.name
        for fixture in adapted.fixture_scenes
        if fixture.source_path is not None
    }

    assert sources == {
        "par-1": "1-Par Light 1",
        "par-2": "2-Par Light 2",
        "par-1-simple": "101-Par Light 1 (Simple)",
        "par-2-simple": "102-Par Light 2 (Simple)",
    }


def test_scene_adapter_maps_the_single_mirrorball(tmp_path: Path) -> None:
    source = tmp_path / "100020-Test"
    source.mkdir()
    (source / "16-Mirrorball Spot").write_text(_macro_xml(), encoding="utf-8")

    adapted = SceneAdapter().load(source)

    assert len(adapted.fixture_scenes) == 1
    fixture = adapted.fixture_scenes[0]
    assert fixture.definition.fixture_id == "mirrorball-1"
    assert fixture.definition.fixture_type is FixtureType.MIRRORBALL


def test_scene_adapter_maps_effect_and_laser_macro_sources(tmp_path: Path) -> None:
    source = tmp_path / "100020-Test"
    source.mkdir()
    for filename in ("17-Effect 1", "18-Effect 2", "19-Laser"):
        (source / filename).write_text(_macro_xml(), encoding="utf-8")

    adapted = SceneAdapter().load(source)

    assert [fixture.definition.fixture_id for fixture in adapted.fixture_scenes] == [
        "effect-1",
        "effect-2",
        "laser-1",
    ]


def test_scene_adapter_maps_pioneer_strobe_to_its_single_logical_fixture(
    tmp_path: Path,
) -> None:
    source = tmp_path / "100020-Test"
    source.mkdir()
    (source / "15-Strobe").write_text(_macro_xml(), encoding="utf-8")

    adapted = SceneAdapter().load(source)

    assert [fixture.definition.fixture_id for fixture in adapted.fixture_scenes] == [
        "strobe-1",
    ]
    assert all(
        fixture.definition.fixture_type is FixtureType.STROBE
        for fixture in adapted.fixture_scenes
    )
    assert all(
        fixture.source_path is not None and fixture.source_path.name == "15-Strobe"
        for fixture in adapted.fixture_scenes
    )


def _macro_xml() -> str:
    return """<LightingEditModel ver="1.0"><Brightness><PointBlock xleft="0" xright="4"><Point x="0" y="0" type="1"/><Point x="4" y="1" type="3"/></PointBlock></Brightness><Colour><ColourBlock xleft="0" colourleft="-65536" xright="4" colourright="-16776961"/></Colour><Strobe><StrobeBlock xleft="0" strobeleft="0" xright="4" stroberight="1"/></Strobe></LightingEditModel>"""
