"""Référentiel canonique des 25 fixtures logiques Rekordbox."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel


class LogicalChannel(StrEnum):
    PAN = "PAN"
    TILT = "TILT"
    DIMMER = "DIMMER"
    COLOR = "COLOR"
    STROBE = "STROBE"
    ROTATE = "ROTATE"
    GOBO = "GOBO"


class FixtureCategory(StrEnum):
    BAR = "BAR"
    PAR = "PAR"
    MOVING_HEAD = "MH"
    MIRRORBALL = "MIRRORBALL"
    EFFECT = "EFFECT"
    STROBE = "STROBE"


class Fixture(BaseModel):
    fixture_id: str
    label: str
    category: FixtureCategory
    channels: frozenset[LogicalChannel]


@dataclass(frozen=True, slots=True)
class RekordboxFixture:
    number: int
    fixture: Fixture
    filename: str


_BASIC_CHANNELS = frozenset(
    {
        LogicalChannel.DIMMER,
        LogicalChannel.COLOR,
        LogicalChannel.STROBE,
    }
)
_MOVING_HEAD_CHANNELS = _BASIC_CHANNELS | {
    LogicalChannel.PAN,
    LogicalChannel.TILT,
    LogicalChannel.GOBO,
    LogicalChannel.ROTATE,
}


def _entry(
    number: int,
    fixture_id: str,
    label: str,
    category: FixtureCategory,
    filename: str,
    channels: frozenset[LogicalChannel] = _BASIC_CHANNELS,
) -> RekordboxFixture:
    return RekordboxFixture(
        number=number,
        fixture=Fixture(
            fixture_id=fixture_id,
            label=label,
            category=category,
            channels=channels,
        ),
        filename=f"{number}-{filename}",
    )


REKORDBOX_FIXTURES: tuple[RekordboxFixture, ...] = (
    *(
        _entry(
            index,
            f"par-{index}",
            f"PAR {index}",
            FixtureCategory.PAR,
            f"Par Light {index}",
        )
        for index in range(1, 5)
    ),
    *(
        _entry(
            index + 4,
            f"bar-{index}",
            f"BAR {index}",
            FixtureCategory.BAR,
            f"Bar Light {index}",
        )
        for index in range(1, 7)
    ),
    *(
        _entry(
            index + 10,
            f"mh-{index}",
            f"MH {index}",
            FixtureCategory.MOVING_HEAD,
            f"Moving Head {index}",
            _MOVING_HEAD_CHANNELS,
        )
        for index in range(1, 5)
    ),
    _entry(15, "strobe-1", "STROBE 1", FixtureCategory.STROBE, "Strobe"),
    _entry(16, "mirrorball-1", "SPOT", FixtureCategory.MIRRORBALL, "Mirrorball Spot"),
    _entry(17, "effect-1", "EFFECT 1", FixtureCategory.EFFECT, "Effect 1"),
    _entry(18, "effect-2", "EFFECT 2", FixtureCategory.EFFECT, "Effect 2"),
    _entry(19, "laser-1", "LASER", FixtureCategory.EFFECT, "Laser"),
    _entry(
        101, "par-1-simple", "PAR 1 (S)", FixtureCategory.PAR, "Par Light 1 (Simple)"
    ),
    _entry(
        102, "par-2-simple", "PAR 2 (S)", FixtureCategory.PAR, "Par Light 2 (Simple)"
    ),
    _entry(
        105, "bar-1-simple", "BAR 1 (S)", FixtureCategory.BAR, "Bar Light 1 (Simple)"
    ),
    _entry(
        106, "bar-2-simple", "BAR 2 (S)", FixtureCategory.BAR, "Bar Light 2 (Simple)"
    ),
    _entry(
        111,
        "mh-1-simple",
        "MH 1 (S)",
        FixtureCategory.MOVING_HEAD,
        "Moving Head 1 (Simple)",
        _MOVING_HEAD_CHANNELS,
    ),
    _entry(
        112,
        "mh-2-simple",
        "MH 2 (S)",
        FixtureCategory.MOVING_HEAD,
        "Moving Head 2 (Simple)",
        _MOVING_HEAD_CHANNELS,
    ),
)

_BY_ID = {entry.fixture.fixture_id: entry for entry in REKORDBOX_FIXTURES}


def rekordbox_fixture_catalog() -> tuple[Fixture, ...]:
    return tuple(entry.fixture for entry in REKORDBOX_FIXTURES)


def rekordbox_fixture(fixture_id: str) -> RekordboxFixture | None:
    return _BY_ID.get(fixture_id)


def rekordbox_fixture_id_from_label(label: str) -> str | None:
    """Convertit aussi les anciens libellés physiques MH 5/6 et BAR 5/6."""

    normalised = re.sub(r"\s+", " ", label.strip()).casefold()
    aliases = {
        "mh 5": "mh-1-simple",
        "mh 6": "mh-2-simple",
        "bar 5": "bar-1-simple",
        "bar 5 simple": "bar-1-simple",
        "bar 6": "bar-2-simple",
        "bar 6 simple": "bar-2-simple",
        "mirrorball 1": "mirrorball-1",
        "mball 1": "mirrorball-1",
        "ball 1": "mirrorball-1",
        "spot": "mirrorball-1",
        "laser 1": "laser-1",
    }
    if normalised in aliases:
        return aliases[normalised]
    return next(
        (
            entry.fixture.fixture_id
            for entry in REKORDBOX_FIXTURES
            if entry.fixture.label.casefold() == normalised
        ),
        None,
    )
