"""Drafts of jobs in their folders: written whole, read back, and taken away."""

import dataclasses
import logging
from pathlib import Path

import pytest

from lamplighter.app.job_drafts import (
    DRAFTS_FOLDER,
    StoredDraft,
    draft_folder,
    draft_hash,
    is_draft_id,
    read_draft,
    read_drafts,
    remove_draft,
    write_draft,
)
from tests.schedule_kit import job

DRAFT = StoredDraft(
    "draft-1",
    "2026-12-17T09:00:00.000Z",
    job("tidy", every_minutes=30),
    "Pacific/Auckland",
    None,
    "tidy-ok",
)


def test_a_draft_reads_back_as_written(tmp_path: Path) -> None:
    write_draft(tmp_path, DRAFT)
    assert read_draft(tmp_path, "draft-1") == DRAFT
    changed = dataclasses.replace(DRAFT, replaces="a" * 64, check=None)
    write_draft(tmp_path, changed)
    assert read_draft(tmp_path, "draft-1") == changed


def test_drafts_are_listed_oldest_first(tmp_path: Path) -> None:
    later = dataclasses.replace(
        DRAFT, draft_id="a-later", made_at="2026-12-18T09:00:00.000Z"
    )
    write_draft(tmp_path, later)
    write_draft(tmp_path, DRAFT)
    assert [one.draft_id for one in read_drafts(tmp_path)] == ["draft-1", "a-later"]
    assert read_drafts(tmp_path / "nothing") == ()


@pytest.mark.parametrize("text", ["../keep", "", "Draft", ".gone-draft-1", "a" * 65])
def test_an_id_that_is_no_draft_s_names_none(tmp_path: Path, text: str) -> None:
    assert not is_draft_id(text)
    assert read_draft(tmp_path, text) is None


def test_a_file_the_service_did_not_write_is_no_draft_and_is_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_draft(tmp_path, DRAFT)
    (draft_folder(tmp_path, "draft-1") / "draft.json").write_text('{"v": 2}')
    with caplog.at_level(logging.WARNING):
        assert read_draft(tmp_path, "draft-1") is None
        assert read_drafts(tmp_path) == ()
    assert "draft-1 is not one the service wrote" in caplog.text


def test_a_draft_under_another_id_s_folder_is_no_draft(tmp_path: Path) -> None:
    write_draft(tmp_path, DRAFT)
    folder = draft_folder(tmp_path, "draft-1")
    folder.rename(folder.with_name("draft-2"))
    assert read_draft(tmp_path, "draft-2") is None


def test_a_removed_draft_is_gone_and_so_is_one_a_kill_left_half_removed(
    tmp_path: Path,
) -> None:
    write_draft(tmp_path, DRAFT)
    left = tmp_path / DRAFTS_FOLDER / ".gone-old"
    (left / "checks").mkdir(parents=True)
    remove_draft(tmp_path, "draft-1")
    assert list((tmp_path / DRAFTS_FOLDER).iterdir()) == []
    remove_draft(tmp_path, "draft-1")


def test_the_hash_moves_with_the_draft_and_its_check() -> None:
    first = draft_hash(DRAFT, {"check_hash": "a"})
    assert draft_hash(DRAFT, {"check_hash": "b"}) != first
    assert (
        draft_hash(dataclasses.replace(DRAFT, made_at="x"), {"check_hash": "a"})
        != first
    )
    assert draft_hash(DRAFT, {"check_hash": "a"}) == first
