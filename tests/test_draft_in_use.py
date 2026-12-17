"""Your draft put in use by hand, the writes a promotion owes, and who wrote what."""

import asyncio
from pathlib import Path

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryConfigStore, InMemoryRolloutLedger
from lamplighter.app.config import read_place
from lamplighter.app.config_record import refused_config
from lamplighter.app.draft_in_use import (
    VersionNow,
    VersionStores,
    draft_hash,
    put_in_use,
    version_now,
)
from lamplighter.app.part_sources import part_sources
from lamplighter.ports import Failure, JsonObject, OverrideRow, RolloutRow
from tests.config_kit import SKILL, made_up_record, settings_file, with_skill
from tests.fake_clock import FakeClock
from tests.rollout_kit import candidate, override

REVISION = "b" * 40


def stores(tmp_path: Path) -> VersionStores:
    settings = settings_file(tmp_path)
    return VersionStores(
        settings=settings,
        own_dir=Path(read_place(settings).own_dir),
        writes_done=tmp_path / "folder_written",
        configs=InMemoryConfigStore(refused_config),
        rollout=InMemoryRolloutLedger(),
        ids=CountingIds("row"),
        clock=FakeClock(),
        revision=REVISION,
    )


def stored(made: VersionStores, record: JsonObject) -> str:
    found = asyncio.run(made.configs.put(record))
    assert isinstance(found, str), found
    return found


def rows(made: VersionStores) -> list[RolloutRow]:
    found = asyncio.run(made.rollout.rows())
    assert not isinstance(found, Failure), found
    return list(found)


def now_of(made: VersionStores) -> VersionNow:
    found = asyncio.run(version_now(made))
    assert isinstance(found, VersionNow), found
    return found


def test_with_nothing_in_use_the_draft_is_read_and_none_is_active(
    tmp_path: Path,
) -> None:
    found = now_of(stores(tmp_path))
    assert found.active is None and found.state.active is None
    assert not isinstance(found.draft, str)


def test_the_draft_is_stored_and_put_in_use_by_your_override(tmp_path: Path) -> None:
    made = stores(tmp_path)
    draft = made_up_record(tmp_path / "draft")
    config_id = asyncio.run(put_in_use(made, draft, None, "Made-up reason."))
    assert isinstance(config_id, str)
    (row,) = rows(made)
    assert isinstance(row, OverrideRow)
    body = row.body
    assert (body.config, body.previous, body.reason) == (
        config_id,
        None,
        "Made-up reason.",
    )
    assert (body.approved_by.kind, row.code_revision) == ("you", REVISION)
    assert now_of(made).state.active == config_id


def test_an_override_of_a_config_no_longer_in_use_is_refused(tmp_path: Path) -> None:
    made = stores(tmp_path)
    first = stored(made, made_up_record(tmp_path / "first"))
    asyncio.run(made.rollout.append(override(first, None)))
    draft = with_skill(made_up_record(tmp_path / "draft"))
    # Read when nothing was in use; another row put `first` in use since.
    refused = asyncio.run(put_in_use(made, draft, None, "Made-up reason."))
    assert isinstance(refused, Failure) and refused.kind == "invalid_input"
    assert now_of(made).state.active == first


def test_the_draft_s_mark_moves_with_the_draft_and_with_the_config_in_use(
    tmp_path: Path,
) -> None:
    draft = made_up_record(tmp_path)
    other = with_skill(draft)
    assert draft_hash(draft, None) == draft_hash(draft, None)
    assert draft_hash(draft, None) != draft_hash(other, None)
    assert draft_hash(draft, None) != draft_hash(draft, "1" * 64)


def test_a_promotion_s_owed_skill_is_written_before_the_draft_is_read(
    tmp_path: Path,
) -> None:
    made = stores(tmp_path)
    first = made_up_record(tmp_path / "first")
    first_id = stored(made, first)
    promoted = with_skill(first, "read-first", SKILL)
    promoted_id = stored(made, promoted)
    asyncio.run(made.rollout.append(override(first_id, None)))
    # A candidate put in use by an override that names it owes its skill.
    asyncio.run(made.rollout.append(candidate(promoted_id, first_id)))
    asyncio.run(made.rollout.append(override(promoted_id, first_id, promoted_id)))
    found = now_of(made)
    assert not isinstance(found.draft, str)
    skills = found.draft.record["skills"]
    assert isinstance(skills, dict) and "read-first" in skills
    assert (made.own_dir / "skills" / "read-first" / "SKILL.md").read_text() == SKILL


def test_a_text_a_candidate_brought_in_is_the_model_s_and_others_are_yours(
    tmp_path: Path,
) -> None:
    made = stores(tmp_path)
    first = made_up_record(tmp_path / "first")
    first_id = stored(made, first)
    proposed = stored(made, with_skill(first, "read-first", SKILL))
    rows_now = [override(first_id, None), candidate(proposed, first_id)]
    sources = asyncio.run(part_sources(rows_now, made.configs))
    assert not isinstance(sources, Failure)
    assert sources.source("skill", "read-first", SKILL) == "model"
    assert sources.source("skill", "read-first", SKILL + "Edited.\n") == "you"
    assert sources.source("skill", "other", SKILL) == "you"
