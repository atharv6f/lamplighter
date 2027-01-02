"""A clone's service that starts on a newer commit, and the settings it then uses."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.app import main as main_module
from lamplighter.app.code_revision import UNKNOWN
from lamplighter.app.draft_in_use import VersionStores, settings_in_use
from lamplighter.app.main import main
from lamplighter.app.updated_clone import SETTINGS_OF, clone_start
from lamplighter.ports import Failure, OverrideRow, rollout_state
from tests.config_kit import SKILL, made_up_record, settings_file, with_skill
from tests.rollout_kit import whole_rollout
from tests.settings_text import GOOD
from tests.test_draft_in_use import rows, stored, stores

OLD, NEW = "a" * 40, "c" * 40


def on(made: VersionStores, commit: str) -> VersionStores:
    return dataclasses.replace(made, revision=commit)


def started(made: VersionStores, store: Path) -> Failure | None:
    """Start as a service does, up to where it may begin its work."""
    version = clone_start(made, store)
    if version is None:
        return None
    assert not version.on_trial

    async def kept() -> Failure | None:
        return await version.keep()

    return asyncio.run(kept())


def reasons(made: VersionStores) -> list[str]:
    return [row.body.reason for row in rows(made) if isinstance(row, OverrideRow)]


def edit(made: VersionStores) -> None:
    """Change a setting of runs in the file, as a new version or you would."""
    text = made.settings.read_text()
    edited = text.replace("model_retries = 2", "model_retries = 1", 1)
    assert edited != text
    made.settings.write_text(edited)


def test_a_newer_commit_puts_its_settings_in_use_once(tmp_path: Path) -> None:
    made = on(stores(tmp_path), OLD)
    asyncio.run(settings_in_use(made, "Yours."))
    assert started(made, tmp_path) is None
    # They were in use already.
    assert reasons(made) == ["Yours."]
    edit(made)
    # You may be changing the file: the same commit starts on what is in use.
    assert started(made, tmp_path) is None
    assert started(on(made, f"{OLD}+dirty.{'1' * 12}"), tmp_path) is None
    assert reasons(made) == ["Yours."]
    newer = on(made, NEW)
    assert started(newer, tmp_path) is None
    assert started(newer, tmp_path) is None
    assert reasons(made) == ["Yours.", "Version cccccccc."]
    active = rollout_state(rows(made)).active
    assert active == asyncio.run(settings_in_use(made, "Again."))


def test_a_store_that_never_said_its_commit_counts_as_updated(tmp_path: Path) -> None:
    made = on(stores(tmp_path), NEW)
    asyncio.run(settings_in_use(made, "Yours."))
    edit(made)
    assert started(made, tmp_path) is None
    assert reasons(made) == ["Yours.", "Version cccccccc."]


def test_a_store_with_no_settings_in_use_gets_none(tmp_path: Path) -> None:
    made = on(stores(tmp_path), NEW)
    assert started(made, tmp_path) is None
    assert rows(made) == []


def test_a_clone_git_does_not_read_is_never_new(tmp_path: Path) -> None:
    assert clone_start(on(stores(tmp_path), UNKNOWN), tmp_path) is None


def test_settings_that_are_refused_end_the_start_and_are_tried_again(
    tmp_path: Path,
) -> None:
    made = on(stores(tmp_path), NEW)
    asyncio.run(settings_in_use(made, "Yours."))
    text = made.settings.read_text()
    made.settings.write_text("[[models]]\nname = 1\n")
    refused = started(made, tmp_path)
    assert refused is not None and "do not load" in refused.message
    assert not (tmp_path / SETTINGS_OF).exists()
    made.settings.write_text(text)
    assert started(made, tmp_path) is None
    assert (tmp_path / SETTINGS_OF).read_text() == f"{NEW}\n"


def test_a_mark_that_cannot_be_written_ends_the_start(tmp_path: Path) -> None:
    made = on(stores(tmp_path), NEW)
    refused = started(made, tmp_path / "no-such-folder")
    assert refused is not None and SETTINGS_OF in refused.message


def test_an_update_keeps_a_skill_that_a_promotion_still_owed(tmp_path: Path) -> None:
    made = on(stores(tmp_path), NEW)
    skill = made.own_dir / "skills" / "read-first" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text(SKILL)
    base = made_up_record(tmp_path)
    better = SKILL.replace("Read the whole", "Read every line", 1)
    old = stored(made, with_skill(base))
    promoted = stored(made, with_skill(base, text=better))
    for row in whole_rollout(promoted, old):
        asyncio.run(made.rollout.append(row))
    edit(made)
    assert started(made, tmp_path) is None
    assert skill.read_text() == better
    draft = asyncio.run(made.configs.get(rollout_state(rows(made)).active or ""))
    assert not isinstance(draft, Failure)
    assert "Read every line" in str(draft)


def test_the_check_an_update_makes_refuses_what_could_not_be_put_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    text = GOOD.replace('dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"', 1)
    settings = settings_file(tmp_path, text)
    command = ["--config", str(settings), "service", "check"]
    assert main(command) == 0
    capsys.readouterr()

    def refused(record: object) -> str:
        return "a made-up rule"

    monkeypatch.setattr(main_module, "why_refused", refused)
    assert main(command) == 1
    assert capsys.readouterr().err == "a made-up rule\n"
