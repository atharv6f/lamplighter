"""A job's draft over the link: listed, saved at its level, or thrown away."""

import dataclasses
import hashlib
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import FileLedger
from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.adapters.script_check import measured_path, write_measured
from lamplighter.adapters.sqlite import (
    SqliteChangeStore,
    SqliteEventLog,
    SqliteFindingStore,
    SqliteJobLedger,
    SqliteJobStore,
)
from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.job_drafts import (
    DRAFTS_FOLDER,
    StoredDraft,
    draft_checks,
    write_draft,
)
from lamplighter.app.link import JobsParts
from lamplighter.app.link.checks_parts import ChecksParts
from lamplighter.app.link.job_delete import JOB_RUNNING
from lamplighter.app.link.job_edit import (
    CHECK_TAKEN,
    DRAFT_GONE,
    ID_TAKEN,
    JOB_CHANGED,
    NOT_READY,
)
from lamplighter.app.link.jobs import job_list
from lamplighter.app.planted_cases import planted_folder
from lamplighter.core.occurrence_facts import facts_of
from lamplighter.ports import (
    Failure,
    NewEvent,
    SavedJob,
    ScheduledJob,
    SendLine,
    job_hash,
    job_json,
    sign_in_wait_reason,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    JobDiscardDraftParams,
    JobDraft,
    JobListParams,
    JobRemoveParams,
    JobSaveParams,
)
from scripts.made_up_jobs import jobs_in, set_jobs, write_jobs
from tests.fake_clock import FakeClock
from tests.ledger_kit import planted
from tests.link.act_kit import LIMIT, Linked, asked, linked, present, refused, run
from tests.saved_jobs_kit import job_saved, jobs_on
from tests.schedule_kit import NO_REPOS, utc
from tests.sqlite.helpers import opened

TEXT = """
zone = "UTC"

[[jobs]]
id = "notes"
times = ["07:30"]
brief = "Read my made-up notes."
max_steps = 20

[[jobs]]
id = "water"
every_minutes = 60
brief = "Remind me to drink water."
"""
SCRIPT = b"#!/bin/bash\n# strength: verifies\ntest -s total.txt\n"
SCRIPT_HASH = hashlib.sha256(SCRIPT).hexdigest()
HEAD = 'zone = "UTC"\n[[jobs]]\n'


def job_of(table: str) -> ScheduledJob:
    return jobs_in(f"{HEAD}{table}\n")[0]


NOTES, WATER = jobs_in(TEXT)


class Meddling(SqliteJobStore):
    """A job store that runs `meddle` once it has read the jobs, when it is set."""

    meddle: Callable[[], object] | None = None

    async def all(self) -> tuple[SavedJob, ...] | Failure:
        found = await super().all()
        if self.meddle is not None:
            meddle, self.meddle = self.meddle, None
            meddle()
        return found


@dataclass
class Edit:
    """A store of jobs, the bench's book, and a link with jobs and checks."""

    store: Path
    book: FileLedger
    connection: sqlite3.Connection
    ledger: SqliteJobLedger
    saved: Meddling
    link: Linked

    def jobs(self) -> tuple[ScheduledJob, ...]:
        return jobs_on(self.connection)

    def set(self, *jobs: ScheduledJob) -> None:
        """Make these the jobs, as another writer of the store would."""
        write_jobs(self.store.parent / "link", jobs)

    def hash_of(self, job_id: str) -> str:
        return job_hash(job_json(job_saved(self.connection, job_id)))

    def draft(
        self,
        job: ScheduledJob,
        replaces: str | None = None,
        draft_id: str = "draft-1",
        tried: bool = True,
    ) -> StoredDraft:
        """Write a draft of `job` whose check is drafted, and tried unless not."""
        name = f"{job.id}-ok"
        checks = draft_checks(self.store, draft_id)
        checks.mkdir(parents=True)
        (checks / f"{name}.sh").write_bytes(SCRIPT)
        (planted_folder(checks, name) / "a-case").mkdir(parents=True)
        if tried:
            row = planted()
            body = dataclasses.replace(row.body, check=name, check_hash=SCRIPT_HASH)
            row = dataclasses.replace(row, body=body)
            assert run(self.book.append(row)) is None
            write_measured(measured_path(checks, name), body, row.row_id)
        stored = StoredDraft(
            draft_id,
            "2026-12-17T09:00:00.000Z",
            dataclasses.replace(job, check=name),
            replaces,
            name,
        )
        write_draft(self.store, stored)
        return stored

    def listed(self) -> tuple[JobDraft, ...]:
        found = run(job_list(self.link.context, JobListParams()))
        assert not isinstance(found, Failure), found
        return found.drafts

    def save(self, draft_id: str = "draft-1", **more: Any) -> object:
        shown = more.pop("draft_hash", None) or self.listed()[0].draft_hash
        params = JobSaveParams(
            draft=draft_id,
            draft_hash=shown,
            request_id=more.pop("request", "r-1"),
            **more,
        )
        return self.link.act("job.save", params)

    def running(self, job: ScheduledJob) -> None:
        """Write a row of `job` the tick claimed, so a run of it is going on."""
        facts = facts_of(job, {}, utc("2026-11-26 07:30"))
        row = facts.claimed(utc("2026-11-26 07:30"), "on_time")
        assert run(self.ledger.record_tick((row,), {}, ())) is None

    def waits_for_a_sign_in(self) -> str:
        """Have the row `running` wrote wait for one, and give its session."""
        rows = run(self.ledger.unsettled())
        assert not isinstance(rows, Failure)
        (row,) = rows
        reason = sign_in_wait_reason("mail")
        moved = run(self.ledger.move(row.key, "waiting", reason, row.claimed_at))
        assert moved is None and row.session_id is not None
        return row.session_id


@pytest.fixture
def edit(tmp_path: Path) -> Iterator[Edit]:
    store = tmp_path / "store"
    store.mkdir()
    # The acts of the link save the job, so all is on their database.
    connection = opened(tmp_path / "link" / "state.db")
    run(set_jobs(connection, (NOTES, WATER)))
    ledger, saved = SqliteJobLedger(connection), Meddling(connection)
    book = FileLedger(tmp_path / "ledger.jsonl")
    jobs = JobsParts(
        ledger,
        saved,
        store,
        NO_REPOS,
        InMemoryRolloutLedger(),
        SqliteChangeStore(connection),
        SqliteFindingStore(connection),
    )
    checks = ChecksParts(store / CHECKS_FOLDER, book)
    # A job's removal looks in the log for a run that has begun.
    log = SqliteEventLog(connection, {}, LIMIT)
    link = linked(tmp_path / "link", FakeClock(), jobs, checks, log=log)
    yield Edit(store, book, connection, ledger, saved, link)
    connection.close()


NEW = job_of('id = "tidy"\nevery_minutes = 30\nbrief = "Tidy the made-up desk."')


def test_a_new_draft_is_listed_with_its_check_and_takes_a_press(
    edit: Edit,
) -> None:
    edit.draft(NEW)
    (shown,) = edit.listed()
    assert (shown.draft, shown.job.id, shown.replaces, shown.changed) == (
        "draft-1",
        "tidy",
        None,
        (),
    )
    assert shown.before is None
    assert shown.check_text is not None and shown.check_text.source == "outside"
    assert shown.check_text.text == SCRIPT.decode()
    assert (shown.strength, shown.level, len(shown.planted)) == (
        "verifies",
        "press",
        7,
    )


def test_saving_a_new_job_adds_it_last_and_moves_its_check_in(edit: Edit) -> None:
    edit.draft(NEW)
    confirm, lines = asked(edit.save(), "press")
    assert lines[:2] == [
        ("Set up the new job tidy. Each run of it does this:", "harness"),
        ("Tidy the made-up desk.", "you"),
    ]
    assert ("Every so many minutes: 30.", "harness") in lines
    found = edit.save(confirm=present(confirm))
    assert isinstance(found, dict), found
    assert found["job"]["id"] == "tidy"
    assert [job.id for job in edit.jobs()] == ["notes", "water", "tidy"]
    checks = edit.store / CHECKS_FOLDER
    assert (checks / "tidy-ok.sh").read_bytes() == SCRIPT
    assert (checks / "tidy-ok.planted" / "a-case").is_dir()
    assert measured_path(checks, "tidy-ok").is_file()
    assert not (edit.store / DRAFTS_FOLDER / "draft-1").exists()
    assert edit.listed() == ()


def test_saving_a_job_takes_away_all_its_drafts_and_no_other_job_s(
    edit: Edit,
) -> None:
    before = edit.hash_of("notes")
    edit.draft(dataclasses.replace(NOTES, max_steps=10), before, "draft-1")
    edit.draft(dataclasses.replace(NOTES, max_steps=12), before, "draft-2")
    edit.draft(NEW, draft_id="draft-3")
    shown = next(one for one in edit.listed() if one.draft == "draft-2").draft_hash
    confirm, _ = asked(edit.save("draft-2", draft_hash=shown), "press")
    found = edit.save("draft-2", draft_hash=shown, confirm=present(confirm))
    assert isinstance(found, dict), found
    drafts = sorted(path.name for path in (edit.store / DRAFTS_FOLDER).iterdir())
    assert drafts == ["draft-3"]


def test_a_change_that_only_lowers_a_limit_and_tightens_the_mode_is_a_press(
    edit: Edit,
) -> None:
    tighter = dataclasses.replace(
        NOTES, max_steps=10, permission_mode="ask", check="notes-ok"
    )
    edit.draft(tighter, replaces=edit.hash_of("notes"))
    (shown,) = edit.listed()
    # The check is new, so the change adds power after all.
    assert shown.level == "press"
    assert shown.changed == ("limits", "check", "mode")
    # The job as it is now stands beside it, so a card can say only what differs.
    assert shown.before is not None
    assert (shown.before.limits.steps, shown.job.limits.steps) == (NOTES.max_steps, 10)
    assert shown.before.job_hash == shown.replaces


def notes_with_its_check(edit: Edit) -> ScheduledJob:
    # The draft's check has the same name as the job's, so a change of
    # something else is the only difference.
    named = dataclasses.replace(NOTES, check="notes-ok")
    edit.set(named, WATER)
    checks = edit.store / CHECKS_FOLDER
    checks.mkdir()
    (checks / "notes-ok.sh").write_bytes(SCRIPT)
    return named


def test_a_press_level_change_names_each_difference_and_keeps_the_rest(
    edit: Edit,
) -> None:
    named = notes_with_its_check(edit)
    edit.draft(
        dataclasses.replace(named, max_steps=10, permission_mode="ask"),
        replaces=edit.hash_of("notes"),
    )
    (shown,) = edit.listed()
    assert (shown.level, shown.changed) == ("press", ("limits", "mode"))
    confirm, lines = asked(edit.save(draft_hash=shown.draft_hash), "press")
    assert lines == [
        ("Change the job notes:", "harness"),
        ("Model calls a run may make: 20 now, 10 after.", "harness"),
        ("Its permission mode: auto now, ask after.", "harness"),
    ]
    found = edit.save(draft_hash=shown.draft_hash, confirm=confirm)
    assert isinstance(found, dict), found
    assert edit.jobs()[0] == dataclasses.replace(
        named, max_steps=10, permission_mode="ask"
    )


def test_giving_a_job_a_skill_takes_a_press_and_names_it(edit: Edit) -> None:
    named = notes_with_its_check(edit)
    edit.draft(
        dataclasses.replace(named, skill="weekly-report"),
        replaces=edit.hash_of("notes"),
    )
    (shown,) = edit.listed()
    assert shown.changed == ("skill",)
    _, lines = asked(edit.save(draft_hash=shown.draft_hash), "press")
    assert lines == [
        ("Change the job notes:", "harness"),
        ("The skill it works by: none now, weekly-report after.", "harness"),
    ]


def test_a_place_the_job_sends_to_by_itself_is_named_and_only_fewer_is_a_press(
    edit: Edit,
) -> None:
    club = SendLine("chat__post", "C1", "#book-club")
    shed = SendLine("chat__post", "C2", "#shed", 3)
    mira = SendLine("chat__post", "mira@example.com", "mira@example.com")
    named = dataclasses.replace(
        notes_with_its_check(edit), connector_tools=("chat__post",), sends=(club,)
    )
    edit.set(named, WATER)
    edit.draft(
        dataclasses.replace(named, sends=(club, shed, mira)),
        replaces=edit.hash_of("notes"),
    )
    (shown,) = edit.listed()
    assert shown.changed == ("sends",)
    _, lines = asked(edit.save(draft_hash=shown.draft_hash), "strong")
    assert lines == [
        ("Change the job notes:", "harness"),
        (
            "It sends to these places by itself. You won't see a message first:",
            "harness",
        ),
        ("#book-club (C1), with chat__post, at most 1 in a run", "outside"),
        ("#shed (C2), with chat__post, at most 3 in a run", "outside"),
        ("mira@example.com, with chat__post, at most 1 in a run", "outside"),
    ]
    none = dataclasses.replace(named, sends=())
    edit.draft(none, edit.hash_of("notes"), "draft-2")
    shown = next(one for one in edit.listed() if one.draft == "draft-2")
    _, lines = asked(edit.save("draft-2", draft_hash=shown.draft_hash), "press")
    assert lines[1:] == [("It sends nothing by itself any more.", "harness")]


def test_a_job_that_sends_by_itself_says_so_when_it_is_new_and_on_any_change(
    edit: Edit,
) -> None:
    club = SendLine("chat__post", "C1", "#book-club")
    named = dataclasses.replace(
        notes_with_its_check(edit), connector_tools=("chat__post",), sends=(club,)
    )
    sends = [
        (
            "It sends to these places by itself. You won't see a message first:",
            "harness",
        ),
        ("#book-club (C1), with chat__post, at most 1 in a run", "outside"),
    ]
    edit.draft(dataclasses.replace(named, id="club-notes"))
    (shown,) = edit.listed()
    _, lines = asked(edit.save(draft_hash=shown.draft_hash), "strong")
    assert [line for line in lines if line in sends] == sends
    edit.set(named, WATER)
    more = dataclasses.replace(named, connector_tools=("chat__post", "mail__find"))
    edit.draft(more, edit.hash_of("notes"), "draft-2")
    shown = next(one for one in edit.listed() if one.draft == "draft-2")
    _, lines = asked(edit.save("draft-2", draft_hash=shown.draft_hash), "strong")
    assert lines[-2:] == sends


def test_a_draft_whose_check_is_not_tried_is_not_ready(edit: Edit) -> None:
    edit.draft(NEW, tried=False)
    (shown,) = edit.listed()
    assert (shown.strength, shown.planted) == (None, ())
    found = refused(edit.save(), "check_not_ready")
    assert found.message.text == NOT_READY


def test_a_draft_with_no_check_that_is_not_the_job_s_own_is_not_ready(
    edit: Edit,
) -> None:
    # Neither has the check it names: one changes it, one is a new job.
    other = dataclasses.replace(NOTES, check="notes-other")
    new = dataclasses.replace(NEW, check="tidy-other")
    for job, replaces in ((other, edit.hash_of("notes")), (new, None)):
        write_draft(
            edit.store,
            StoredDraft("draft-1", "2026-12-17T09:00:00.000Z", job, replaces, None),
        )
        assert refused(edit.save(), "check_not_ready").message.text == NOT_READY


def test_a_job_no_fair_check_was_drafted_for_is_saved_with_the_claims_check(
    edit: Edit,
) -> None:
    write_draft(
        edit.store,
        StoredDraft("draft-1", "2026-12-17T09:00:00.000Z", NEW, None, None),
    )
    (shown,) = edit.listed()
    confirm, lines = asked(edit.save(draft_hash=shown.draft_hash), "press")
    assert ("Its check: claims.", "harness") in lines
    edit.save(draft_hash=shown.draft_hash, confirm=present(confirm))
    saved = next(job for job in edit.jobs() if job.id == NEW.id)
    assert saved.check == "claims"


def test_a_job_whose_repository_has_gone_can_still_be_given_a_new_time(
    edit: Edit,
) -> None:
    coding = dataclasses.replace(NOTES, code="shop")
    edit.set(coding, WATER)
    later = dataclasses.replace(coding, starts=WATER.starts)
    draft = edit.draft(later, edit.hash_of("notes"))
    write_draft(edit.store, dataclasses.replace(draft, job=later, check=None))
    asked(edit.save(), "press")
    # Another job is not given a repository that is not there.
    other = dataclasses.replace(WATER, code="shop")
    draft = edit.draft(other, edit.hash_of("water"), "draft-2")
    write_draft(edit.store, dataclasses.replace(draft, job=other, check=None))
    shown = next(each for each in edit.listed() if each.draft == "draft-2")
    refused = edit.save("draft-2", draft_hash=shown.draft_hash, request="r-2")
    assert isinstance(refused, Refusal) and refused.reason == "bad_job"


def test_a_draft_shown_otherwise_is_refused(edit: Edit) -> None:
    edit.draft(NEW)
    refused(edit.save(draft_hash="b" * 64), "changed_since_shown")


def test_a_draft_that_is_gone_is_refused_as_changed(edit: Edit) -> None:
    found = refused(edit.save(draft_hash="b" * 64), "changed_since_shown")
    assert found.message.text == DRAFT_GONE


def test_a_change_of_a_job_changed_since_is_refused_and_writes_nothing(
    edit: Edit,
) -> None:
    edit.draft(dataclasses.replace(NOTES, max_steps=10), replaces="c" * 64)
    (shown,) = edit.listed()
    # Shown beside the job as it is now, it still names the one it replaces.
    assert (shown.replaces, shown.changed) == ("c" * 64, ("limits", "check"))
    # Refused before any yes is asked.
    found = refused(edit.save(), "changed_since_shown")
    assert found.message.text == JOB_CHANGED
    assert edit.jobs() == (NOTES, WATER)
    assert not (edit.store / CHECKS_FOLDER).exists()


def test_a_new_job_whose_id_ran_before_is_refused(edit: Edit) -> None:
    edit.running(NEW)
    edit.draft(NEW)
    found = refused(edit.save(), "changed_since_shown")
    assert found.message.text == ID_TAKEN


def test_a_job_changed_after_the_challenge_is_not_saved(edit: Edit) -> None:
    edit.draft(dataclasses.replace(NOTES, max_steps=10), replaces=edit.hash_of("notes"))
    confirm, _ = asked(edit.save(), "press")
    changed = dataclasses.replace(NOTES, max_steps=25)
    edit.set(changed, WATER)
    found = refused(edit.save(confirm=present(confirm)), "changed_since_shown")
    assert found.message.text == JOB_CHANGED
    assert edit.jobs() == (changed, WATER)


def test_a_job_changed_while_the_save_is_planned_is_not_saved(edit: Edit) -> None:
    edit.draft(dataclasses.replace(NOTES, max_steps=10), replaces=edit.hash_of("notes"))
    confirm, _ = asked(edit.save(), "press")
    changed = dataclasses.replace(NOTES, max_steps=25)
    # The plan has read the jobs as they were shown, and the save comes after.
    edit.saved.meddle = lambda: edit.set(changed, WATER)
    found = refused(edit.save(confirm=present(confirm)), "changed_since_shown")
    assert found.message.text == JOB_CHANGED
    assert edit.jobs() == (changed, WATER)


def test_a_check_name_taken_by_other_words_is_refused(edit: Edit) -> None:
    edit.draft(NEW)
    checks = edit.store / CHECKS_FOLDER
    checks.mkdir()
    (checks / "tidy-ok.sh").write_bytes(b"#!/bin/bash\nexit 0\n")
    confirm, _ = asked(edit.save(), "press")
    found = refused(edit.save(confirm=present(confirm)), "changed_since_shown")
    assert found.message.text == CHECK_TAKEN.format(name="tidy-ok")
    assert edit.jobs() == (NOTES, WATER)


def test_a_draft_left_by_a_save_cut_short_ends_well_when_sent_again(
    edit: Edit,
) -> None:
    stored = edit.draft(NEW)
    (shown,) = edit.listed()
    # The kill came after the job was saved, before the draft went.
    edit.set(NOTES, WATER, stored.job)
    assert edit.listed() == ()
    # The saved job is the draft's, so nothing differs and no yes is asked.
    found = edit.save(draft_hash=shown.draft_hash)
    assert isinstance(found, dict), found
    assert edit.jobs() == (NOTES, WATER, stored.job)


def test_a_repeat_of_a_save_gives_the_first_answer(edit: Edit) -> None:
    edit.draft(NEW)
    shown = edit.listed()[0].draft_hash
    confirm, _ = asked(edit.save(), "press")
    first = edit.save(draft_hash=shown, confirm=present(confirm))
    assert edit.save(draft_hash=shown, confirm=present(confirm)) == first


def test_a_discarded_draft_is_gone_and_a_second_discard_is_done(edit: Edit) -> None:
    edit.draft(NEW)
    for request in ("r-1", "r-2"):
        params = JobDiscardDraftParams(draft="draft-1", request_id=request)
        assert isinstance(edit.link.act("job.discard_draft", params), dict)
    assert edit.listed() == ()
    assert list((edit.store / DRAFTS_FOLDER).iterdir()) == []


def test_a_draft_id_that_could_name_another_folder_is_never_one(edit: Edit) -> None:
    (edit.store / "keep").mkdir()
    edit.draft(NEW)
    params = JobDiscardDraftParams(draft="../keep", request_id="r-1")
    assert isinstance(edit.link.act("job.discard_draft", params), dict)
    assert (edit.store / "keep").is_dir()
    found = edit.save("../keep", draft_hash="b" * 64, request="r-2")
    assert refused(found, "changed_since_shown").message.text == DRAFT_GONE


def test_a_removed_job_and_its_drafts_go_and_the_rest_stay(edit: Edit) -> None:
    edit.draft(dataclasses.replace(NOTES, max_steps=10), edit.hash_of("notes"))
    edit.draft(NEW, draft_id="draft-2")
    params = JobRemoveParams(job="notes", request_id="r-1")
    assert isinstance(edit.link.act("job.remove", params), dict)
    assert edit.jobs() == (WATER,)
    assert [draft.draft for draft in edit.listed()] == ["draft-2"]
    again = JobRemoveParams(job="notes", request_id="r-2")
    assert isinstance(edit.link.act("job.remove", again), dict)


def test_a_job_that_waits_to_start_is_removed(edit: Edit) -> None:
    edit.running(NOTES)
    edit.waits_for_a_sign_in()
    params = JobRemoveParams(job="notes", request_id="r-1")
    assert isinstance(edit.link.act("job.remove", params), dict)
    assert [job.id for job in edit.jobs()] == ["water"]


def test_a_job_whose_run_waits_for_a_sign_in_is_not_removed(edit: Edit) -> None:
    edit.running(NOTES)
    session_id = edit.waits_for_a_sign_in()
    begun = NewEvent(at="2026-11-26T07:31:00.000Z", type="run_start", v=1, payload={})
    log = edit.link.context.log
    assert not isinstance(run(log.append(session_id, (begun,), 0)), Failure)
    params = JobRemoveParams(job="notes", request_id="r-1")
    refused(edit.link.act("job.remove", params), "job_running")


def test_a_job_with_a_run_going_on_is_not_removed(edit: Edit) -> None:
    edit.running(NOTES)
    params = JobRemoveParams(job="notes", request_id="r-1")
    found = refused(edit.link.act("job.remove", params), "job_running")
    assert found.message.text == JOB_RUNNING
    assert edit.jobs() == (NOTES, WATER)


def test_the_jobs_mark_moves_with_a_draft(edit: Edit) -> None:
    before = edit.link.mark("jobs")
    edit.draft(NEW)
    assert edit.link.mark("jobs") != before
