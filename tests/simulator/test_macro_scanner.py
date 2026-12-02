"""Tests de l'inventaire des répertoires de macros Rekordbox."""

from pathlib import Path

from simulator.backend.macro_scanner import scan_macros


def test_scanner_detects_extensionless_fixtures_and_reports_invalid_files(
    tmp_path: Path,
) -> None:
    macro = tmp_path / "100020-Festival"
    macro.mkdir()
    for index in range(1, 12):
        (macro / f"{index}-Fixture {index}").write_text(_macro_xml(), encoding="utf-8")
    (macro / ".DS_Store").write_text("system", encoding="utf-8")
    (macro / "broken.xml").write_text("<broken", encoding="utf-8")
    (tmp_path / "loose.xml").write_text(_macro_xml(), encoding="utf-8")

    summaries = scan_macros(tmp_path)

    assert len(summaries) == 1
    summary = summaries[0]
    assert summary.macro_id == "100020"
    assert summary.fixture_count == 11
    assert summary.status == "incomplete"
    assert ".DS_Store" not in summary.fixture_files
    assert any("broken.xml: XML invalide" in warning for warning in summary.warnings)
    assert any("12 attendues" in warning for warning in summary.warnings)


def test_scanner_keeps_directory_without_valid_model_as_invalid(
    tmp_path: Path,
) -> None:
    macro = tmp_path / "bad-macro"
    macro.mkdir()
    (macro / "metadata").write_text("<NotLighting/>", encoding="utf-8")

    summary = scan_macros(tmp_path)[0]

    assert summary.fixture_count == 0
    assert summary.status == "invalid"
    assert any("racine XML inattendue" in warning for warning in summary.warnings)
    assert summary.warnings[-1] == "Aucun document LightingEditModel valide"


def test_scanner_classifies_pioneer_groups_and_phases(tmp_path: Path) -> None:
    standard = tmp_path / "5-HIGH INTRO1 WARM"
    club = tmp_path / "201-INTRO CLUB1"
    standard.mkdir()
    club.mkdir()
    (standard / "fixture").write_text(_macro_xml(), encoding="utf-8")
    (club / "fixture").write_text(_macro_xml(), encoding="utf-8")

    summaries = {summary.path.name: summary for summary in scan_macros(tmp_path)}

    high = summaries[standard.name]
    assert (high.intensity, high.mood, high.phase, high.group_key) == (
        "HIGH",
        "WARM",
        "INTRO1",
        "HIGH-WARM",
    )
    club_summary = summaries[club.name]
    assert (
        club_summary.intensity,
        club_summary.mood,
        club_summary.phase,
        club_summary.group_key,
    ) == ("", "CLUB1", "INTRO", "CLUB1")


def _macro_xml() -> str:
    return (
        '<LightingEditModel ver="1.0"><Brightness><PointBlock xleft="0" '
        'xright="4"><Point x="0" y="0" type="1"/></PointBlock></Brightness>'
        "<Colour/><Strobe/></LightingEditModel>"
    )
