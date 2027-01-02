"""Putting a job back as it was, and giving it another model, over the link."""

import asyncio
import dataclasses
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.sqlite import (
    SqliteArtifactLibrary,
    SqliteArtifactStore,
    SqliteJobStore,
)
from lamplighter.app.link.job_put_back import (
    BACK_GOES_OUT,
    CHANGED,
    DAY_PASSED,
    GOES_OUT,
    NEVER_CHANGED,
    NO_KEY,
    NO_PAGE,
    NO_SKILL,
    NOT_SO,
    TIME_PASSED,
)
from lamplighter.app.link.saved_job import NO_SUCH_JOB
from lamplighter.app.link.skill_reach import JOBS_STAYS
from lamplighter.app.skill_header import skill_file_text, with_kept_mark
from lamplighter.core.job_put_back import what_changed
from lamplighter.core.kept_artifact import keep_from_now
from lamplighter.ports import (
    AtTimes,
    ByRun,
    ByYou,
    JobPut,
    JsonObject,
    Once,
    ScheduledJob,
    SendLine,
    ThingChange,
    ThingName,
    ToldLine,
    Until,
    job_hash,
    job_json,
    utc_text,
)
from lamplighter.ports.owner_records import Confirm, PresenceProof
from scripts.made_up_jobs import jobs_in
from tests.artifact_kit import ARTIFACT, YOU
from tests.link.job_act_bench import JobActBench, job_act_bench
from tests.link.version_kit import put_in_use, skill_in_use
from tests.page_kit import make_page, make_sheet
from tests.settings_text import with_paid_first

(NOTES,) = jobs_in("""
zone = "UTC"

[[jobs]]
id = "notes"
times = ["07:30"]
brief = "Read my made-up notes."
""")
LATER = dataclasses.replace(NOTES, starts=(AtTimes(("09:00",), NOTES.starts[0].days),))  # type: ignore[union-attr]
CLUB = SendLine("chat__post", "C1", "#club", 1)


class Bench(JobActBench):
    """The act bench, with a job that a chat or a press changes."""

    def change(self, after: ScheduledJob, by: ByRun | ByYou | None = None) -> None:
        """Save the job as `after`, as a yes in a chat does unless `by` is another."""
        was = job_hash(job_json(self.job(after.id)))
        put = JobPut(after, was, by or ByRun("chat-1", "run-1"))
        saved = SqliteJobStore(self.connection).put(put, utc_text(self.clock.now()))
        assert asyncio.run(saved) is None

    def hash_of(self, job_id: str) -> str:
        """Give the job's hash as its page shows it."""
        return job_hash(job_json(self.job(job_id)))

    def back(self, request_id: str = "req-1") -> list[str]:
        """Put the job back with a press on its card, and give what the card said."""
        shown = self.hash_of("notes")
        asked = self.refused("job.put_back", request_id, job="notes", job_hash=shown)
        assert asked.challenge is not None and asked.challenge.level == "press", asked
        yes = Confirm(challenge=asked.challenge.id, proof=None)
        self.answered(
            "job.put_back", request_id, job="notes", job_hash=shown, confirm=yes
        )
        return [line.text for line in asked.challenge.statement]


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    made = job_act_bench(tmp_path, (NOTES,), settings=with_paid_first())
    yield Bench(**vars(made))
    made.connection.close()


def test_a_job_goes_back_to_what_it_was_and_forward_again(bench: Bench) -> None:
    bench.change(LATER)
    bench.back()
    assert bench.job("notes") == NOTES
    bench.back("req-2")
    assert bench.job("notes") == LATER


def test_only_the_last_change_is_put_back(bench: Bench) -> None:
    bench.change(LATER)
    tea = dataclasses.replace(LATER, told=(ToldLine("Read about tea."),), name="Tea")
    bench.change(tea)
    bench.back()
    assert bench.job("notes") == LATER


def test_a_job_paused_since_stays_paused(bench: Bench) -> None:
    bench.change(LATER)
    bench.answered("job.pause", "req-0", job="notes")
    bench.back()
    paused = bench.job("notes")
    assert paused.paused_at is not None
    assert dataclasses.replace(paused, paused_at=None) == NOTES


def test_a_job_keeps_the_page_it_had_again(bench: Bench) -> None:
    _make_page(bench)
    keeping = dataclasses.replace(NOTES, keeps=ARTIFACT)
    bench.change(keeping)
    gone = bench.back()
    assert gone[1:] == ["It keeps no page or sheet up to date any more."]
    assert bench.job("notes") == NOTES
    again = bench.back("req-2")
    assert again[1:] == ["It keeps the page or sheet it had up to date again."]
    assert bench.job("notes") == keeping


def test_a_page_that_is_gone_is_not_kept_again(bench: Bench) -> None:
    _make_page(bench)
    bench.change(dataclasses.replace(NOTES, keeps=ARTIFACT))
    bench.change(NOTES)
    store = SqliteArtifactStore(bench.connection, bench.clock, 20_000)
    assert asyncio.run(store.delete(ARTIFACT, YOU, "you")) is None
    shown = bench.hash_of("notes")
    refused = bench.refused("job.put_back", job="notes", job_hash=shown)
    assert (refused.reason, refused.message.text) == ("bad_job", NO_PAGE)


def test_a_page_a_run_gave_the_job_is_no_change_to_undo(bench: Bench) -> None:
    bench.change(LATER)
    at = utc_text(bench.clock.now())
    saved = SqliteJobStore(bench.connection)
    assert asyncio.run(keep_from_now(saved, LATER, ARTIFACT, at)) is True
    bench.back()
    assert bench.job("notes") == dataclasses.replace(NOTES, keeps=ARTIFACT)


def _make_page(bench: Bench) -> None:
    store = SqliteArtifactStore(bench.connection, bench.clock, 20_000)
    make_sheet(store)
    make_page(store, SqliteArtifactLibrary(bench.connection))


@pytest.mark.parametrize(
    "mark",
    ["paused_at", "paused_until", "ended_at", "kept_here", "outside", "sent_out_at"]
    + ["kept_on", "without", "private"],
)
def test_what_goes_on_or_is_held_is_no_part_of_how_a_job_is_set_up(mark: str) -> None:
    before: JsonObject = {mark: "a", "name": "Tides"}
    after: JsonObject = {mark: "b", "name": "The tides"}
    name = ThingName("job", "tides")
    at = "2026-11-26T07:35:00.000Z"
    change = ThingChange(name, "changed", at, ByYou("app"), before, after)
    assert what_changed(change, "UTC") == ("name",)


def test_a_job_changed_before_the_new_name_goes_back(bench: Bench) -> None:
    bench.change(dataclasses.replace(LATER, kept_here=True))
    # The note of the change as older code wrote it.
    notes = "SELECT change_id, was, became FROM changes WHERE thing_id = 'notes'"
    for change_id, was, became in bench.connection.execute(notes).fetchall():
        older = [
            text and text.replace('"kept_here"', '"private"') for text in (was, became)
        ]
        bench.connection.execute(
            "UPDATE changes SET was = ?, became = ? WHERE change_id = ?",
            (*older, change_id),
        )
    bench.connection.commit()
    bench.back()
    assert bench.job("notes") == dataclasses.replace(NOTES, kept_here=True)


@pytest.mark.parametrize(
    ("was", "refusal"),
    [
        ({"model": "gone"}, NOT_SO.format("its model gone is not in your settings")),
        ({"skill": "gone"}, NO_SKILL.format("gone")),
        (
            {"code": "gone"},
            NOT_SO.format("it codes in gone, and your settings have no [code] table"),
        ),
        ({"starts": (Once("2026-11-26 07:00"),)}, TIME_PASSED),
        ({"until": Until("2026-11-25")}, DAY_PASSED),
    ],
)
def test_a_job_does_not_go_back_to_what_would_never_run(
    tmp_path: Path, was: dict[str, Any], refusal: str
) -> None:
    old = dataclasses.replace(NOTES, **was)
    made = job_act_bench(tmp_path, (old,), settings=with_paid_first())
    bench = Bench(**vars(made))
    # What it had was still to come when it was changed.
    bench.clock.wall -= timedelta(days=5)
    bench.change(NOTES)
    bench.clock.wall += timedelta(days=5)
    shown = bench.hash_of("notes")
    refused = bench.refused("job.put_back", job="notes", job_hash=shown)
    assert (refused.reason, refused.message.text) == ("bad_job", refusal)
    assert bench.job("notes") == NOTES
    made.connection.close()


def test_a_name_goes_back_though_the_job_s_model_is_gone(tmp_path: Path) -> None:
    # Only what comes back is judged: the job is no worse for its old name.
    lost = dataclasses.replace(NOTES, model="gone")
    made = job_act_bench(tmp_path, (lost,), settings=with_paid_first())
    bench = Bench(**vars(made))
    bench.change(dataclasses.replace(lost, name="Tea"))
    bench.back()
    assert bench.job("notes") == lost
    made.connection.close()


def test_turning_a_job_back_on_is_no_change_to_undo(tmp_path: Path) -> None:
    # Turned on after its last day, a job loses that day. Undo then takes back what
    # you changed before, and doesn't end the job again.
    over = dataclasses.replace(NOTES, until=Until("2026-11-25"))
    made = job_act_bench(tmp_path, (over,), settings=with_paid_first())
    bench = Bench(**vars(made))
    bench.change(dataclasses.replace(over, name="Tea"))
    bench.change(dataclasses.replace(NOTES, name="Tea"))
    bench.back()
    assert bench.job("notes") == NOTES
    made.connection.close()


@pytest.mark.parametrize(
    ("zone", "counts"), [("America/Los_Angeles", True), ("Asia/Tokyo", False)]
)
def test_a_last_day_is_over_when_it_is_in_the_job_s_zone(
    zone: str, counts: bool
) -> None:
    # At this moment it is still the 25th in Los Angeles, and the 26th in Tokyo.
    at = "2026-11-25T20:00:00.000Z"
    before: JsonObject = {"until": {"date": "2026-11-25"}}
    change = ThingChange(ThingName("job", "tea"), "changed", at, ByYou("a"), before, {})
    assert bool(what_changed(change, zone)) is counts


def test_a_job_never_changed_has_nothing_to_undo(bench: Bench) -> None:
    bench.answered("job.pause", "req-0", job="notes")
    refused = bench.refused(
        "job.put_back", job="notes", job_hash=bench.hash_of("notes")
    )
    assert (refused.reason, refused.message.text) == ("no_such", NEVER_CHANGED)


def test_a_place_to_send_to_comes_back_only_by_your_touch(bench: Bench) -> None:
    club = dataclasses.replace(
        NOTES, connector_tools=("chat__post",), sends=(CLUB,), name="Club"
    )
    bench.change(club)
    bench.change(dataclasses.replace(club, sends=()))
    shown = bench.hash_of("notes")
    refused = bench.refused("job.put_back", job="notes", job_hash=shown)
    assert refused.reason == "confirmation_needed"
    assert refused.challenge is not None and refused.challenge.level == "strong"
    assert "#club (C1)" in " ".join(line.text for line in refused.challenge.statement)
    assert bench.job("notes").sends == ()
    yes = Confirm(challenge=refused.challenge.id, proof=PresenceProof(by="touch_id"))
    bench.answered("job.put_back", job="notes", job_hash=shown, confirm=yes)
    assert bench.job("notes") == club


def test_a_job_changed_since_the_touch_was_asked_is_left(bench: Bench) -> None:
    club = dataclasses.replace(NOTES, connector_tools=("chat__post",), sends=(CLUB,))
    bench.change(club)
    bench.change(dataclasses.replace(club, sends=()))
    shown = bench.hash_of("notes")
    refused = bench.refused("job.put_back", job="notes", job_hash=shown)
    assert refused.challenge is not None
    bench.change(dataclasses.replace(LATER, name="Another"))
    yes = Confirm(challenge=refused.challenge.id, proof=PresenceProof(by="touch_id"))
    late = bench.refused("job.put_back", job="notes", job_hash=shown, confirm=yes)
    assert late.reason == "changed_since_shown"
    assert bench.job("notes").name == "Another"


def test_a_job_on_another_page_than_you_saw_is_left(bench: Bench) -> None:
    seen = bench.hash_of("notes")
    bench.change(LATER)
    refused = bench.refused("job.put_back", job="notes", job_hash=seen)
    assert refused.reason == "changed_since_shown"
    assert bench.job("notes") == LATER


def test_what_a_job_did_here_stays_here_when_its_old_model_is_elsewhere(
    bench: Bench,
) -> None:
    bench.change(dataclasses.replace(NOTES, model="frontier"))
    bench.change(dataclasses.replace(NOTES, model="local"))
    kept = dataclasses.replace(NOTES, model="local", kept_here=True)
    bench.change(kept, ByYou("made-up client"))
    refused = bench.refused(
        "job.put_back", job="notes", job_hash=bench.hash_of("notes")
    )
    assert (refused.reason, refused.message.text) == ("goes_out", BACK_GOES_OUT)
    assert bench.job("notes") == kept


def test_a_model_is_given_and_taken_away_by_a_press(bench: Bench) -> None:
    bench.answered("job.use_model", job="notes", model="local")
    assert bench.job("notes") == dataclasses.replace(NOTES, model="local")
    bench.answered("job.use_model", "req-2", job="notes", model="")
    assert bench.job("notes") == NOTES


def test_a_job_gets_a_paid_model_only_once_that_model_may_read_its_skill(
    bench: Bench,
) -> None:
    file = skill_file_text("trips", "How to plan a trip.", "Pack light.\n")
    stores = bench.version
    skill_in_use(stores, "trips", with_kept_mark(file))
    mine = dataclasses.replace(NOTES, skill="trips", model="local")
    bench.change(mine)
    found = bench.refused("job.use_model", job="notes", model="frontier")
    assert found.message.text == JOBS_STAYS.format("trips")
    assert bench.job("notes") == mine
    # An earlier text of it that every model may read is enough to go on with.
    (stores.own_dir / "skills" / "trips" / "SHARED.md").write_text(file)
    put_in_use(stores)
    bench.answered("job.use_model", "req-2", job="notes", model="frontier")
    assert bench.job("notes").model == "frontier"


def test_a_job_does_not_go_back_to_a_skill_its_model_may_not_read(bench: Bench) -> None:
    file = skill_file_text("trips", "How to plan a trip.", "Pack light.\n")
    stores = bench.version
    skill_in_use(stores, "trips", with_kept_mark(file))
    bench.change(dataclasses.replace(NOTES, skill="trips"))
    bench.change(NOTES)
    shown = bench.hash_of("notes")
    found = bench.refused("job.put_back", job="notes", job_hash=shown)
    assert (found.reason, found.message.text) == (
        "goes_out",
        JOBS_STAYS.format("trips"),
    )
    skill_in_use(stores, "trips", file)
    bench.back("req-2")
    assert bench.job("notes").skill == "trips"


@pytest.mark.parametrize("model", ["frontier", ""])
def test_what_is_kept_here_goes_to_a_paid_model_only_by_your_yes(
    bench: Bench, model: str
) -> None:
    kept = dataclasses.replace(NOTES, model="local", kept_here=True)
    bench.change(kept)
    if model == "":
        # With no model of its own a kept job goes on here, so nothing goes out.
        bench.answered("job.use_model", job="notes", model=model)
        assert bench.job("notes").kept_here
        return
    refused = bench.refused("job.use_model", job="notes", model=model)
    assert (refused.reason, refused.message.text) == ("goes_out", GOES_OUT)
    assert bench.job("notes") == kept
    bench.answered("job.use_model", "req-2", job="notes", model=model, send_out=True)
    given = bench.job("notes")
    assert (given.model, given.kept_here) == ("frontier", False)
    assert given.sent_out_at == utc_text(bench.clock.now())


def test_a_model_the_settings_do_not_have_is_refused(bench: Bench) -> None:
    refused = bench.refused("job.use_model", job="notes", model="made-up")
    assert refused.reason == "bad_job"
    assert "made-up is not in your settings" in refused.message.text
    assert bench.job("notes") == NOTES


def test_a_paid_model_with_no_key_is_refused_either_way(tmp_path: Path) -> None:
    # A run passes such a model over, so another would answer than the one you chose.
    paid = dataclasses.replace(NOTES, model="frontier")
    made = job_act_bench(tmp_path, (paid,), settings=with_paid_first(), keys=())
    bench = Bench(**vars(made))
    bench.change(dataclasses.replace(NOTES, model="local"))
    shown = bench.hash_of("notes")
    back = bench.refused("job.put_back", job="notes", job_hash=shown)
    given = bench.refused("job.use_model", "req-2", job="notes", model="frontier")
    assert back.reason == given.reason == "no_key"
    assert back.message.text == NO_KEY
    assert bench.job("notes").model == "local"
    made.connection.close()


def test_a_job_that_is_not_there_is_refused(bench: Bench) -> None:
    gone = bench.refused("job.use_model", job="made-up", model="local")
    assert gone.message.text == NO_SUCH_JOB
    gone = bench.refused("job.put_back", job="made-up", job_hash="a" * 64)
    assert gone.message.text == NO_SUCH_JOB


def test_the_job_changed_as_it_is_saved_is_left(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Another writer comes between the plan and its save.
    before = bench.acts.save
    put = JobPut(LATER, job_hash(job_json(NOTES)), ByRun("chat-1", "run-1"))
    at = utc_text(bench.clock.now())

    async def late(*args: Any, **more: Any) -> object:
        assert await SqliteJobStore(bench.connection).put(put, at) is None
        return await before(*args, **more)

    monkeypatch.setattr(bench.acts, "save", late)
    refused = bench.refused("job.use_model", job="notes", model="local")
    assert (refused.reason, refused.message.text) == ("changed_since_shown", CHANGED)
    assert bench.job("notes") == LATER
