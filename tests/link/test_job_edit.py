"""A job's draft over the link: listed, saved at its level, or thrown away."""

import dataclasses
import hashlib
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import FileLedger
from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.adapters.script_check import measured_path, write_measured
from lamplighter.adapters.sqlite import SqliteJobLedger
from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.job_drafts import (
    DRAFTS_FOLDER,
    StoredDraft,
    draft_checks,
    write_draft,
)
from lamplighter.app.jobs_file_lock import JOBS_FILE
from lamplighter.app.link import JobsParts
from lamplighter.app.link.checks_parts import ChecksParts
from lamplighter.app.link.job_edit import (
    CHECK_TAKEN,
    DRAFT_GONE,
    ID_TAKEN,
    JOB_CHANGED,
    JOB_RUNNING,
    NOT_READY,
    NOT_REMOVED,
)
from lamplighter.app.link.jobs import job_list
from lamplighter.app.planted_cases import planted_folder
from lamplighter.core import JobsReading
from lamplighter.core.occurrence_facts import facts_of
from lamplighter.ports import (
    Failure,
    JobsFile,
    NewEvent,
    ScheduledJob,
    job_hash,
    job_json,
    read_jobs_file,
    sign_in_wait_reason,
)
from lamplighter.ports.owner_records import (
    JobDiscardDraftParams,
    JobDraft,
    JobListParams,
    JobRemoveParams,
    JobSaveParams,
)
from tests.fake_clock import FakeClock
from tests.ledger_kit import planted
from tests.link.act_kit import Linked, asked, linked, present, refused, run
from tests.schedule_kit import RUN_LIMITS, utc
from tests.sqlite.helpers import opened

TEXT = """v = 1
zone = "UTC"

[[jobs]]
id = "notes"
times = ["07:30"]
brief = "Read my made-up notes."  # each morning
max_steps = 20

[[jobs]]
id = "water"
every_minutes = 60
brief = "Remind me to drink water."
"""
SCRIPT = b"#!/bin/bash\n# strength: verifies\ntest -s total.txt\n"
SCRIPT_HASH = hashlib.sha256(SCRIPT).hexdigest()
HEAD = 'v = 1\nzone = "UTC"\n[[jobs]]\n'


def job_of(table: str) -> ScheduledJob:
    found = read_jobs_file(f"{HEAD}{table}\n".encode(), RUN_LIMITS)
    assert not isinstance(found, Failure), found
    return found.jobs[0]


class Meddling(SqliteJobLedger):
    """A job ledger that runs `meddle` at its read of the ids used, once it is set."""

    meddle: Callable[[], object] | None = None

    async def newest_due(self) -> Mapping[str, str] | Failure:
        if self.meddle is not None:
            meddle, self.meddle = self.meddle, None
            meddle()
        return await super().newest_due()


@dataclass
class Edit:
    """A store with a jobs file, the bench's book, and a link with jobs and checks."""

    store: Path
    book: FileLedger
    ledger: Meddling
    link: Linked

    def jobs(self) -> JobsFile:
        found = read_jobs_file((self.store / JOBS_FILE).read_bytes(), RUN_LIMITS)
        assert not isinstance(found, Failure), found
        return found

    def hash_of(self, job_id: str) -> str:
        jobs = self.jobs()
        job = next(one for one in jobs.jobs if one.id == job_id)
        return job_hash(job_json(job, jobs.zone))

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
            "UTC",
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
        jobs = JobsFile("UTC", (job,), "a" * 64)
        facts = facts_of(job, jobs, {}, utc("2026-11-26 07:30"))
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
    (store / JOBS_FILE).write_text(TEXT)
    connection = opened(tmp_path / "state.db")
    ledger = Meddling(connection)
    book = FileLedger(tmp_path / "ledger.jsonl")

    def reading() -> JobsReading:
        path = store / JOBS_FILE
        if not path.exists():
            return JobsReading(None, None, None)
        found = read_jobs_file(path.read_bytes(), RUN_LIMITS)
        assert not isinstance(found, Failure), found
        return JobsReading(found, None, None)

    jobs = JobsParts(ledger, reading, store, RUN_LIMITS, InMemoryRolloutLedger())
    checks = ChecksParts(store / CHECKS_FOLDER, book)
    link = linked(tmp_path / "link", FakeClock(), jobs, checks)
    yield Edit(store, book, ledger, link)
    connection.close()


NEW = job_of('id = "tidy"\nevery_minutes = 30\nbrief = "Tidy the made-up desk."')


def test_a_new_draft_is_listed_with_its_check_and_takes_the_strong_yes(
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
    assert shown.check_text is not None and shown.check_text.source == "outside"
    assert shown.check_text.text == SCRIPT.decode()
    assert (shown.strength, shown.level, len(shown.planted)) == (
        "verifies",
        "strong",
        7,
    )


def test_saving_a_new_job_adds_it_last_and_moves_its_check_in(edit: Edit) -> None:
    edit.draft(NEW)
    confirm, lines = asked(edit.save(), "strong")
    assert lines[:2] == [
        ("Set up the new job tidy. Each run of it does this:", "harness"),
        ("Tidy the made-up desk.", "you"),
    ]
    assert ("Every so many minutes: 30.", "harness") in lines
    found = edit.save(confirm=present(confirm))
    assert isinstance(found, dict), found
    assert found["job"]["id"] == "tidy"
    assert (edit.store / JOBS_FILE).read_text().startswith(TEXT)
    assert [job.id for job in edit.jobs().jobs] == ["notes", "water", "tidy"]
    checks = edit.store / CHECKS_FOLDER
    assert (checks / "tidy-ok.sh").read_bytes() == SCRIPT
    assert (checks / "tidy-ok.planted" / "a-case").is_dir()
    assert measured_path(checks, "tidy-ok").is_file()
    # The draft stays for a repeat of the save, and is shown no more.
    assert (edit.store / DRAFTS_FOLDER / "draft-1").is_dir()
    assert edit.listed() == ()


def test_the_next_save_takes_away_a_draft_saved_before(edit: Edit) -> None:
    edit.draft(NEW)
    confirm, _ = asked(edit.save(), "strong")
    assert isinstance(edit.save(confirm=present(confirm)), dict)
    other = job_of('id = "sweep"\nevery_minutes = 60\nbrief = "Sweep the floor."')
    edit.draft(other, draft_id="draft-2")
    confirm, _ = asked(edit.save("draft-2", request="r-2"), "strong")
    found = edit.save("draft-2", request="r-2", confirm=present(confirm))
    assert isinstance(found, dict), found
    drafts = sorted(path.name for path in (edit.store / DRAFTS_FOLDER).iterdir())
    assert drafts == ["draft-2"]


def test_saving_a_job_takes_away_its_other_drafts_and_no_other_job_s(
    edit: Edit,
) -> None:
    notes = next(job for job in edit.jobs().jobs if job.id == "notes")
    before = edit.hash_of("notes")
    edit.draft(dataclasses.replace(notes, max_steps=10), before, "draft-1")
    edit.draft(dataclasses.replace(notes, max_steps=12), before, "draft-2")
    edit.draft(NEW, draft_id="draft-3")
    shown = next(one for one in edit.listed() if one.draft == "draft-2").draft_hash
    confirm, _ = asked(edit.save("draft-2", draft_hash=shown), "strong")
    found = edit.save("draft-2", draft_hash=shown, confirm=present(confirm))
    assert isinstance(found, dict), found
    drafts = sorted(path.name for path in (edit.store / DRAFTS_FOLDER).iterdir())
    assert drafts == ["draft-2", "draft-3"]


def test_a_change_that_only_lowers_a_limit_and_tightens_the_mode_is_a_press(
    edit: Edit,
) -> None:
    notes = next(job for job in edit.jobs().jobs if job.id == "notes")
    tighter = dataclasses.replace(
        notes, max_steps=10, permission_mode="ask", check="notes-ok"
    )
    edit.draft(tighter, replaces=edit.hash_of("notes"))
    (shown,) = edit.listed()
    # The check is new, so the change adds power after all.
    assert shown.level == "strong"
    assert shown.changed == ("limits", "check", "mode")


def notes_with_its_check(edit: Edit) -> ScheduledJob:
    # The draft's check has the same name as the job's, so a change of
    # something else is the only difference.
    text = TEXT.replace("max_steps = 20", 'max_steps = 20\ncheck = "notes-ok"')
    (edit.store / JOBS_FILE).write_text(text)
    checks = edit.store / CHECKS_FOLDER
    checks.mkdir()
    (checks / "notes-ok.sh").write_bytes(SCRIPT)
    return next(job for job in edit.jobs().jobs if job.id == "notes")


def test_a_press_level_change_names_each_difference_and_keeps_your_lines(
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
    new = (edit.store / JOBS_FILE).read_text()
    assert 'brief = "Read my made-up notes."  # each morning' in new
    assert "max_steps = 10" in new and 'permission_mode = "ask"' in new
    assert edit.jobs().jobs[0] == dataclasses.replace(
        named, max_steps=10, permission_mode="ask"
    )


def test_giving_a_job_a_skill_takes_the_strong_yes_and_names_it(edit: Edit) -> None:
    named = notes_with_its_check(edit)
    edit.draft(
        dataclasses.replace(named, skill="weekly-report"),
        replaces=edit.hash_of("notes"),
    )
    (shown,) = edit.listed()
    assert shown.changed == ("skill",)
    _, lines = asked(edit.save(draft_hash=shown.draft_hash), "strong")
    assert lines == [
        ("Change the job notes:", "harness"),
        ("The skill it works by: none now, weekly-report after.", "harness"),
    ]


def test_a_draft_whose_check_is_not_tried_is_not_ready(edit: Edit) -> None:
    edit.draft(NEW, tried=False)
    (shown,) = edit.listed()
    assert (shown.strength, shown.planted) == (None, ())
    found = refused(edit.save(), "check_not_ready")
    assert found.message.text == NOT_READY


def test_a_draft_with_no_check_that_is_not_the_job_s_own_is_not_ready(
    edit: Edit,
) -> None:
    notes = next(job for job in edit.jobs().jobs if job.id == "notes")
    # Neither has the check it names: one changes it, one is a new job.
    other = dataclasses.replace(notes, check="notes-other")
    new = dataclasses.replace(NEW, check="tidy-other")
    for job, replaces in ((other, edit.hash_of("notes")), (new, None)):
        write_draft(
            edit.store,
            StoredDraft(
                "draft-1", "2026-12-17T09:00:00.000Z", job, "UTC", replaces, None
            ),
        )
        assert refused(edit.save(), "check_not_ready").message.text == NOT_READY


def test_a_job_no_fair_check_was_drafted_for_is_saved_with_the_claims_check(
    edit: Edit,
) -> None:
    write_draft(
        edit.store,
        StoredDraft("draft-1", "2026-12-17T09:00:00.000Z", NEW, "UTC", None, None),
    )
    (shown,) = edit.listed()
    confirm, lines = asked(edit.save(draft_hash=shown.draft_hash), "strong")
    assert ("Its check: claims.", "harness") in lines
    edit.save(draft_hash=shown.draft_hash, confirm=present(confirm))
    saved = next(job for job in edit.jobs().jobs if job.id == NEW.id)
    assert saved.check == "claims"


def test_a_draft_shown_otherwise_is_refused(edit: Edit) -> None:
    edit.draft(NEW)
    refused(edit.save(draft_hash="b" * 64), "changed_since_shown")


def test_a_draft_that_is_gone_is_refused_as_changed(edit: Edit) -> None:
    found = refused(edit.save(draft_hash="b" * 64), "changed_since_shown")
    assert found.message.text == DRAFT_GONE


def test_a_change_of_a_job_changed_since_is_refused_and_writes_nothing(
    edit: Edit,
) -> None:
    notes = next(job for job in edit.jobs().jobs if job.id == "notes")
    edit.draft(dataclasses.replace(notes, max_steps=10), replaces="c" * 64)
    (shown,) = edit.listed()
    # Shown beside the job in force now, it still names the one it replaces.
    assert (shown.replaces, shown.changed) == ("c" * 64, ("limits", "check"))
    # Refused before any yes is asked.
    found = refused(edit.save(), "changed_since_shown")
    assert found.message.text == JOB_CHANGED
    assert (edit.store / JOBS_FILE).read_text() == TEXT
    assert not (edit.store / CHECKS_FOLDER).exists()


def test_a_new_job_whose_id_ran_before_is_refused(edit: Edit) -> None:
    edit.running(NEW)
    edit.draft(NEW)
    found = refused(edit.save(), "changed_since_shown")
    assert found.message.text == ID_TAKEN


def test_a_job_changed_after_the_challenge_is_not_saved(edit: Edit) -> None:
    notes = next(job for job in edit.jobs().jobs if job.id == "notes")
    edit.draft(dataclasses.replace(notes, max_steps=10), replaces=edit.hash_of("notes"))
    confirm, _ = asked(edit.save(), "strong")
    changed = TEXT.replace("max_steps = 20", "max_steps = 25")
    (edit.store / JOBS_FILE).write_text(changed)
    found = refused(edit.save(confirm=present(confirm)), "changed_since_shown")
    assert found.message.text == JOB_CHANGED
    assert (edit.store / JOBS_FILE).read_text() == changed


def test_a_job_changed_while_the_save_is_planned_is_not_saved(edit: Edit) -> None:
    notes = next(job for job in edit.jobs().jobs if job.id == "notes")
    edit.draft(dataclasses.replace(notes, max_steps=10), replaces=edit.hash_of("notes"))
    confirm, _ = asked(edit.save(), "strong")
    changed = TEXT.replace("max_steps = 20", "max_steps = 25")
    calls: list[str] = []

    def meddle() -> None:
        # The plan reads the ids used first, the write second: the file
        # changes between the two, after the plan found it as shown.
        calls.append("read")
        if len(calls) == 2:
            (edit.store / JOBS_FILE).write_text(changed)
        else:
            edit.ledger.meddle = meddle

    edit.ledger.meddle = meddle
    found = refused(edit.save(confirm=present(confirm)), "changed_since_shown")
    assert found.message.text == JOB_CHANGED
    assert (edit.store / JOBS_FILE).read_text() == changed


def test_a_check_name_taken_by_other_words_is_refused(edit: Edit) -> None:
    edit.draft(NEW)
    checks = edit.store / CHECKS_FOLDER
    checks.mkdir()
    (checks / "tidy-ok.sh").write_bytes(b"#!/bin/bash\nexit 0\n")
    confirm, _ = asked(edit.save(), "strong")
    found = refused(edit.save(confirm=present(confirm)), "changed_since_shown")
    assert found.message.text == CHECK_TAKEN.format(name="tidy-ok")
    assert (edit.store / JOBS_FILE).read_text() == TEXT


def test_a_save_cut_short_after_the_write_ends_well_when_sent_again(
    edit: Edit,
) -> None:
    stored = edit.draft(NEW)
    (shown,) = edit.listed()
    # The kill came after the file was written, before the draft went.
    text = TEXT + '\n[[jobs]]\nid = "tidy"\nevery_minutes = 30\n'
    text += 'brief = "Tidy the made-up desk."\ncheck = "tidy-ok"\n'
    (edit.store / JOBS_FILE).write_text(text)
    assert edit.jobs().jobs[-1] == stored.job
    assert edit.listed() == ()
    # The job in force is the draft's, so nothing differs and no yes is asked.
    found = edit.save(draft_hash=shown.draft_hash)
    assert isinstance(found, dict), found
    assert (edit.store / JOBS_FILE).read_text() == text
    assert (edit.store / CHECKS_FOLDER / "tidy-ok.sh").read_bytes() == SCRIPT


def test_a_repeat_of_a_save_gives_the_first_answer(edit: Edit) -> None:
    edit.draft(NEW)
    shown = edit.listed()[0].draft_hash
    confirm, _ = asked(edit.save(), "strong")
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


def test_a_removed_job_s_table_and_drafts_go_and_the_rest_stay(edit: Edit) -> None:
    notes = next(job for job in edit.jobs().jobs if job.id == "notes")
    edit.draft(dataclasses.replace(notes, max_steps=10), edit.hash_of("notes"))
    edit.draft(NEW, draft_id="draft-2")
    params = JobRemoveParams(job="notes", request_id="r-1")
    assert isinstance(edit.link.act("job.remove", params), dict)
    assert (edit.store / JOBS_FILE).read_text() == (
        'v = 1\nzone = "UTC"\n\n[[jobs]]\nid = "water"\nevery_minutes = 60\n'
        'brief = "Remind me to drink water."\n'
    )
    assert [draft.draft for draft in edit.listed()] == ["draft-2"]
    again = JobRemoveParams(job="notes", request_id="r-2")
    assert isinstance(edit.link.act("job.remove", again), dict)


def test_a_job_that_waits_to_start_is_removed(edit: Edit) -> None:
    notes = next(job for job in edit.jobs().jobs if job.id == "notes")
    edit.running(notes)
    edit.waits_for_a_sign_in()
    params = JobRemoveParams(job="notes", request_id="r-1")
    assert isinstance(edit.link.act("job.remove", params), dict)
    assert [job.id for job in edit.jobs().jobs] == ["water"]


def test_a_job_whose_run_waits_for_a_sign_in_is_not_removed(edit: Edit) -> None:
    notes = next(job for job in edit.jobs().jobs if job.id == "notes")
    edit.running(notes)
    session_id = edit.waits_for_a_sign_in()
    begun = NewEvent(at="2026-11-26T07:31:00.000Z", type="run_start", v=1, payload={})
    log = edit.link.context.log
    assert not isinstance(run(log.append(session_id, (begun,), 0)), Failure)
    params = JobRemoveParams(job="notes", request_id="r-1")
    refused(edit.link.act("job.remove", params), "job_running")


def test_a_job_with_a_run_going_on_is_not_removed(edit: Edit) -> None:
    notes = next(job for job in edit.jobs().jobs if job.id == "notes")
    edit.running(notes)
    params = JobRemoveParams(job="notes", request_id="r-1")
    found = refused(edit.link.act("job.remove", params), "job_running")
    assert found.message.text == JOB_RUNNING
    assert (edit.store / JOBS_FILE).read_text() == TEXT


def test_a_job_whose_table_cannot_be_taken_out_cleanly_stays(edit: Edit) -> None:
    text = TEXT.replace(
        'brief = "Read my made-up notes."', 'brief = """Read\n[[jobs]]\n"""'
    )
    (edit.store / JOBS_FILE).write_text(text)
    params = JobRemoveParams(job="notes", request_id="r-1")
    found = refused(edit.link.act("job.remove", params), "bad_job")
    assert found.message.text == NOT_REMOVED
    assert (edit.store / JOBS_FILE).read_text() == text


def test_the_jobs_mark_moves_with_a_draft(edit: Edit) -> None:
    before = edit.link.mark("jobs")
    edit.draft(NEW)
    assert edit.link.mark("jobs") != before


def test_saving_with_no_jobs_file_starts_one_in_the_draft_s_zone(edit: Edit) -> None:
    (edit.store / JOBS_FILE).unlink()
    edit.draft(NEW)
    confirm, _ = asked(edit.save(), "strong")
    assert isinstance(edit.save(confirm=present(confirm)), dict)
    assert edit.jobs().zone == "UTC"
    assert [job.id for job in edit.jobs().jobs] == ["tidy"]
