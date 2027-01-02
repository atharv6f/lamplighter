"""A job's setup as JSON: each rule of its fields, its defaults, and the older form."""

import dataclasses
import hashlib
import json

import pytest

from lamplighter.ports import (
    WEEKDAYS,
    AtTimes,
    Every,
    JobLayout,
    JobPut,
    JsonObject,
    JsonValue,
    Once,
    ScheduledJob,
    SendLine,
    ToldLine,
    Until,
    canonical_json,
    job_fields,
    job_from_fields,
    job_from_json,
    job_hash,
    job_json,
    micro_dollars,
    name_from_id,
    starts_asked,
    told_text,
)
from lamplighter.ports.job_check import check_job_put
from tests.memory_kit import YOU

TIMES_RULE = "times must be a list of 1 to 24 different times HH:MM, 00:00 to 23:59"
DAYS_RULE = (
    "days must be a list of 1 to 7 different days of mon, tue, wed, thu, fri, sat, sun"
)
ONCE_RULE = "once must be a local time YYYY-MM-DD HH:MM, in the years 2000 to 2999"
EVERY_RULE = "every_minutes must be a whole number from 5 to 1440"
NO_START = "it needs one of times, every_minutes and once, or on_email"
START_RULE = (
    "a start must be a kind and its fields: times and days, minutes, at, or account"
    " and senders"
)
STARTS_RULE = "starts must be a list of 1 to 8 different starts"
ID_RULE = (
    "id must be 1 to 40 characters of a to z, 0 to 9 and -, starting with a letter"
)
NAME_RULE = "name must be 1 to 60 characters on a line"
ZONE_RULE = "zone must be a time zone name, and not localtime"
TOLD_RULE = (
    "what it is told must be 1 to 50 lines, each a text and, when it came from a"
    " chat, that chat and the message's number"
)
BRIEF_RULE = (
    "what it is told must be 1 to 4,000 characters, spaces at both ends not counted"
)
KEPT_ON_RULE = "kept_on must be words of 1 to 200 characters on a line"
UNTIL_RULE = (
    "until must be a date YYYY-MM-DD, words of 1 to 200 characters on a line, or both"
)
TOOLS_RULE = (
    "connector_tools must be a list of 0 to 512 different connector tool names,"
    " each <server>__<tool>"
)
WITHOUT_RULE = "without must be a list of 0 to 32 different apps"
PAGES_RULE = (
    "wake_on_change must be a list of 1 to 5 different https:// addresses of at"
    " most 2,000 characters"
)
CHECK_RULE = "check must be claims, or a check's name by the rule of an id"
WAKE_RULE = "wake_test must be a check's name by the rule of an id, not claims"
CODE_RULE = "code must be the name of a repository in [[code.repos]]"
BASE_RULE = "base must be a branch name git takes"
DOLLARS_RULE = "max_dollars must be a number above 0 and at most 10,000"
SENDS_RULE = (
    "sends must be a list of 1 to 10 different places, each a tool, the place, its"
    " name, and most from 1 to 10"
)
SEND: JsonObject = {"tool": "chat__post", "to": "C1", "name": "#shop", "most": 1}
NOON = "2026-12-17T12:00:00.000Z"
SURROGATE = "\ud800"


def fields(**given: JsonValue) -> JsonObject:
    """Give the least a job is made of, with these fields put in or in place."""
    least: JsonObject = {
        "id": "morning-notes",
        "name": "Morning notes",
        "zone": "Pacific/Auckland",
        "starts": [{"kind": "times", "times": ["07:30"], "days": ["mon"]}],
        "told": [{"text": "Read my notes."}],
    }
    return {**least, **given}


def read(**given: JsonValue) -> ScheduledJob:
    job = job_from_fields(fields(**given))
    assert isinstance(job, ScheduledJob), job
    return job


def times(*at: JsonValue, days: JsonValue = None) -> JsonValue:
    named = list[JsonValue](WEEKDAYS) if days is None else days
    return [{"kind": "times", "times": list(at), "days": named}]


def test_the_least_a_job_is_made_of_reads_with_every_default() -> None:
    assert read() == ScheduledJob(
        id="morning-notes",
        name="Morning notes",
        zone="Pacific/Auckland",
        starts=(AtTimes(("07:30",), ("mon",)),),
        told=(ToldLine("Read my notes."),),
        channel="telegram",
        catch_up_hours=12,
        wait_hours=72,
        check="claims",
        permission_mode="auto",
        telling="always",
    )


@pytest.mark.parametrize("key", ["id", "name", "zone", "starts", "told"])
def test_a_job_without_what_every_job_has_is_refused(key: str) -> None:
    less = {k: v for k, v in fields().items() if k != key}
    assert job_from_fields(less) == f"The job can't be so: {key} is required."


@pytest.mark.parametrize(
    ("key", "value", "rule"),
    [
        ("id", "Morning", ID_RULE),
        ("id", "1st", ID_RULE),
        ("id", "a" * 41, ID_RULE),
        ("id", 7, ID_RULE),
        ("name", "  ", NAME_RULE),
        ("name", "n" * 61, NAME_RULE),
        ("name", "Two\nlines", NAME_RULE),
        ("name", "Hidden\u202ename", NAME_RULE),
        ("zone", "localtime", ZONE_RULE),
        ("zone", "Mars/Olympus", ZONE_RULE),
        ("zone", "/etc/passwd", ZONE_RULE),
        ("zone", None, ZONE_RULE),
        ("starts", [], STARTS_RULE),
        ("starts", {"kind": "every", "minutes": 30}, STARTS_RULE),
        ("starts", [{"kind": "every", "minutes": 30}] * 2, STARTS_RULE),
        (
            "starts",
            [{"kind": "once", "at": f"2026-12-2{n} 09:00"} for n in range(9)],
            STARTS_RULE,
        ),
        ("starts", ["07:30"], START_RULE),
        ("starts", [{"kind": "moon"}], START_RULE),
        ("starts", [{"kind": "every", "minutes": 30, "at": "x"}], START_RULE),
        ("starts", times(), TIMES_RULE),
        ("starts", times("24:00"), TIMES_RULE),
        ("starts", times("7:30"), TIMES_RULE),
        ("starts", times("07:30", "07:30"), TIMES_RULE),
        ("starts", times(["07:30"]), TIMES_RULE),
        (
            "starts",
            times(*(f"{n // 60:02}:{n % 60:02}" for n in range(25))),
            TIMES_RULE,
        ),
        ("starts", times("07:30", days=["mon", "mon"]), DAYS_RULE),
        ("starts", times("07:30", days=["Mon"]), DAYS_RULE),
        ("starts", times("07:30", days=[]), DAYS_RULE),
        ("starts", times("07:30", days="mon"), DAYS_RULE),
        ("starts", [{"kind": "every", "minutes": 4}], EVERY_RULE),
        ("starts", [{"kind": "every", "minutes": 1441}], EVERY_RULE),
        ("starts", [{"kind": "every", "minutes": 60.0}], EVERY_RULE),
        ("starts", [{"kind": "every", "minutes": True}], EVERY_RULE),
        ("starts", [{"kind": "every", "minutes": 7}], "every_minutes must divide 1440"),
        ("starts", [{"kind": "once", "at": "9999-12-31 23:59"}], ONCE_RULE),
        ("starts", [{"kind": "once", "at": "1999-12-31 23:59"}], ONCE_RULE),
        ("starts", [{"kind": "once", "at": "2026-12-01 0\u0663:00"}], ONCE_RULE),
        ("starts", [{"kind": "once", "at": "2026-02-30 09:00"}], ONCE_RULE),
        ("starts", [{"kind": "once", "at": "2026-12-01T09:00"}], ONCE_RULE),
        ("told", [], TOLD_RULE),
        ("told", "Read my notes.", TOLD_RULE),
        ("told", ["Read my notes."], TOLD_RULE),
        ("told", [{"text": 7}], TOLD_RULE),
        ("told", [{"text": "x", "chat": "chat-1"}], TOLD_RULE),
        ("told", [{"text": "x", "chat": "../a", "message": 1}], TOLD_RULE),
        ("told", [{"text": "x", "chat": "chat-1", "message": 0}], TOLD_RULE),
        ("told", [{"text": "x", "chat": "chat-1", "message": True}], TOLD_RULE),
        ("told", [{"text": "x"}] * 51, TOLD_RULE),
        ("told", [{"text": "x"}, {"text": "  "}], BRIEF_RULE),
        ("told", [{"text": "x" * 2_000}, {"text": "x" * 2_001}], BRIEF_RULE),
        ("channel", "email", "channel must be telegram or terminal"),
        ("channel", ["terminal"], "channel must be telegram or terminal"),
        ("kept_here", 1, "kept_here must be true or false"),
        ("outside", "no", "outside must be true or false"),
        (
            "catch_up_hours",
            169,
            "catch_up_hours must be a whole number from 0 to 168",
        ),
        (
            "catch_up_hours",
            True,
            "catch_up_hours must be a whole number from 0 to 168",
        ),
        ("wait_hours", 0, "wait_hours must be a whole number from 1 to 168"),
        ("max_steps", 10_001, "max_steps must be a whole number from 1 to 10,000"),
        ("max_seconds", 0, "max_seconds must be a whole number from 1 to 604,800"),
        ("max_micro_dollars", 0, DOLLARS_RULE),
        ("max_micro_dollars", 10_000_000_001, DOLLARS_RULE),
        ("max_micro_dollars", 0.5, DOLLARS_RULE),
        ("check", True, CHECK_RULE),
        ("check", "Tidy", CHECK_RULE),
        ("wake_test", "a b", WAKE_RULE),
        ("wake_test", "claims", WAKE_RULE),
        ("wake_on_change", [], PAGES_RULE),
        ("wake_on_change", ["http://example.com/"], PAGES_RULE),
        ("wake_on_change", ["https://example.com/"] * 2, PAGES_RULE),
        ("wake_on_change", [f"https://e.com/{n}" for n in range(6)], PAGES_RULE),
        ("wake_on_change", ["https://e.com/" + "x" * 1_987], PAGES_RULE),
        ("wake_on_change", [7], PAGES_RULE),
        ("without", "slack", WITHOUT_RULE),
        ("without", ["slack", "slack"], WITHOUT_RULE),
        ("without", [f"app{n}" for n in range(33)], WITHOUT_RULE),
        ("connector_tools", "x", TOOLS_RULE),
        ("connector_tools", ["notes"], TOOLS_RULE),
        ("connector_tools", ["Notes__find"], TOOLS_RULE),
        ("connector_tools", ["notes__find"] * 2, TOOLS_RULE),
        ("connector_tools", [f"notes__tool{n}" for n in range(513)], TOOLS_RULE),
        # A name of 65 characters, one past the most a mapping file allows.
        ("connector_tools", ["notes__" + "a" * 58], TOOLS_RULE),
        ("code", "", CODE_RULE),
        ("code", 3, CODE_RULE),
        ("base", "two words", BASE_RULE),
        ("base", "-main", BASE_RULE),
        (
            "permission_mode",
            "yes",
            "permission_mode must be auto, ask or read_only",
        ),
        ("telling", "never", "telling must be always or news_or_problem"),
        (
            "skill",
            "../notes",
            "skill must be a skill's name: 1 to 64 small letters, digits and hyphens",
        ),
        (
            "from_chat",
            "../a",
            "from_chat must be the id of the chat that set the job up",
        ),
        ("model", "", "model must be the name of a model in the settings"),
        ("until", {}, UNTIL_RULE),
        ("until", "2026-12-24", UNTIL_RULE),
        ("until", {"date": "2026-02-30"}, UNTIL_RULE),
        ("until", {"date": None}, UNTIL_RULE),
        ("until", {"words": "x" * 201}, UNTIL_RULE),
        ("until", {"words": "Two\nlines"}, UNTIL_RULE),
        ("until", {"date": "2026-12-24", "hour": 9}, UNTIL_RULE),
        (
            "paused_at",
            "2026-12-17 07:30",
            "paused_at must be a time as 2026-12-17T07:30:00.000Z",
        ),
        ("paused_until", "24-12-2026", "paused_until must be a date YYYY-MM-DD"),
        ("kept_on", "Two\nlines", KEPT_ON_RULE),
        ("kept_on", "x" * 201, KEPT_ON_RULE),
        ("ended_at", "now", "ended_at must be a time as 2026-12-17T07:30:00.000Z"),
        ("sends", [], SENDS_RULE),
        ("sends", [SEND] * 2, SENDS_RULE),
        ("sends", [{**SEND, "to": f"C{n}"} for n in range(11)], SENDS_RULE),
        ("sends", [{**SEND, "to": ""}], SENDS_RULE),
        ("sends", [{**SEND, "name": "#shop\n#other"}], SENDS_RULE),
        ("sends", [{**SEND, "name": "x" * 201}], SENDS_RULE),
        ("sends", [{**SEND, "most": 0}], SENDS_RULE),
        ("sends", [{**SEND, "most": 11}], SENDS_RULE),
        ("sends", [{**SEND, "most": True}], SENDS_RULE),
        ("sends", [{"to": "C1"}], SENDS_RULE),
        ("enabled", True, "enabled is not a field of a job"),
        ("brief", "x", "brief is not a field of a job"),
    ],
)
def test_each_value_a_field_cannot_hold_is_refused_by_its_rule(
    key: str, value: JsonValue, rule: str
) -> None:
    found = job_from_fields(fields(**{key: value}))
    assert found == f"The job can't be so: {rule}."


@pytest.mark.parametrize(
    ("given", "rule"),
    [
        (
            {"wake_test": "is-new", "wake_on_change": ["https://example.com/"]},
            "wake_test and wake_on_change cannot both be set",
        ),
        ({"base": "main"}, "base is only allowed with code"),
        ({"code": "shop", "check": "tidy"}, "a job with code may not have check"),
        (
            {"paused_until": "2026-12-24"},
            "paused_until is only allowed with paused_at",
        ),
        (
            {"paused_at": NOON, "ended_at": NOON},
            "a job that ended is not paused too",
        ),
        (
            {"sends": [SEND], "connector_tools": ["mail__find"]},
            "a job sends only with a tool it may use, so sends names one of those",
        ),
    ],
)
def test_two_fields_that_cannot_be_together_are_refused(
    given: JsonObject, rule: str
) -> None:
    assert job_from_fields(fields(**given)) == f"The job can't be so: {rule}."


def test_the_most_each_field_may_hold_reads() -> None:
    longest = "https://e.com/" + "x" * 1_986
    job = read(
        name="n" * 60,
        told=[{"text": "x" * 80}] * 50,
        wake_on_change=[longest],
        max_micro_dollars=10_000_000_000,
        until={"date": "2026-12-24", "words": "w" * 200},
    )
    assert len(told_text(job)) == 80 * 50 + 49
    assert job.wake_on_change == (longest,)


FULL = ScheduledJob(
    id="shop-tidy",
    name="Tidy the shop",
    zone="UTC",
    starts=(AtTimes(("07:30", "19:00")), Every(60), Once("2026-12-24 09:00")),
    told=(ToldLine("Tidy up.", "chat-1", 4), ToldLine("Leave the tests.")),
    channel="terminal",
    kept_here=True,
    outside=True,
    catch_up_hours=0,
    wait_hours=1,
    max_steps=5,
    max_seconds=60,
    max_micro_dollars=250_000,
    wake_on_change=("https://example.com/b", "https://example.com/a"),
    connector_tools=("mail__find", "notes__find"),
    code="shop",
    base="release/2.0",
    permission_mode="ask",
    telling="news_or_problem",
    skill="weekly-report",
    from_chat="chat-1",
    model="small",
    until=Until("2027-01-04", "The made-up shop closes."),
    paused_at=NOON,
    paused_until="2026-12-20",
    without=("github", "slack"),
    kept_on="The made-up shop closes.",
    keeps="a-00000000000a",
    sends=(SendLine("notes__find", "C1", "#shop", 2),),
    layout=JobLayout(
        top=("needs_you", "headline"),
        left=("coming_up", "result"),
        right=("done_lately",),
        off=("page", "what_it_may_do"),
        names=(("coming_up", "What to watch for"),),
    ),
)


@pytest.mark.parametrize(
    "job",
    [
        read(),
        FULL,
        dataclasses.replace(FULL, paused_at=None, paused_until=None, ended_at=NOON),
        dataclasses.replace(FULL, code=None, base=None, check="tidy"),
        dataclasses.replace(FULL, wake_on_change=None, wake_test="is-new"),
        dataclasses.replace(FULL, until=Until(words="The shop closes.")),
    ],
)
def test_a_job_reads_back_from_its_json_as_it_was(job: ScheduledJob) -> None:
    assert job_from_json(job_json(job)) == job
    assert check_job_put(JobPut(job, None, YOU), "test") is None


def test_every_field_of_a_job_is_in_its_json() -> None:
    # A field left out of the writer would be lost at the next save.
    written = json.loads(job_json(FULL))
    unset = {field.name for field in dataclasses.fields(FULL)} - set(written)
    # No job has these with the rest: a check has no skill, for one.
    assert unset == {"ended_at", "sent_out_at", "watch"}


def test_a_field_at_its_default_leaves_the_json_as_it_was_before_the_field() -> None:
    later = {"model", "until", "paused_at", "paused_until", "ended_at", "skill"}
    later |= {"watch", "telling", "permission_mode", "connector_tools", "without"}
    later |= {"kept_on", "sends"}
    assert not later & set(json.loads(job_json(read())))
    assert job_json(read(connector_tools=[], telling="always")) == job_json(read())


def test_the_order_of_times_days_and_tools_does_not_change_the_job() -> None:
    first = read(
        starts=times("09:00", "07:30", days=["fri", "mon"]),
        connector_tools=["notes__find", "mail__find"],
    )
    second = read(
        starts=times("07:30", "09:00", days=["mon", "fri"]),
        connector_tools=["mail__find", "notes__find"],
    )
    assert job_hash(job_json(first)) == job_hash(job_json(second))


def test_a_job_s_hash_moves_with_any_of_its_fields() -> None:
    hashes = {
        job_hash(job_json(job)) for job in (read(), read(zone="UTC"), read(name="Mine"))
    }
    assert len(hashes) == 3 and all(len(one) == 64 for one in hashes)


OLD: JsonObject = {
    "id": "morning-notes",
    "zone": "Pacific/Auckland",
    "brief": "Read my notes.",
    "times": ["07:30"],
    "days": ["mon"],
    "every_minutes": None,
    "once": None,
    "enabled": True,
    "check": None,
    "base": None,
}


def old(**given: JsonValue) -> ScheduledJob:
    return job_from_json(json.dumps({**OLD, **given}))


def test_a_run_s_row_that_holds_a_job_of_the_jobs_file_reads() -> None:
    assert old() == read()
    assert old(days=None).starts == (AtTimes(("07:30",), WEEKDAYS),)
    assert old(times=None, every_minutes=30).starts == (Every(30),)
    once = old(times=None, days=None, once="2026-12-24 09:00")
    assert once.starts == (Once("2026-12-24 09:00"),)
    assert old(check="tidy").check == "tidy"


def test_a_job_that_was_off_in_the_jobs_file_reads_as_paused() -> None:
    assert old(enabled=False).paused_at == "2000-01-01T00:00:00.000Z"
    assert old(enabled=False, paused_at=NOON).paused_at == NOON


@pytest.mark.parametrize("text", ["[]", '{"id":"a"}', '{"zone":"UTC"}', "not json"])
def test_a_text_job_json_did_not_make_raises(text: str) -> None:
    with pytest.raises(ValueError):
        job_from_json(text)


@pytest.mark.parametrize(
    ("job", "was", "said"),
    [
        (dataclasses.replace(FULL, zone="Mars"), None, ZONE_RULE),
        # It reads, but as another job than the one given.
        (dataclasses.replace(FULL, name=" My job "), None, "does not read back"),
        (FULL, "abc", "SHA-256"),
        (
            dataclasses.replace(FULL, told=(ToldLine(f"x{SURROGATE}y"),)),
            None,
            "cannot be saved",
        ),
    ],
)
def test_no_store_may_save_a_setup_that_would_not_read_back(
    job: ScheduledJob, was: str | None, said: str
) -> None:
    refused = check_job_put(JobPut(job, was, YOU), "test")
    assert refused is not None and refused.kind == "invalid_input"
    assert said in refused.message


@pytest.mark.parametrize(
    ("dollars", "micro"),
    [(0.2500009, 250_000), (1, 1_000_000), (10_000, 10_000_000_000)],
)
def test_dollars_become_whole_millionths(dollars: float, micro: int) -> None:
    assert micro_dollars(dollars) == micro


@pytest.mark.parametrize(
    "dollars", [0, -1, 10_000.5, float("nan"), float("inf"), True, "1", 0.0000001]
)
def test_dollars_no_job_may_spend_are_refused(dollars: object) -> None:
    assert micro_dollars(dollars) == f"The job can't be so: {DOLLARS_RULE}."


@pytest.mark.parametrize(
    ("given", "start"),
    [
        ({"times": ["07:30"], "days": ["mon"]}, times("07:30", days=["mon"])),
        ({"times": ["07:30"]}, times("07:30")),
        ({"every_minutes": 30}, [{"kind": "every", "minutes": 30}]),
        ({"once": "2026-12-24 09:00"}, [{"kind": "once", "at": "2026-12-24 09:00"}]),
        (
            {
                "times": ["07:30"],
                "more_times": [{"times": ["18:00"], "days": ["fri"]}],
                "on_email": [{"account": "gmail", "senders": ["jo@larkspur.example"]}],
            },
            [
                {"kind": "times", "times": ["07:30"], "days": list(WEEKDAYS)},
                {"kind": "times", "times": ["18:00"], "days": ["fri"]},
                {
                    "kind": "email",
                    "account": "gmail",
                    "senders": ["jo@larkspur.example"],
                },
            ],
        ),
    ],
)
def test_the_fields_given_give_every_start(given: JsonObject, start: JsonValue) -> None:
    assert starts_asked(given) == start


@pytest.mark.parametrize(
    ("given", "rule"),
    [
        ({}, NO_START),
        ({"on_email": []}, NO_START),
        (
            {"times": ["07:30"], "every_minutes": 30},
            "it may have only one of times, every_minutes and once",
        ),
        (
            {"more_times": "18:00"},
            "more_times must be a list of starts, each with times and days",
        ),
        (
            {"on_email": ["gmail"]},
            "on_email must be a list of starts, each with account and senders",
        ),
        ({"every_minutes": 30, "days": ["mon"]}, "days is only allowed with times"),
    ],
)
def test_fields_that_give_no_start_are_refused(given: JsonObject, rule: str) -> None:
    assert starts_asked(given) == f"The job can't be so: {rule}."


@pytest.mark.parametrize(
    ("job_id", "name"),
    [("morning-notes", "Morning notes"), ("a", "A"), ("x-2-", "X 2")],
)
def test_a_name_made_from_an_id_is_a_name_a_job_may_have(
    job_id: str, name: str
) -> None:
    assert name_from_id(job_id) == name
    assert read(id=job_id, name=name).name == name


@pytest.mark.parametrize("kept", [True, False])
def test_a_job_saved_before_kept_here_had_its_name_is_the_same_job(kept: bool) -> None:
    job = read(kept_here=kept)
    now = job_json(job)
    saved = canonical_json(
        {
            "private" if key == "kept_here" else key: value
            for key, value in job_fields(job).items()
        }
    )
    assert saved != now and "kept_here" not in saved
    assert job_from_json(saved) == job
    # A question or an undo from before holds the old text's hash.
    assert job_hash(saved) == job_hash(now)
    assert job_hash(now) == hashlib.sha256(saved.encode()).hexdigest()
    other = job_json(dataclasses.replace(job, kept_here=not kept))
    assert job_hash(other) != job_hash(now)
