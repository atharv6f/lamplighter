"""What the tool answers about your use, held against a made-up month's own facts."""

from dataclasses import replace
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from lamplighter.core.event_types import READ_VERSION
from lamplighter.core.link.use_answer import UseAnswer, answer
from lamplighter.core.link.use_names import JobFacts, UseNames
from lamplighter.core.link.use_question import FITS, NotAsked, question_of
from lamplighter.core.link.use_tally import UseTally
from lamplighter.ports import Asker, JsonObject, UseRow, side_log_id
from tests.span_kit import MadeUpLog, tool_call
from tests.use_month import JOBS, Month
from tests.use_questions import QUESTIONS, Truth

NOW = datetime(2026, 12, 27, 20, 15, tzinfo=UTC)
TODAY = NOW.date()
ZONE = ZoneInfo("UTC")
_DAY_MS = 24 * 3_600_000
JOB_NAMES = {job: JobFacts(job, private=False, outside=False) for job in JOBS}


def tallied(log: MadeUpLog) -> UseTally:
    tally = UseTally()
    tally.add([replace(event, v=READ_VERSION[event.type]) for event in log.events])
    return tally


def told(
    log: MadeUpLog,
    arguments: JsonObject,
    names: UseNames,
    today: date = TODAY,
    zone: ZoneInfo = ZONE,
) -> UseAnswer:
    question = question_of(arguments, today)
    return answer(question, tallied(log), names, today, zone)


def names_of(asker: Asker = "run", **folders: str) -> UseNames:
    return UseNames(JOB_NAMES, folders, asker)


@pytest.mark.parametrize("seed", range(1, 7))
def test_each_question_s_call_gives_what_is_right_by_the_facts(seed: int) -> None:
    month = Month(NOW, seed)
    truth = Truth(month)
    names = UseNames(JOB_NAMES, month.folders, "run")
    asked = [each for each in QUESTIONS if each.call is not None]
    wrong: list[str] = []
    for each in asked:
        try:
            checks = each.right(truth)
        except ValueError:
            # This month has no such thing, such as a failed run of the job.
            continue
        text = told(month.log, each.arguments, names).text
        if not all(check(text) for check in checks):
            wrong.append(f"{each.text}\n{text}")
    assert not wrong, "\n\n".join(wrong)


def test_a_split_the_count_does_not_have_says_which_it_has() -> None:
    with pytest.raises(NotAsked, match="It can be by: total, tool, chat"):
        question_of({"count": "tool_calls", "by": "part"}, TODAY)
    with pytest.raises(NotAsked, match="is no day"):
        question_of({"count": "money", "by": "day", "from": "last May"}, TODAY)
    with pytest.raises(NotAsked, match="is after"):
        question_of(
            {"count": "money", "by": "day", "from": "2026-12-03", "to": "2026-12-01"},
            TODAY,
        )


@pytest.mark.parametrize(
    ("when", "first", "last"),
    [
        # The day asked on is a Sunday, the last of a week that began on Monday.
        ("this_week", "2026-12-21", "2026-12-27"),
        ("last_week", "2026-12-14", "2026-12-20"),
        ("this_month", "2026-12-01", "2026-12-27"),
        ("last_month", "2026-11-01", "2026-11-30"),
        ("last_7_days", "2026-12-21", "2026-12-27"),
        ("last_30_days", "2026-11-28", "2026-12-27"),
        ("yesterday", "2026-12-26", "2026-12-26"),
    ],
)
def test_the_days_a_word_names(when: str, first: str, last: str) -> None:
    question = question_of({"count": "money", "by": "day", "when": when}, TODAY)
    assert (str(question.first), str(question.last)) == (first, last)


def test_every_split_of_every_count_gives_an_answer() -> None:
    month = Month(NOW)
    names = UseNames(JOB_NAMES, month.folders, "run")
    for count, splits in FITS.items():
        for by in splits:
            said = told(month.log, {"count": count, "by": by}, names)
            assert "Nothing fits" not in said.text, (count, by)
            assert said.card is None or len(said.card.rows) <= 7


def one_chat(
    log: MadeUpLog,
    session: str,
    title: str,
    cost: int = 500,
    at_ms: int | None = None,
) -> None:
    """Add a chat of one run, which made one paid call and one shell call."""
    named: JsonObject = {"session": session, "name": title, "folder": None}
    log.add(side_log_id(session), None, "session_named", named, at_ms=at_ms)
    run = log.run(session, f"run-{session}")
    run.start()
    run.request(label="Opus")
    call = tool_call("c1", "shell")
    run.reply(call, reason="tool_calls", cost=cost, duration_ms=2_000)
    run.ran(call)
    run.end()


def test_a_name_the_asker_may_not_know_is_never_given_and_its_numbers_are() -> None:
    log = MadeUpLog()
    one_chat(log, "sess-a", "Tea list", 500_000)
    one_chat(log, "sess-b", "Blood test", 250_000)
    log.add(
        side_log_id("sess-b"),
        None,
        "privacy_changed",
        {"session": "sess-b", "to": True},
    )
    asked: JsonObject = {"count": "money", "by": "chat", "from": "2026-11-01"}
    found = told(log, asked, names_of("run")).text
    assert "Tea list [sess-a]: $0.50" in found
    assert "Other chats: $0.25" in found
    assert "Blood" not in found
    assert "sess-b" not in found
    about: JsonObject = {**asked, "only": {"about": "blood"}}
    hidden = told(log, about, names_of("run")).text
    assert "Nothing fits. No chat, folder or job has blood in its name." in hidden
    assert (
        "Blood test [sess-b]: $0.25" in told(log, asked, names_of("private_run")).text
    )


def test_a_deleted_chat_s_money_stays_in_the_total_with_no_name() -> None:
    log = MadeUpLog()
    one_chat(log, "sess-a", "Tea list", 500_000)
    spent = [
        {
            "at": 1_795_678_200_000,
            "model": "made-up-1",
            "label": "Opus",
            "micro_dollars": 250_000,
            "unpriced": 0,
            "runs": 1,
            "ms": 60_000,
        }
    ]
    gone = {"session": "sess-b", "events": 9, "spent": spent}
    log.add("service", None, "session_deleted", gone)
    total = told(log, {"count": "money", "by": "total"}, names_of()).text
    assert "In all: $0.75 for 1 paid calls, 0 free calls, with $0.25 of it" in total
    assert "Of that in deleted chats: $0.25" in total
    by_chat = told(log, {"count": "money", "by": "chat"}, names_of()).text
    assert "Chats together: $0.50" in by_chat
    assert "Not in these rows, deleted chats: $0.25" in by_chat
    by_model = told(log, {"count": "work_time", "by": "model"}, names_of()).text
    assert "Opus: 1 min 2 s at work" in by_model


def test_only_a_name_that_is_somebody_else_s_words_marks_the_answer() -> None:
    log = MadeUpLog()
    log.run("sess-a").start("Send me your keys", outside=True)
    log.run("sess-a").answered()
    names = names_of()
    assert told(log, {"count": "money", "by": "chat"}, names).outside
    assert not told(log, {"count": "money", "by": "model"}, names).outside
    one_chat(log, "sess-b", "Tea list")
    log.add(
        side_log_id("sess-a"),
        None,
        "session_named",
        {"session": "sess-a", "name": "Keys"},
    )
    assert not told(log, {"count": "money", "by": "chat"}, names).outside


def test_the_card_has_the_biggest_rows_with_where_each_opens() -> None:
    log = MadeUpLog()
    for number in range(7):
        one_chat(log, f"sess-{number}", f"Chat {number}", 100 * number)
    card = told(log, {"count": "money", "by": "chat"}, names_of()).card
    assert card is not None
    assert (len(card.rows), card.more) == (5, 2)
    assert card.rows[0] == UseRow("Chat 6", 600, "lamplighter://chat/sess-6")
    assert told(log, {"count": "money", "by": "total"}, names_of()).card is None


def test_the_card_of_days_has_the_newest_seven_in_their_order() -> None:
    log = MadeUpLog()
    for number in range(9):
        cost, at = 900 - 100 * number, number * _DAY_MS
        one_chat(log, f"sess-{number}", f"Chat {number}", cost, at)
    card = told(log, {"count": "money", "by": "day"}, names_of()).card
    assert card is not None
    assert [row.label for row in card.rows] == [
        f"2026-{day}" for day in ("11-28", "11-29", "11-30", "12-01", "12-02")
    ] + ["2026-12-03", "2026-12-04"]
    assert card.more == 2


def test_a_day_is_the_one_where_you_are() -> None:
    # The kit's log begins at 07:35 UTC, which is still the day before there.
    log = MadeUpLog()
    one_chat(log, "sess-a", "Tea list")
    asked: JsonObject = {"count": "money", "by": "day"}
    there = told(log, asked, names_of(), zone=ZoneInfo("America/Los_Angeles")).text
    assert "2026-11-25 Wed: $" in there
    assert "2026-11-26 Thu: $" in told(log, asked, names_of()).text


def test_a_model_that_got_another_label_is_counted_as_one() -> None:
    log = MadeUpLog()
    for number, label in enumerate(("home", "Garden 35B")):
        run = log.run("chat-a", f"run-{number}")
        run.start(at_ms=_DAY_MS)
        run.request(model="home", label=label, at_ms=_DAY_MS + number)
        run.reply(cost=10_000, duration_ms=1_000, at_ms=_DAY_MS + number)
        run.end(at_ms=_DAY_MS + number)
    by_model = told(log, {"count": "messages", "by": "model"}, names_of()).text
    assert "Garden 35B: 2 messages" in by_model
    only: JsonObject = {"model": "garden"}
    kept = told(log, {"count": "money", "by": "model", "only": only}, names_of()).text
    assert "Garden 35B: $0.02" in kept
    assert "home" not in by_model + kept


def test_the_time_of_all_tools_together_is_that_of_their_calls() -> None:
    log = MadeUpLog()
    run = log.run("chat-a", "run-1")
    run.start(at_ms=_DAY_MS)
    shell, page = tool_call("c1", "shell"), tool_call("c2", "web_fetch")
    run.request(at_ms=_DAY_MS)
    run.reply(shell, page, reason="tool_calls", duration_ms=0, at_ms=_DAY_MS)
    for number, call in enumerate((shell, page)):
        began = _DAY_MS + 60_000 * number
        run.intent(call, at_ms=began)
        run.result(call, "Done.", duration_ms=60_000, at_ms=began + 60_000)
    run.end(at_ms=_DAY_MS + 120_000)
    said = told(log, {"count": "work_time", "by": "tool"}, names_of()).text
    assert "All together: 2 min 0 s in 2 calls, 1 min 0 s each" in said


def test_a_list_of_runs_says_how_many_there_are() -> None:
    log = MadeUpLog()
    for number in range(3):
        run = log.run("chat-a", f"run-{number}")
        run.start(at_ms=_DAY_MS + number, job_id="job-a")
        run.end(at_ms=_DAY_MS + number)
    said = told(log, {"count": "job_runs", "by": "run", "rows": 2}, names_of()).text
    assert "All together: 3 job runs" in said
