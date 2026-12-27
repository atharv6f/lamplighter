"""Pausing all work through the link: the switch, its time, and who is told."""

from pathlib import Path

from lamplighter.app.link.wire_pause_work import PauseWorkParts
from lamplighter.app.owner import Owner
from lamplighter.ports import Failure
from tests.link.settings_kit import KeptSettings, settings_parts
from tests.link.version_kit import VersionLink, version_link

PAUSED = Owner(paused_since="2026-11-25T18:00:00.000Z")


def link_on(
    tmp_path: Path, owner: Owner, kept: KeptSettings, told: list[str | None]
) -> VersionLink:
    """Give a link on `owner`. `told` gets what is held as the workers are told."""
    settings = settings_parts(kept, owner)
    parts = PauseWorkParts(lambda: told.append(settings.held.get().paused_since))
    return version_link(tmp_path, settings=settings, more=[parts])


def test_a_pause_is_saved_and_held_before_the_workers_are_told(tmp_path: Path) -> None:
    kept, told = KeptSettings(), list[str | None]()
    link = link_on(tmp_path, Owner(zone="Asia/Tokyo"), kept, told)
    assert link.act("work.pause") == {"at_pos": 0}
    # Since the link's clock read, with your other settings as they were.
    since = "2026-11-26T07:35:12.345Z"
    assert kept.written == [Owner(zone="Asia/Tokyo", paused_since=since)]
    assert link.context.settings.held.get() == kept.written[0]
    assert told == [since]


def test_a_resume_is_saved_and_held_before_the_workers_are_told(tmp_path: Path) -> None:
    kept, told = KeptSettings(), list[str | None]()
    link = link_on(tmp_path, PAUSED, kept, told)
    assert link.act("work.resume") == {"at_pos": 0}
    assert kept.written == [Owner()]
    assert link.context.settings.held.get() == Owner()
    assert told == [None]


def test_asked_for_as_it_is_already_it_changes_nothing(tmp_path: Path) -> None:
    kept, told = KeptSettings(), list[str | None]()
    assert link_on(tmp_path, PAUSED, kept, told).act("work.pause") == {"at_pos": 0}
    going = link_on(tmp_path / "going", Owner(), kept, told)
    assert going.act("work.resume") == {"at_pos": 0}
    assert (kept.written, told) == ([], [])


def test_a_pause_the_drive_refuses_holds_nothing(tmp_path: Path) -> None:
    full = Failure(kind="unavailable", effect="none", message="made-up", source="test")
    kept, told = KeptSettings(refuse=full), list[str | None]()
    link = link_on(tmp_path, Owner(), kept, told)
    assert isinstance(link.act("work.pause"), Failure)
    assert link.context.settings.held.get() == Owner()
    assert told == []
