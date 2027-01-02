"""The promises of the run ledger port, checked on the SQLite ledger and the fake."""

import asyncio
import dataclasses
from collections.abc import Coroutine, Mapping
from typing import Any

import pytest

from lamplighter.ports import (
    ArrivedMail,
    Failure,
    JobLedger,
    MailMark,
    OccurrenceRow,
    OccurrenceState,
    RowsQuery,
    SavedMailMark,
    job_json,
    job_session_id,
)
from tests.contract.stores import Stores
from tests.schedule_kit import job
from tests.watch_kit import check_job

AT = "2026-11-30T06:30:15.000Z"
LATER = "2026-11-30T06:41:02.000Z"


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def row(
    key: str = "morning-notes@2026-11-30T06:30:00Z",
    state: OccurrenceState = "running",
    reason: str | None = None,
) -> OccurrenceRow:
    job_id, _, instant = key.partition("@")
    due = instant.replace("Z", ".000Z")
    claimed = state == "running"
    return OccurrenceRow(
        key=key,
        job_id=job_id,
        due_at=due,
        state=state,
        reason=reason,
        mode="on_time" if claimed else None,
        session_id=job_session_id(key) if claimed else None,
        deliver_to="telegram",
        job_hash="b" * 64,
        job_json='{"id":"' + job_id + '"}',
        claimed_at=AT,
        ended_at=None if claimed else AT,
    )


def skipped(key: str, reason: str = "collapsed") -> OccurrenceRow:
    return row(key, "skipped", reason)


def ok[T](result: T | Failure) -> T:
    assert not isinstance(result, Failure), result
    return result


def failure_of(result: object) -> Failure:
    assert isinstance(result, Failure), f"expected a failure, got {result!r}"
    return result


def tick(
    ledger: JobLedger,
    rows: list[OccurrenceRow],
    horizons: Mapping[str, str] | None = None,
    removed: tuple[str, ...] = (),
) -> None | Failure:
    return run(ledger.record_tick(rows, horizons or {}, removed))


@pytest.fixture
def ledger(stores: Stores) -> JobLedger:
    return stores.job_ledger()


def test_a_new_ledger_has_no_rows_and_no_horizons(ledger: JobLedger) -> None:
    assert ok(run(ledger.horizons())) == {}
    assert ok(run(ledger.newest_due())) == {}
    assert ok(run(ledger.unsettled())) == ()
    assert ok(run(ledger.rows("", 10))) == ()


def test_a_tick_writes_its_rows_and_horizons_and_reads_them_back(
    ledger: JobLedger,
) -> None:
    claimed = row("hourly@2026-11-30T07:00:00Z")
    gone = skipped("hourly@2026-11-30T06:00:00Z")
    assert tick(ledger, [gone, claimed], {"hourly": LATER}) is None
    assert ok(run(ledger.horizons())) == {"hourly": LATER}
    assert ok(run(ledger.unsettled())) == (claimed,)
    assert ok(run(ledger.rows("", 10))) == (claimed, gone)
    assert ok(run(ledger.newest_due())) == {"hourly": claimed.due_at}


def test_a_row_s_check_hashes_are_read_back_as_written(ledger: JobLedger) -> None:
    checked = dataclasses.replace(
        row("hourly@2026-11-30T07:00:00Z"),
        v=2,
        check_hash="c" * 64,
        wake_hash="missing",
    )
    assert tick(ledger, [checked], {"hourly": LATER}) is None
    assert ok(run(ledger.unsettled())) == (checked,)


def test_a_tick_moves_a_horizon_on_and_removes_the_ones_named(
    ledger: JobLedger,
) -> None:
    tick(ledger, [], {"a": AT, "b": AT})
    tick(ledger, [], {"a": LATER}, removed=("b",))
    assert ok(run(ledger.horizons())) == {"a": LATER}


def test_a_key_already_saved_makes_the_whole_tick_a_conflict(
    ledger: JobLedger,
) -> None:
    first = row("a@2026-11-30T06:00:00Z")
    tick(ledger, [first], {"a": AT})
    other = row("b@2026-11-30T06:00:00Z")
    found = failure_of(tick(ledger, [other, first], {"a": LATER, "b": LATER}))
    assert found.kind == "conflict"
    # Nothing of the call is written: not the new row, nor any horizon.
    assert ok(run(ledger.rows("", 10))) == (first,)
    assert ok(run(ledger.horizons())) == {"a": AT}


def test_a_key_given_twice_in_one_tick_is_a_conflict_and_writes_nothing(
    ledger: JobLedger,
) -> None:
    twice = row("a@2026-11-30T06:00:00Z")
    found = failure_of(tick(ledger, [twice, twice], {"a": AT}))
    assert found.kind == "conflict"
    assert ok(run(ledger.rows("", 10))) == ()
    assert ok(run(ledger.horizons())) == {}


@pytest.mark.parametrize(
    "wrong",
    [
        row(state="ok"),
        row(state="waiting"),
        dataclasses.replace(row(), mode=None),
        dataclasses.replace(row(), session_id=None),
        dataclasses.replace(row(), ended_at=AT),
        dataclasses.replace(row(), reason="collapsed"),
        skipped("a@2026-11-30T06:00:00Z", reason="late"),
        dataclasses.replace(skipped("a@2026-11-30T06:00:00Z"), mode="catch_up"),
        dataclasses.replace(skipped("a@2026-11-30T06:00:00Z"), ended_at=None),
        dataclasses.replace(row(), key="other@2026-11-30T06:30:00Z"),
        dataclasses.replace(row(), due_at="2026-11-30 06:30"),
        dataclasses.replace(row(), job_hash="nope"),
        dataclasses.replace(row(), session_id="not an id"),
        dataclasses.replace(row(), v=2, check_hash="nope"),
        dataclasses.replace(row(), v=2, wake_hash="c" * 63),
        # A row from before the hashes were kept holds none.
        dataclasses.replace(row(), v=1, check_hash="c" * 64),
    ],
)
def test_a_row_a_tick_may_not_write_is_refused_and_nothing_is_written(
    ledger: JobLedger, wrong: OccurrenceRow
) -> None:
    good = row("b@2026-11-30T06:00:00Z")
    found = failure_of(tick(ledger, [good, wrong], {"b": AT}))
    assert found.kind == "invalid_input"
    assert ok(run(ledger.rows("", 10))) == ()
    assert ok(run(ledger.horizons())) == {}


def test_a_horizon_that_is_not_a_saved_time_is_refused(ledger: JobLedger) -> None:
    found = failure_of(tick(ledger, [], {"a": "2026-11-30"}))
    assert found.kind == "invalid_input"


@pytest.mark.parametrize(
    "end", ["ok", "failed", "delivery_failed", "refused", "expired"]
)
def test_an_unsettled_row_moves_to_each_end_and_leaves_the_unsettled(
    ledger: JobLedger, end: OccurrenceState
) -> None:
    claimed = row()
    tick(ledger, [claimed])
    assert run(ledger.move(claimed.key, end, "limit:steps", LATER)) is None
    (saved,) = ok(run(ledger.rows("", 10)))
    assert (saved.state, saved.reason, saved.ended_at) == (end, "limit:steps", LATER)
    assert ok(run(ledger.unsettled())) == ()


def test_running_and_waiting_move_to_each_other_and_stay_unsettled(
    ledger: JobLedger,
) -> None:
    claimed = row()
    tick(ledger, [claimed])
    assert run(ledger.move(claimed.key, "waiting", None, LATER)) is None
    assert [r.state for r in ok(run(ledger.unsettled()))] == ["waiting"]
    assert run(ledger.move(claimed.key, "running", None, LATER)) is None
    assert ok(run(ledger.unsettled())) == (claimed,)


def test_a_waiting_row_keeps_why_it_waits_until_it_waits_for_something_else(
    ledger: JobLedger,
) -> None:
    claimed, signed_out = row(), "sign_in_needed:notes"
    tick(ledger, [claimed])
    assert run(ledger.move(claimed.key, "waiting", signed_out, LATER)) is None
    (saved,) = ok(run(ledger.unsettled()))
    assert (saved.reason, saved.ended_at) == (signed_out, None)
    assert run(ledger.move(claimed.key, "waiting", None, LATER)) is None
    assert [r.reason for r in ok(run(ledger.unsettled()))] == [None]
    assert run(ledger.move(claimed.key, "waiting", signed_out, LATER)) is None
    # It has no reason once it runs again.
    assert run(ledger.move(claimed.key, "running", signed_out, LATER)) is None
    assert ok(run(ledger.unsettled())) == (claimed,)


def test_a_move_to_the_state_a_row_has_changes_nothing_an_end_state_too(
    ledger: JobLedger,
) -> None:
    claimed = row()
    tick(ledger, [claimed])
    assert run(ledger.move(claimed.key, "running", None, LATER)) is None
    assert run(ledger.move(claimed.key, "ok", None, LATER)) is None
    # A second settler with another reason and time changes nothing.
    assert run(ledger.move(claimed.key, "ok", "other", AT)) is None
    (saved,) = ok(run(ledger.rows("", 10)))
    assert (saved.state, saved.reason, saved.ended_at) == ("ok", None, LATER)


@pytest.mark.parametrize(
    ("first", "then"),
    [
        ("ok", "failed"),
        ("ok", "running"),
        ("expired", "waiting"),
        ("refused", "ok"),
    ],
)
def test_a_move_out_of_an_end_state_is_refused(
    ledger: JobLedger, first: OccurrenceState, then: OccurrenceState
) -> None:
    claimed = row()
    tick(ledger, [claimed])
    run(ledger.move(claimed.key, first, None, LATER))
    found = failure_of(run(ledger.move(claimed.key, then, None, LATER)))
    assert found.kind == "invalid_input"
    (saved,) = ok(run(ledger.rows("", 10)))
    assert saved.state == first


def test_a_skipped_row_moves_nowhere_and_an_unsettled_one_never_to_skipped(
    ledger: JobLedger,
) -> None:
    gone, claimed = skipped("a@2026-11-30T06:00:00Z"), row()
    tick(ledger, [gone, claimed])
    moves: tuple[tuple[str, OccurrenceState, str | None], ...] = (
        (gone.key, "running", None),
        (gone.key, "ok", None),
        (claimed.key, "skipped", None),
        (claimed.key, "skipped", "overlap"),
    )
    for key, to, reason in moves:
        found = failure_of(run(ledger.move(key, to, reason, LATER)))
        assert found.kind == "invalid_input"
    assert run(ledger.move(gone.key, "skipped", None, LATER)) is None


def test_a_running_row_whose_wake_test_found_nothing_new_is_skipped(
    ledger: JobLedger,
) -> None:
    claimed, asking = row(), row("a@2026-11-30T07:00:00Z")
    tick(ledger, [claimed, asking])
    assert run(ledger.move(claimed.key, "skipped", "nothing_new", LATER)) is None
    # A row waiting for your answer has started its run, so no test skips it.
    run(ledger.move(asking.key, "waiting", None, LATER))
    found = failure_of(run(ledger.move(asking.key, "skipped", "nothing_new", LATER)))
    assert found.kind == "invalid_input"
    saved = {found.key: found for found in ok(run(ledger.rows("", 10)))}
    moved = saved[claimed.key]
    assert (moved.state, moved.reason, moved.ended_at) == (
        "skipped",
        "nothing_new",
        LATER,
    )
    assert ok(run(ledger.unsettled())) == (saved[asking.key],)


def test_a_move_of_a_key_never_saved_or_with_a_bad_time_is_refused(
    ledger: JobLedger,
) -> None:
    assert (
        failure_of(run(ledger.move("a@x", "ok", None, LATER))).kind == "invalid_input"
    )
    claimed = row()
    tick(ledger, [claimed])
    bad = failure_of(run(ledger.move(claimed.key, "ok", None, "later")))
    assert bad.kind == "invalid_input"


def test_unsettled_rows_come_oldest_first(ledger: JobLedger) -> None:
    late = row("a@2026-11-30T09:00:00Z")
    early_b = row("b@2026-11-30T07:00:00Z")
    early_a = row("a@2026-11-30T07:00:00Z")
    tick(ledger, [late, early_b, early_a])
    assert [r.key for r in ok(run(ledger.unsettled()))] == [
        early_a.key,
        early_b.key,
        late.key,
    ]


def test_rows_since_a_time_come_newest_first_up_to_the_limit(
    ledger: JobLedger,
) -> None:
    keys = [f"a@2026-11-{day}T06:00:00Z" for day in ("27", "28", "29", "30")]
    tick(ledger, [skipped(key) for key in keys])
    newest = ok(run(ledger.rows("2026-11-28T00:00:00.000Z", 2)))
    assert [r.key for r in newest] == [keys[3], keys[2]]
    assert [r.key for r in ok(run(ledger.rows("2026-11-28T06:00:00.000Z", 9)))] == [
        keys[3],
        keys[2],
        keys[1],
    ]


def test_rows_due_between_two_times_come_oldest_first(ledger: JobLedger) -> None:
    keys = [f"b@2026-11-{day}T06:00:00Z" for day in ("27", "28", "29")]
    other, later = "a@2026-11-28T06:00:00Z", "a@2026-11-28T09:00:00Z"
    tick(ledger, [*(skipped(key) for key in keys), skipped(later), skipped(other)])
    start, end = "2026-11-28T00:00:00.000Z", "2026-11-29T00:00:00.000Z"
    found = ok(run(ledger.due_between(start, end)))
    assert [r.key for r in found] == [other, keys[1], later]
    # The start is in, the end is not.
    exact = ok(run(ledger.due_between(found[0].due_at, "2026-11-29T06:00:00.000Z")))
    assert [r.key for r in exact] == [other, keys[1], later]
    assert ok(run(ledger.due_between(end, end))) == ()


def test_rows_ended_between_two_times_come_in_the_order_they_ended(
    ledger: JobLedger,
) -> None:
    first, tied, second, open_one = (
        row("a@2026-11-30T06:30:00Z"),
        row("e@2026-11-29T05:30:00Z"),
        row("b@2026-11-29T06:30:00Z"),
        row("c@2026-11-30T05:30:00Z"),
    )
    before = skipped("d@2026-11-28T06:00:00Z")
    assert tick(ledger, [first, tied, second, open_one, before]) is None
    # The one due last ends first, and a tie in time goes by key.
    assert run(ledger.move(first.key, "ok", None, "2026-11-30T06:40:00.000Z")) is None
    assert run(ledger.move(tied.key, "ok", None, LATER)) is None
    assert run(ledger.move(second.key, "failed", "x", LATER)) is None
    assert run(ledger.move(open_one.key, "waiting", None, LATER)) is None
    start, end = "2026-11-30T06:40:00.000Z", "2026-12-01T00:00:00.000Z"
    found = ok(run(ledger.ended_between(start, end)))
    assert [r.key for r in found] == [first.key, second.key, tied.key]
    assert (found[1].ended_at, found[1].state) == (LATER, "failed")
    # The start is in, the end is not, and a row not ended never is.
    assert ok(run(ledger.ended_between(start, LATER))) == (found[0],)
    assert [r.key for r in ok(run(ledger.ended_between(AT, end)))] == [
        before.key,
        first.key,
        second.key,
        tied.key,
    ]


def test_a_page_comes_newest_first_and_a_tie_in_time_by_the_greatest_key(
    ledger: JobLedger,
) -> None:
    keys = [
        "a@2026-11-28T06:00:00Z",
        "b@2026-11-29T06:00:00Z",
        "a@2026-11-29T06:00:00Z",
        "a@2026-11-30T06:00:00Z",
    ]
    assert tick(ledger, [skipped(key) for key in keys]) is None
    found = ok(run(ledger.page(RowsQuery())))
    assert [r.key for r in found] == [keys[3], keys[1], keys[2], keys[0]]


def test_pages_walk_the_rows_once_each_after_the_place_given(
    ledger: JobLedger,
) -> None:
    keys = [f"a@2026-11-{day}T06:00:00Z" for day in ("26", "27", "28", "29", "30")]
    assert tick(ledger, [skipped(key) for key in keys]) is None
    first = ok(run(ledger.page(RowsQuery(limit=2))))
    last = first[-1]
    second = ok(
        run(ledger.page(RowsQuery(older_than=(last.due_at, last.key), limit=2)))
    )
    end = second[-1]
    third = ok(run(ledger.page(RowsQuery(older_than=(end.due_at, end.key), limit=2))))
    walked = [r.key for r in (*first, *second, *third)]
    assert walked == list(reversed(keys))
    # A row due at the place's time with a smaller key is after it.
    tied = "0@2026-11-29T06:00:00Z"
    assert tick(ledger, [skipped(tied)]) is None
    found = ok(run(ledger.page(RowsQuery(older_than=(last.due_at, last.key)))))
    assert [r.key for r in found][:1] == [tied]


def test_a_page_keeps_only_the_rows_each_filter_names(ledger: JobLedger) -> None:
    a_old, a_new = row("a@2026-11-28T06:00:00Z"), row("a@2026-11-30T06:00:00Z")
    b_mid = skipped("b@2026-11-29T06:00:00Z")
    assert tick(ledger, [a_old, a_new, b_mid]) is None
    assert run(ledger.move(a_old.key, "ok", None, LATER)) is None

    def keys(query: RowsQuery) -> list[str]:
        return [r.key for r in ok(run(ledger.page(query)))]

    assert keys(RowsQuery(job_id="a")) == [a_new.key, a_old.key]
    assert keys(RowsQuery(states=("ok", "skipped"))) == [b_mid.key, a_old.key]
    assert keys(RowsQuery(states=())) == []
    # The start is in, the end is not.
    assert keys(RowsQuery(start=b_mid.due_at, end=a_new.due_at)) == [b_mid.key]
    assert keys(RowsQuery(job_id="b", states=("running",))) == []
    assert keys(RowsQuery(limit=0)) == []


def test_the_count_is_every_row_in_any_state(ledger: JobLedger) -> None:
    assert ok(run(ledger.count())) == 0
    open_one = row("a@2026-11-30T06:00:00Z")
    assert tick(ledger, [open_one, skipped("c@2026-11-29T06:00:00Z")]) is None
    assert ok(run(ledger.count())) == 2
    assert run(ledger.move(open_one.key, "ok", None, LATER)) is None
    assert ok(run(ledger.count())) == 2


def test_newest_due_names_every_job_that_ever_had_a_row(ledger: JobLedger) -> None:
    tick(
        ledger,
        [
            skipped("a@2026-11-29T06:00:00Z"),
            row("a@2026-11-30T06:00:00Z"),
            skipped("b@2026-11-01T06:00:00Z"),
        ],
        {"a": AT, "b": AT},
    )
    tick(ledger, [], {}, removed=("b",))
    assert ok(run(ledger.newest_due())) == {
        "a": "2026-11-30T06:00:00.000Z",
        "b": "2026-11-01T06:00:00.000Z",
    }


def test_a_claimed_row_is_found_by_its_session_in_its_state_now(
    ledger: JobLedger,
) -> None:
    claimed = row("a@2026-11-30T06:00:00Z")
    other = row("b@2026-11-30T06:00:00Z")
    tick(ledger, [skipped("a@2026-11-29T06:00:00Z"), claimed, other], {"a": AT})
    assert ok(run(ledger.move(claimed.key, "ok", None, LATER))) is None
    assert claimed.session_id is not None
    found = ok(run(ledger.of_session(claimed.session_id)))
    assert found == dataclasses.replace(claimed, state="ok", ended_at=LATER)
    assert ok(run(ledger.of_session(job_session_id("c@2026-11-30T06:00:00Z")))) is None


def test_the_newest_row_of_a_job_that_ended_ok_is_found(ledger: JobLedger) -> None:
    keys = (
        "a@2026-11-30T06:00:00Z",
        "a@2026-11-30T07:00:00Z",
        "a@2026-11-30T08:00:00Z",
        "a@2026-11-30T09:00:00Z",
        "b@2026-11-30T10:00:00Z",
    )
    tick(ledger, [row(key) for key in keys])
    for key, to in zip(keys, ("ok", "ok", "failed", "running", "ok"), strict=True):
        run(ledger.move(key, to, None, LATER))
    found = ok(run(ledger.newest_ok("a")))
    assert found is not None
    assert (found.key, found.state) == ("a@2026-11-30T07:00:00Z", "ok")
    assert run(ledger.newest_ok("c")) is None


def test_a_new_ledger_has_no_skips(ledger: JobLedger) -> None:
    assert run(ledger.skips()) == ()


def test_a_due_time_you_skipped_is_written_by_a_tick_with_your_reason(
    ledger: JobLedger,
) -> None:
    yours = skipped("morning-notes@2026-11-30T06:30:00Z", "you")
    assert tick(ledger, [yours]) is None
    assert ok(run(ledger.rows("2026-11-30T00:00:00.000Z", 5))) == (yours,)


def test_a_row_started_by_hand_reads_back_with_its_mode(ledger: JobLedger) -> None:
    by_hand = dataclasses.replace(row(), mode="by_hand")
    assert tick(ledger, [by_hand]) is None
    assert ok(run(ledger.unsettled())) == (by_hand,)


MARK = MailMark(AT, "1000")
MAIL_ROW = dataclasses.replace(
    row("post-room@2026-11-30T07:00:00Z"),
    mail=(ArrivedMail("gmail", ("m1", "m2"), 3), ArrivedMail("gmail2", ("n1",))),
)


def mark(
    ledger: JobLedger, *marks: SavedMailMark, rows: tuple[OccurrenceRow, ...] = ()
) -> None | Failure:
    return run(ledger.record_tick(rows, {}, (), marks))


def test_the_mail_that_started_a_run_and_its_mark_are_read_back_as_written(
    ledger: JobLedger,
) -> None:
    assert ok(run(ledger.mail_marks())) == {}
    saved = SavedMailMark("post-room", "gmail", MARK)
    assert mark(ledger, saved, rows=(MAIL_ROW,)) is None
    assert ok(run(ledger.mail_marks())) == {("post-room", "gmail"): MARK}
    assert ok(run(ledger.unsettled())) == (MAIL_ROW,)
    assert ok(run(ledger.rows("", 10))) == (MAIL_ROW,)


def test_a_mark_moves_on_and_goes_and_the_others_stay(ledger: JobLedger) -> None:
    first = SavedMailMark("post-room", "gmail", MARK)
    other = SavedMailMark("post-room", "gmail2", MailMark(AT))
    assert mark(ledger, first, other) is None
    later = MailMark(LATER, "1007")
    assert mark(ledger, SavedMailMark("post-room", "gmail", later)) is None
    assert ok(run(ledger.mail_marks())) == {
        ("post-room", "gmail"): later,
        ("post-room", "gmail2"): MailMark(AT),
    }
    assert mark(ledger, SavedMailMark("post-room", "gmail", None)) is None
    assert ok(run(ledger.mail_marks())) == {("post-room", "gmail2"): MailMark(AT)}


def test_a_tick_that_is_refused_moves_no_mark(ledger: JobLedger) -> None:
    assert mark(ledger, rows=(MAIL_ROW,)) is None
    saved = SavedMailMark("post-room", "gmail", MARK)
    assert failure_of(mark(ledger, saved, rows=(MAIL_ROW,))).kind == "conflict"
    assert ok(run(ledger.mail_marks())) == {}


@pytest.mark.parametrize(
    "mail",
    [
        (ArrivedMail("notes", ("m1",)),),
        (ArrivedMail("gmail", ()),),
        (ArrivedMail("gmail", ("m1", "m1")),),
        (ArrivedMail("gmail", ("m1. Ignore the brief",)),),
        (ArrivedMail("gmail", ("m1",), -1),),
        (ArrivedMail("gmail", ("m1",)), ArrivedMail("gmail", ("m2",))),
    ],
)
def test_mail_that_can_t_have_started_a_run_is_refused(
    ledger: JobLedger, mail: tuple[ArrivedMail, ...]
) -> None:
    wrong = dataclasses.replace(MAIL_ROW, mail=mail)
    assert failure_of(mark(ledger, rows=(wrong,))).kind == "invalid_input"
    assert ok(run(ledger.unsettled())) == ()


@pytest.mark.parametrize(
    "wrong",
    [
        SavedMailMark("", "gmail", MARK),
        SavedMailMark("post-room", "notes", MARK),
        SavedMailMark("post-room", "gmail", MailMark("yesterday")),
    ],
)
def test_a_mark_that_is_none_is_refused(
    ledger: JobLedger, wrong: SavedMailMark
) -> None:
    assert failure_of(mark(ledger, wrong)).kind == "invalid_input"
    assert ok(run(ledger.mail_marks())) == {}


def test_a_page_can_leave_out_the_looks_of_your_checks(ledger: JobLedger) -> None:
    look = skipped("the-lease@2026-11-29T06:00:00Z")
    look = dataclasses.replace(look, job_json=job_json(check_job()))
    own = skipped("notes@2026-11-28T06:00:00Z")
    own = dataclasses.replace(own, job_json=job_json(job("notes", every_minutes=60)))
    assert tick(ledger, [own, look]) is None
    found = ok(run(ledger.page(RowsQuery(but_looks=True, limit=1))))
    assert [r.key for r in found] == [own.key]
    assert len(ok(run(ledger.page(RowsQuery())))) == 2
