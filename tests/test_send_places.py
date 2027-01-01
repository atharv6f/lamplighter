"""A place a job may send to by itself: looked up, then saved at your yes."""

import asyncio
import dataclasses
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.app.job_changing import CHANGE_JOB, MOVED, JobChanges
from lamplighter.app.send_places import (
    ASK_FIRST,
    CANT_SEND,
    KEPT_HERE,
    NO_ACCOUNT,
    NO_ADDRESS,
    NOT_LOOKED_UP,
    NOT_THERE,
    SendPlaces,
)
from lamplighter.core.policy import ACCOUNT_ANSWER, Rule
from lamplighter.ports import (
    Failure,
    JsonObject,
    JsonValue,
    Plan,
    ScheduledJob,
    SendLine,
    SendRule,
    ToolEntry,
    ToolProvider,
    ToolResult,
    ToolSpec,
)
from tests.job_tools_kit import JobsBench
from tests.saved_jobs_kit import jobs_on
from tests.send_kit import CLUB, FINDS, LINE, RULE, SEND
from tests.sqlite.helpers import opened
from tests.test_job_changing import MARKS, changed, planned
from tests.test_propose_job import ZONE, propose, proposed, tool

FOUND = f"""Results: 1
- **Name:** #book-club
  Purpose: What we read next.
  **ID:** `{CLUB}`
"""
OTHER = "Name: #garden\nID: C777\n"
ACCOUNTS = {"slack": (SEND, "slack__read_channel"), "mail": ("mail__find",)}
PLACE: JsonObject = {"account": "slack", "to": CLUB, "name": "#book-club"}


class Slack:
    """A made-up chat app that finds channels by name. Satisfies ToolProvider."""

    def __init__(self, answer: str | ToolResult | Failure | Plan = FOUND) -> None:
        self.answer = answer
        self.asked: list[tuple[str, JsonObject]] = []

    def list_tools(self) -> tuple[ToolEntry, ...]:
        def entry(name: str) -> ToolEntry:
            spec = ToolSpec(name, "Made up.", {"type": "object"})
            return ToolEntry(
                spec,
                "external_message",
                2_000,
                taints=False,
                outward=True,
                outside=True,
                seen_by_others=True,
                standing=False,
                sends=RULE if name == SEND else None,
            )

        return tuple(map(entry, (SEND, "slack__read_channel", "mail__find")))

    def target(self, name: str, arguments: JsonObject) -> str:
        return ""

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        self.asked.append((name, arguments))
        if isinstance(self.answer, str):
            return ToolResult(self.answer, is_error=False, effect="none")
        assert not isinstance(self.answer, Plan)
        return self.answer

    async def plan(self, name: str, arguments: JsonObject) -> Plan:
        raise NotImplementedError

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult:
        raise NotImplementedError

    async def check(self, probe: JsonObject) -> bool | None:
        return None


def places(
    slack: ToolProvider | None | Failure, kept_here: bool = False, *rules: Rule
) -> SendPlaces:
    async def tools() -> ToolProvider | None | Failure:
        return slack

    async def in_use() -> Sequence[Rule]:
        return rules

    return SendPlaces(tools, in_use, lambda: kept_here)


def looked_up(slack: Slack, **given: JsonValue) -> tuple[SendLine, ...] | str | Failure:
    asked: JsonValue = [{**PLACE, **given}]
    return asyncio.run(places(slack).lines(asked, ACCOUNTS))


def jobs_at(store: Path) -> tuple[ScheduledJob, ...]:
    return jobs_on(opened(store / "state.db"))


def test_a_place_the_account_knows_by_that_name_gives_a_line() -> None:
    slack = Slack(FOUND + OTHER)
    assert looked_up(slack) == (LINE,)
    assert slack.asked == [(FINDS.tool, {"query": "book-club"})]
    bare = looked_up(slack, name="book-club", most=3)
    assert bare == (SendLine(SEND, CLUB, "book-club", 3),)


@pytest.mark.parametrize(
    "answer",
    [
        "Nothing found.",
        OTHER,
        f"Name: #book-club-2\nID: {CLUB}\n",
        "Name: #book-club\nID: C999\n",
        # Two channels say they are it, or one place goes by two names.
        FOUND + "Name: #book-club\nID: C999\n",
        FOUND + f"Name: #garden\nID: {CLUB}\n",
        # What a channel is for may be written to look like a channel.
        FOUND.replace("What we read next.", "\nName: #book-club\nID: C999"),
        "Name: #Book-Club\nID: " + CLUB,
        f"ID: {CLUB}\nName: #book-club\n",
        # The real one isn't listed, and another's topic is written to look like it.
        f"Name: #lunch\nID: C1\nTopic: x\nName: #book-club\nID: {CLUB}\n",
        f"Topic: x\u2028Name: #book-club\u2028ID: {CLUB}\u2028\n",
        *(f"{FOUND}Topic: {end}\n" for end in "\v\f\x1c\x1d\x1e\x85\u2028\u2029"),
    ],
)
def test_a_place_the_account_does_not_clearly_name_so_gives_none(answer: str) -> None:
    said = NOT_THERE.format(account="slack", to=CLUB, name="#book-club")
    assert looked_up(Slack(answer)) == said


EMAIL = "mail__send_email"
TO_ONE = SendRule("to", ("subject", "body"), None)


class Mail(Slack):
    """A made-up mail account, which has no names for its places."""

    def list_tools(self) -> tuple[ToolEntry, ...]:
        send = super().list_tools()[0]
        spec = dataclasses.replace(send.spec, name=EMAIL)
        return (dataclasses.replace(send, spec=spec, sends=TO_ONE),)


def addressed(to: str, *rules: Rule) -> tuple[SendLine, ...] | str | Failure:
    asked: JsonValue = [{"account": "mail", "to": to, "name": "Your landlord"}]
    mail = Mail()
    found = asyncio.run(places(mail, True, *rules).lines(asked, {"mail": (EMAIL,)}))
    assert mail.asked == []
    return found


def test_an_email_address_is_shown_as_it_stands_and_by_no_other_name() -> None:
    line = SendLine(EMAIL, "mira@example.com", "mira@example.com", 1)
    assert addressed("mira@example.com") == (line,)


@pytest.mark.parametrize(
    "to",
    [
        "Mira",
        "Mira <mira@example.com>",
        "mira@example.com, paul@example.com",
        "mira@example.com\n",
        "mira@example",
        # The first letter of the last one is Russian.
        "\u0430nna@example.com",
    ],
)
def test_what_is_not_one_plain_address_gives_no_line(to: str) -> None:
    assert addressed(to) == NO_ADDRESS.format(to=to)


def test_a_name_with_letters_of_two_alphabets_gives_no_line() -> None:
    # Two of its letters are Russian, and it looks the same.
    sly = "#b\u043e\u043ek-club"
    said = NOT_THERE.format(account="slack", to=CLUB, name=sly)
    assert looked_up(Slack(f"Name: {sly}\nID: {CLUB}\n"), name=sly) == said
    russian = "#\u043a\u043d\u0438\u0433\u0438"
    found = looked_up(Slack(f"Name: {russian}\nID: {CLUB}\n"), name=russian)
    assert found == (SendLine(SEND, CLUB, russian, 1),)


@pytest.mark.parametrize(
    ("rule", "asks"),
    [
        (Rule(ACCOUNT_ANSWER, "ask", tool=FINDS.tool), True),
        (Rule("mine", "deny", tool=FINDS.tool), True),
        (Rule(ACCOUNT_ANSWER, "ask", tool="slack__read_channel"), False),
    ],
)
def test_a_place_is_not_looked_up_where_you_said_to_ask_first(
    rule: Rule, asks: bool
) -> None:
    slack = Slack()
    found = asyncio.run(places(slack, False, rule).lines([PLACE], ACCOUNTS))
    assert (found == ASK_FIRST.format(account="slack")) is asks
    assert (slack.asked == []) is asks


def test_an_account_that_gives_no_answer_gives_no_line() -> None:
    gone = Failure("unavailable", "none", "Slack is down.", "slack")
    said = NOT_LOOKED_UP.format(account="slack")
    assert looked_up(Slack(gone)) == said
    wrong = ToolResult("Slack is down.", is_error=True, effect="none")
    assert looked_up(Slack(wrong)) == said


def test_only_an_account_of_the_job_that_can_send_gives_a_line() -> None:
    slack = Slack()
    assert looked_up(slack, account="work") == NO_ACCOUNT.format(account="work")
    assert looked_up(slack, account="mail") == CANT_SEND.format(account="mail")
    assert slack.asked == []


def test_nothing_is_looked_up_while_all_work_is_kept_on_this_mac() -> None:
    slack = Slack()
    found = asyncio.run(places(slack, kept_here=True).lines([PLACE], ACCOUNTS))
    assert found == KEPT_HERE and slack.asked == []


def test_tools_that_can_t_be_read_are_a_failure_and_none_can_t_send() -> None:
    gone = Failure("unavailable", "none", "Made up.", "configs")
    assert asyncio.run(places(gone).lines([PLACE], ACCOUNTS)) == gone
    found = asyncio.run(places(None).lines([PLACE], ACCOUNTS))
    assert found == CANT_SEND.format(account="slack")


def test_a_proposed_job_is_saved_with_its_place(tmp_path: Path) -> None:
    slack = Slack()
    made = tool(tmp_path, accounts=ACCOUNTS, places=places(slack).lines)
    given = proposed(accounts=["slack"], sends=[PLACE])
    found = propose(made, given)
    assert isinstance(found, ToolResult) and not found.is_error, found
    (saved,) = jobs_at(tmp_path)
    assert (saved.sends, saved.zone) == ((LINE,), ZONE)
    # Once for the question, and again at the yes.
    assert len(slack.asked) == 2


def test_a_place_that_changed_its_name_before_the_yes_saves_no_job(
    tmp_path: Path,
) -> None:
    slack = Slack()
    made = tool(tmp_path, accounts=ACCOUNTS, places=places(slack).lines)
    given = proposed(accounts=["slack"], sends=[PLACE])

    async def scene() -> ToolResult | Failure:
        plan = await made.plan("propose_job", given)
        assert isinstance(plan, Plan), plan
        slack.answer = OTHER
        return await made.apply("propose_job", given, plan)

    found = asyncio.run(scene())
    assert isinstance(found, ToolResult) and found.is_error
    assert jobs_at(tmp_path) == ()


def test_a_job_can_t_send_with_an_account_it_was_not_given(tmp_path: Path) -> None:
    slack = Slack()
    made = tool(tmp_path, accounts=ACCOUNTS, places=places(slack).lines)
    found = propose(made, proposed(accounts=["mail"], sends=[PLACE]))
    assert isinstance(found, ToolResult) and found.is_error
    assert found.text == NO_ACCOUNT.format(account="slack")


@pytest.fixture
def bench(tmp_path: Path) -> JobsBench:
    """Give the bench, where morning-mail may use Slack too and post in one place."""
    made = JobsBench(tmp_path)
    made.accounts = {**made.accounts, "slack": ACCOUNTS["slack"]}
    made.places = places(Slack()).lines
    job = made.job("morning-mail")
    tools = tuple(sorted((*job.connector_tools, *ACCOUNTS["slack"])))
    made.save(dataclasses.replace(job, connector_tools=tools, sends=(LINE,)))
    return made


def sends(bench: JobsBench) -> tuple[SendLine, ...]:
    return bench.job("morning-mail").sends


def test_a_change_gives_a_job_a_place_and_takes_it_away_with_a_press(
    bench: JobsBench,
) -> None:
    change = JobChanges(bench.parts())
    less = planned(change, "morning-mail", sends=[])
    assert isinstance(less, Plan) and less.press_is_enough
    both = planned(change, "morning-mail", sends=[], times=["09:00"])
    assert isinstance(both, Plan) and not both.press_is_enough
    changed(change, "morning-mail", sends=[])
    assert sends(bench) == ()
    more = planned(change, "morning-mail", sends=[PLACE])
    assert isinstance(more, Plan) and not more.press_is_enough
    changed(change, "morning-mail", sends=[PLACE])
    assert sends(bench) == (LINE,)
    # More messages at the same place is more than you agreed to.
    more = planned(change, "morning-mail", sends=[{**PLACE, "most": 2}])
    assert isinstance(more, Plan) and not more.press_is_enough


def test_new_words_take_the_place_away_unless_it_is_given_again(
    bench: JobsBench,
) -> None:
    change = JobChanges(bench.parts())
    changed(change, "morning-mail", times=["09:00"])
    assert sends(bench) == (LINE,)
    changed(change, "morning-mail", brief="Say what is new.")
    assert sends(bench) == ()
    changed(change, "morning-mail", brief="Say what is new here.", sends=[PLACE])
    assert sends(bench) == (LINE,)


def test_another_skill_takes_the_place_away(bench: JobsBench) -> None:
    change = JobChanges(bench.parts())
    changed(change, "morning-mail", skill="trips")
    assert sends(bench) == ()


def test_the_place_goes_with_its_account(bench: JobsBench) -> None:
    change = JobChanges(bench.parts())
    refused = planned(change, "morning-mail", accounts=["mail"], sends=[PLACE])
    assert refused == NO_ACCOUNT.format(account="slack")
    changed(change, "morning-mail", accounts=["mail"])
    assert sends(bench) == ()


def test_a_job_moved_since_the_question_gets_no_place(bench: JobsBench) -> None:
    change = JobChanges(bench.parts())
    plan = planned(change, "morning-mail", sends=[])
    assert isinstance(plan, Plan)
    bench.save(dataclasses.replace(bench.job("morning-mail"), name="Other"))
    given: JsonObject = {**MARKS, "job": "morning-mail", "sends": []}
    found = asyncio.run(change.apply(CHANGE_JOB, given, plan))
    assert isinstance(found, ToolResult) and found.text == MOVED
