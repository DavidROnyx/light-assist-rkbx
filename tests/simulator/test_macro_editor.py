"""Tests du contrat XML ↔ éditeur de macros."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from simulator.backend.macro_editor import (
    GoboBlockPayload,
    MacroEditorCodec,
    MovementBlockPayload,
    MovementPresetRequest,
    RotateBlockPayload,
    convert_movement_preset,
)

XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<LightingEditModel ver="1.0">
  <Brightness><PointBlock xleft="0" xright="8.0000000000000001">
    <Point x="0" y="0" type="1"/><Point x="4.0" y="0.5" type="2"/>
    <Point x="8.0000000000000001" y="1" type="3"/>
  </PointBlock></Brightness>
  <Colour><ColourBlock xleft="1" colourleft="-65536"
    xright="3" colourright="-16776961"/></Colour>
  <Strobe><StrobeBlock xleft="4" strobeleft="0.7" xright="5" stroberight="1"/></Strobe>
  <Position><MovementBlock xleft="0" xright="8" pattern="Squar"
    width="20" height="30" offset_x="127" offset_y="127" round_angle="0"
    offset_angle="0" period_time="2000" frequency_x="2" frequency_y="3"
    phase_x="90" phase_y="0" type="0" direction="0"/></Position>
</LightingEditModel>"""


def test_codec_transposes_existing_xml_and_preserves_unedited_tracks(
    tmp_path: Path,
) -> None:
    path = tmp_path / "11-Moving Head 1"
    path.write_bytes(XML)
    codec = MacroEditorCodec()

    document = codec.read(path, "mh-1")

    assert document.duration == "8.0000000000000001"
    assert document.brightness[1].x == "4.0"
    assert document.colours[0].colourleft == -65536
    assert document.has_position is True
    assert document.movements[0].pattern == "Squar"

    document.colours[0].xleft = "2.25"
    document.movements[0].width = 42
    saved = codec.write(path, document)

    assert saved.colours[0].xleft == "2.25"
    payload = path.read_text(encoding="utf-8")
    assert 'pattern="Squar"' in payload
    assert 'type="0"' in payload
    assert 'width="42"' in payload
    assert 'xright="8.0000000000000001"' in payload


def test_codec_transposes_rotate_and_gobo_tracks(tmp_path: Path) -> None:
    path = tmp_path / "11-Moving Head 1"
    payload = XML.replace(
        b"</Position>",
        b"""</Position>
  <Rotate><RotateBlock xleft="1" rotateleft="0.2"
    xright="7" rotateright="0.8"/></Rotate>
  <Gobo><GoboBlock xleft="2" goboindex="6" xright="5"/></Gobo>""",
    )
    path.write_bytes(payload)
    codec = MacroEditorCodec()

    document = codec.read(path, "mh-1")
    document.rotations[0].rotateleft = "0.3"
    document.gobos[0].goboindex = 10
    saved = codec.write(path, document)

    assert saved.rotations[0].rotateleft == "0.3"
    assert saved.gobos[0].goboindex == 10


def test_document_rejects_invalid_timeline_values(tmp_path: Path) -> None:
    path = tmp_path / "fixture"
    path.write_bytes(XML)
    document = MacroEditorCodec().read(path, "mh-1")
    payload = document.model_dump(by_alias=True)
    payload["brightness"][1]["y"] = "1.5"

    with pytest.raises(ValidationError, match="luminosité"):
        type(document).model_validate(payload)


def test_document_rejects_a_block_beyond_duration(tmp_path: Path) -> None:
    path = tmp_path / "fixture"
    path.write_bytes(XML)
    document = MacroEditorCodec().read(path, "mh-1")
    payload = document.model_dump(by_alias=True)
    payload["colours"][0]["xright"] = "9"

    with pytest.raises(ValidationError, match="fin de la macro"):
        type(document).model_validate(payload)


@pytest.mark.parametrize(
    ("preset", "expected"),
    [
        ("Circle", ("Circle", 1, 1, 0, 90, 40)),
        ("Line", ("Line", 1, 1, 0, 0, 0)),
        ("Square", ("Square", 1, 1, 0, 90, 40)),
        ("Diamond", ("Diamond", 1, 1, 0, 90, 40)),
        ("Lissajous", ("Lissajous", 2, 3, 90, 0, 40)),
    ],
)
def test_movement_presets_compile_to_complete_rekordbox_blocks(
    preset: str,
    expected: tuple[str, int, int, int, int, int],
) -> None:
    block = MovementBlockPayload(
        xleft="1",
        xright="7",
        pattern="Unknown",
        width=60,
        height=40,
        offset_x=110,
        offset_y=130,
        round_angle=15,
        offset_angle=20,
        period_time=2400,
        frequency_x=7,
        frequency_y=8,
        phase_x=12,
        phase_y=34,
        type="Legacy",
        direction="Backward",
    )

    converted = convert_movement_preset(
        MovementPresetRequest(preset=preset, block=block)
    )

    assert (
        converted.pattern,
        converted.frequency_x,
        converted.frequency_y,
        converted.phase_x,
        converted.phase_y,
        converted.height,
    ) == expected
    assert converted.xleft == "1"
    assert converted.xright == "7"
    assert converted.offset_x == 110
    assert converted.direction == "Backward"
    assert converted.movement_type == "Loop"


def test_codec_creates_missing_optional_tracks_in_rekordbox_order(
    tmp_path: Path,
) -> None:
    path = tmp_path / "fixture"
    without_optional_tracks = XML.replace(
        b'  <Position><MovementBlock xleft="0" xright="8" pattern="Squar"\n'
        b'    width="20" height="30" offset_x="127" offset_y="127" round_angle="0"\n'
        b'    offset_angle="0" period_time="2000" frequency_x="2" frequency_y="3"\n'
        b'    phase_x="90" phase_y="0" type="0" direction="0"/></Position>\n',
        b"",
    )
    path.write_bytes(without_optional_tracks)
    codec = MacroEditorCodec()
    document = codec.read(path, "mh-1")
    assert document.has_position is False

    document.movements.append(
        convert_movement_preset(
            MovementPresetRequest(
                preset="Lissajous",
                block=MovementBlockPayload(
                    xleft="0",
                    xright="8",
                    pattern="Circle",
                    width=50,
                    height=50,
                    offset_x=127,
                    offset_y=127,
                    round_angle=0,
                    offset_angle=0,
                    period_time=2000,
                    frequency_x=1,
                    frequency_y=1,
                    phase_x=0,
                    phase_y=90,
                    type="Loop",
                    direction="Forward",
                ),
            )
        )
    )
    document.rotations.append(
        RotateBlockPayload(xleft="0", xright="8", rotateleft="0.2", rotateright="0.8")
    )
    document.gobos.append(GoboBlockPayload(xleft="0", xright="8", goboindex=4))

    saved = codec.write(path, document)
    payload = path.read_text(encoding="utf-8")

    assert saved.has_position is True
    assert saved.has_rotate is True
    assert saved.has_gobo is True
    assert (
        payload.index("<Position>")
        < payload.index("<Rotate>")
        < payload.index("<Gobo>")
    )
    assert 'pattern="Lissajous"' in payload
    assert 'frequency_x="2"' in payload
    assert 'frequency_y="3"' in payload


def test_movement_preset_repairs_a_legacy_zero_period() -> None:
    block = MovementBlockPayload(
        xleft="0",
        xright="4",
        pattern="Circle",
        width=50,
        height=50,
        offset_x=127,
        offset_y=127,
        round_angle=0,
        offset_angle=0,
        period_time=0,
        frequency_x=1,
        frequency_y=1,
        phase_x=0,
        phase_y=90,
        type="0",
        direction="0",
    )

    converted = convert_movement_preset(
        MovementPresetRequest(preset="Circle", block=block)
    )

    assert converted.period_time == 2000
