"""The `lamplighter memory` commands on a fake store, terminal and made-up log."""

import argparse
import asyncio
import dataclasses
import io
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from lamplighter.adapters.in_memory import InMemoryMemoryStore
from lamplighter.app.memory_command import add_memory_parts, run_memory
from lamplighter.app.memory_parts import MemoryParts
from lamplighter.core import secret_shape
from lamplighter.ports import (
    ByYou,
    ChangedBy,
    Event,
    Failure,
    JsonValue,
    MemoryItem,
    MemoryStatus,
    StoredItems,
    utc_text,
)
from tests.fake_clock import FakeClock
from tests.memory_kit import by_command, changes_of, item, moves_of
from tests.run_history import History, call

# A moment two days after the made-up items were saved.
NOW = datetime(2026, 11, 30, 9, 0, 0, tzinfo=UTC)
FISH = item()
OLD = item("m-0000000000aa", "Sam's dentist is Dr Lee.")
HELD = item(
    "m-0000000000bb",
    "Sam's dentist is Dr Ahn.",
    "quarantined",
    source="agent",
    reason="inferred",
    replaces=OLD.id,
)
CHANGED = "The item changed while you were looking. Run the command again.\n"


@dataclass
class Ran:
    """What one command did: its exit code, its lines, and what it changed."""

    code: int
    out: str
    errors: str
    store: InMemoryMemoryStore
    asked: list[str] = field(default_factory=list[str])

    def item(self, item_id: str) -> MemoryItem:
        return self.store.by_id[item_id]

    def moves(self) -> list[tuple[str, JsonValue, JsonValue]]:
        return moves_of(self.store)


class Answers:
    """The lines you type, one per question, and each question as it was put."""

    def __init__(self, typed: Sequence[str]) -> None:
        self.typed = list(typed)
        self.asked: list[str] = []

    def __call__(self, question: str) -> str | None:
        self.asked.append(question)
        return self.typed.pop(0) if self.typed else None


def parsed(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    add_memory_parts(parser)
    return parser.parse_args(argv)


def run(
    argv: Sequence[str],
    saved: Sequence[MemoryItem] = (),
    typed: Sequence[str] | None = (),
    events: Sequence[Event] = (),
    store: InMemoryMemoryStore | None = None,
    now: datetime = NOW,
) -> Ran:
    """Run one command on the saved items. `typed` None means no terminal."""
    store = store or InMemoryMemoryStore()
    for each in saved:
        store.by_id[each.id] = each
    clock = FakeClock()
    clock.wall = now
    answers = Answers(typed or ())
    out, errors = io.StringIO(), io.StringIO()

    async def read_session(session_id: str) -> tuple[Event, ...] | Failure:
        return tuple(event for event in events if event.session_id == session_id)

    parts = MemoryParts(
        store=store,
        read_session=read_session,
        looks_secret=secret_shape,
        clock=clock,
        ask=None if typed is None else answers,
        out=out,
        errors=errors,
    )
    code = asyncio.run(run_memory(parsed(argv), parts))
    return Ran(code, out.getvalue(), errors.getvalue(), store, answers.asked)


# list and show


def test_list_shows_the_items_in_use_in_the_index_order() -> None:
    project = by_command(
        "m-0000000000cc", "Sam's thesis is due in March.", type="project"
    )
    letter = item("m-0000000000dd", "Sam's scan moved to Monday.", kept_here=True)
    ran = run(["list"], (FISH, project, letter, HELD, OLD))
    # By type, then the newest confirmed, then the id. The held item and the
    # one it would replace are not listed as two facts in use.
    assert ran.out.splitlines() == [
        f"{OLD.id}  active  user  every chat  2026-11-28  {OLD.text}",
        f"{letter.id}  active  user  this Mac only  2026-11-28  {letter.text}",
        f"{FISH.id}  active  user  every chat  2026-11-28  {FISH.text}",
        f"{project.id}  active  project  every chat  2026-11-28  {project.text}",
    ]
    assert ran.code == 0


def test_list_every_chat_leaves_out_each_item_kept_here() -> None:
    letter = item("m-0000000000dd", "Sam's scan moved to Monday.", kept_here=True)
    ran = run(["list", "--every-chat"], (FISH, letter))
    assert [line.split()[0] for line in ran.out.splitlines()] == [FISH.id]


def test_list_all_shows_every_status_by_id() -> None:
    gone = item(
        "m-0000000000ee", "Sam owns a bike.", "forgotten", reason="forgotten: x"
    )
    ran = run(["list", "--all"], (FISH, HELD, gone))
    assert [line.split()[0] for line in ran.out.splitlines()] == [
        HELD.id,
        gone.id,
        FISH.id,
    ]


def test_list_escapes_a_character_the_terminal_could_hide() -> None:
    odd = by_command("m-0000000000ff", "Sam's caf\u00e9 is on Pine Street.")
    ran = run(["list"], (odd,))
    assert "Sam's caf\\xe9 is on Pine Street." in ran.out


def tainted_log() -> tuple[Event, ...]:
    history = History("s-7c1e").start("Read the supplier page and note the portal.")
    fetch = call("call_a", "web_fetch", url="https://example.invalid/")
    history.step_with(fetch)
    intent = history.intent(fetch)
    result = history.result(fetch, "The supplier portal is portal.example.invalid.")
    # The web's text taints the session, and the result answers its intent.
    tainted = dataclasses.replace(
        result, payload={**result.payload, "tainted": True}, cause=intent.event_id
    )
    return (*history.events[:-1], tainted)


def test_show_gives_the_quote_its_message_and_the_outside_text_before_it() -> None:
    events = tainted_log()
    portal = item(
        "m-0000000000ab",
        "The supplier portal is at portal.example.invalid.",
        "quarantined",
        source="agent",
        reason="tainted",
        tainted=True,
        session_id="s-7c1e",
        reply_seq=len(events) + 1,
        quote="note the portal",
    )
    ran = run(["show", portal.id], (portal,), events=events)
    lines = ran.out.splitlines()
    assert lines[0].startswith(f"{portal.id}  quarantined  user")
    assert "  first proposed after text from outside this Mac was read" in lines
    assert "  quote: note the portal" in lines
    assert "  Said: Read the supplier page and note the portal." in lines
    assert lines[-1] == (
        "  Outside text before it: the result of web_fetch: The supplier portal is"
        " portal.example.invalid."
    )


def test_show_names_the_item_a_correction_replaces() -> None:
    ran = run(["show", HELD.id], (OLD, HELD))
    assert f"  replaces {OLD.id}: {OLD.text}" in ran.out.splitlines()


def test_show_of_an_unknown_id_says_so() -> None:
    ran = run(["show", "m-000000000bad"], (FISH,))
    assert (ran.code, ran.errors) == (1, "No memory has the id m-000000000bad.\n")


# review


def test_review_yes_approves_the_item_and_retires_the_one_it_replaces() -> None:
    ran = run(["review"], (OLD, HELD), typed=[" YES "])
    assert f"Yes also retires {OLD.id}: {OLD.text}" in ran.out
    assert ran.asked == ["Approve? yes / no / skip "]
    approved = ran.item(HELD.id)
    assert (approved.status, approved.reason) == ("active", "approved")
    assert approved.confirmed_at == utc_text(NOW)
    retired = ran.item(OLD.id)
    assert (retired.status, retired.replaced_by) == ("replaced", HELD.id)
    assert ran.moves() == [
        (OLD.id, "active", "replaced"),
        (HELD.id, "quarantined", "active"),
    ]
    (change,) = changes_of(asyncio.run(ran.store.changes(HELD.id)))
    assert (change.at, change.by) == (utc_text(NOW), ByYou("terminal"))
    assert ran.code == 0


def test_review_names_only_a_replaced_item_that_is_still_in_use() -> None:
    gone = item(OLD.id, OLD.text, "forgotten", reason="forgotten: x")
    ran = run(["review"], (gone, HELD), typed=["yes"])
    assert "Yes also retires" not in ran.out
    assert ran.item(gone.id) == gone
    assert ran.item(HELD.id).status == "active"


def test_review_never_retires_a_shared_item_named_by_a_kept_one() -> None:
    # The gate refuses such a correction, but a hand edit can make one.
    mine = dataclasses.replace(HELD, kept_here=True)
    ran = run(["review"], (OLD, mine), typed=["yes"])
    assert "Yes also retires" not in ran.out
    assert ran.item(OLD.id) == OLD
    assert ran.item(mine.id).status == "active"


def test_review_no_refuses_and_skip_or_any_other_line_leaves_it() -> None:
    ran = run(["review"], (OLD, HELD), typed=["no"])
    assert (ran.item(HELD.id).status, ran.item(HELD.id).reason) == (
        "rejected",
        "rejected",
    )
    assert ran.item(OLD.id) == OLD
    for line in ("skip", "", "yes please", "y\u0435s", "\u00a0yes", "yes\r"):
        ran = run(["review"], (OLD, HELD), typed=[line])
        assert ran.item(HELD.id) == HELD, line
        assert ran.moves() == []


def test_review_asks_about_an_old_item_that_was_brought_back_lately() -> None:
    back_at = utc_text(NOW + timedelta(days=30))
    again = dataclasses.replace(HELD, changed_at=back_at, reason="brought_back")
    ran = run(["review"], (again,), typed=["skip"], now=NOW + timedelta(days=31))
    assert ran.item(again.id) == again
    assert ran.asked


def test_review_refuses_an_item_held_more_than_thirty_days_without_asking() -> None:
    ran = run(["review"], (OLD, HELD), now=NOW + timedelta(days=31))
    assert (ran.item(HELD.id).status, ran.item(HELD.id).reason) == (
        "rejected",
        "expired",
    )
    assert "Refused as waiting more than 30 days: 1." in ran.out
    assert ran.asked == []


def test_review_retires_a_held_item_whose_fact_is_in_use_with_no_question() -> None:
    twin = by_command("m-0000000000cc", HELD.text)
    ran = run(["review"], (OLD, HELD, twin))
    assert (ran.item(HELD.id).status, ran.item(HELD.id).replaced_by) == (
        "replaced",
        twin.id,
    )
    assert ran.asked == []
    assert f"Finished: {HELD.id} is replaced by {twin.id}." in ran.out


def test_review_needs_a_terminal() -> None:
    for argv in (["review"], ["upkeep"], ["forget-session", "s-7c1e"]):
        ran = run(argv, (OLD, HELD), typed=None)
        assert (ran.code, ran.errors) == (1, "This command needs a terminal.\n")
        assert ran.item(HELD.id) == HELD


class ChangedBetween(InMemoryMemoryStore):
    """A store where the service changes an item between the read and the write."""

    async def change(
        self, before: MemoryItem, after: MemoryItem, by: ChangedBy
    ) -> None | Failure:
        return Failure("conflict", "none", "Made up.", "test")


def test_a_change_made_while_you_looked_is_said_and_not_made() -> None:
    ran = run(["review"], (OLD, HELD), typed=["yes"], store=ChangedBetween())
    assert ran.errors == CHANGED
    assert ran.item(HELD.id) == HELD and ran.moves() == []
    assert ran.code == 1


def test_a_yes_killed_between_its_writes_is_finished_by_check() -> None:
    half = item(
        HELD.id,
        HELD.text,
        "active",
        source="agent",
        reason="approved",
        replaces=OLD.id,
    )
    ran = run(["check"], (OLD, half))
    assert (ran.item(OLD.id).status, ran.item(OLD.id).replaced_by) == (
        "replaced",
        HELD.id,
    )
    assert f"Finished: {OLD.id} is replaced by {HELD.id}." in ran.out
    assert ran.moves() == [(OLD.id, "active", "replaced")]
    assert ran.code == 0


# add


def test_add_saves_your_fact_and_retires_a_held_copy() -> None:
    held = item("m-0000000000cc", "Sam plays the cello.", "quarantined", source="agent")
    ran = run(["add", "user", "Sam", "plays", "the", "cello."], (held,))
    (new_id,) = [key for key in ran.store.by_id if key != held.id]
    new = ran.item(new_id)
    assert (new.status, new.via, new.reason, new.kept_here) == (
        "active",
        "command",
        "command",
        False,
    )
    assert (ran.item(held.id).status, ran.item(held.id).replaced_by) == (
        "replaced",
        new_id,
    )
    assert ran.out.startswith(f"Saved {new_id}.")
    assert ran.moves() == [
        (held.id, "quarantined", "replaced"),
        (new_id, None, "active"),
    ]


def test_add_retires_a_held_copy_from_a_kept_session_too() -> None:
    held = item(
        "m-0000000000cc",
        "Sam plays the cello.",
        "quarantined",
        source="agent",
        kept_here=True,
    )
    ran = run(["add", "user", "Sam plays the cello."], (held,))
    assert ran.item(held.id).status == "replaced"


def test_add_of_a_fact_a_kept_item_holds_saves_one_every_session_sees() -> None:
    mine = by_command("m-0000000000cc", "Sam plays the cello.", kept_here=True)
    ran = run(["add", "user", "Sam plays the cello."], (mine,))
    (new_id,) = [key for key in ran.store.by_id if key != mine.id]
    new = ran.item(new_id)
    assert (new.status, new.kept_here) == ("active", False)
    assert ran.item(mine.id) == mine
    assert ran.out.startswith(f"Saved {new_id}.")


def test_add_of_a_saved_fact_confirms_it() -> None:
    ran = run(["add", "user", FISH.text], (FISH,))
    assert ran.out == (
        f"Not saved: it is the same as {FISH.id}, which is saved. Marked {FISH.id}"
        " as confirmed today.\n"
    )
    assert ran.item(FISH.id).confirmed_at == utc_text(NOW)
    assert ran.code == 0


def test_add_refuses_a_fact_that_looks_secret() -> None:
    ran = run(["add", "user", "The", "wifi", "password", "is", "hunter22"])
    assert ran.out.startswith("Not saved: it looks like a secret (keyword_value).")
    assert (ran.code, ran.store.by_id) == (1, {})


# forget, forget-session and upkeep


def test_forget_moves_an_item_to_forgotten_with_your_reason() -> None:
    ran = run(["forget", FISH.id, "Sam", "eats", "fish", "now"], (FISH,))
    gone = ran.item(FISH.id)
    assert (gone.status, gone.reason) == ("forgotten", "forgotten: Sam eats fish now")
    assert ran.code == 0
    ran = run(["forget", HELD.id], (OLD, HELD))
    assert ran.item(HELD.id).reason == "forgotten: no reason given"


def test_forget_refuses_what_is_not_in_use_and_a_bad_reason() -> None:
    new = item("m-0000000000cc", "Sam's dentist is Dr Ahn.", replaces=OLD.id)
    ran = run(["forget", OLD.id], (OLD, new))
    assert ran.errors == f"{OLD.id} is not in use already (replaced).\n"
    ran = run(["forget", FISH.id, "password:", "tea4two"], (FISH,))
    assert (
        ran.errors == "Not forgotten: the reason looks like a secret (keyword_value).\n"
    )
    assert ran.item(FISH.id) == FISH


def from_session(item_id: str, status: MemoryStatus = "active") -> MemoryItem:
    return item(item_id, f"Sam fact {item_id}.", status, session_id="s-9d9d")


def test_forget_refuses_a_reason_too_long_before_it_reads_the_store() -> None:
    ran = run(["forget", FISH.id, "x" * 201], (FISH,))
    assert (ran.code, ran.errors) == (
        1,
        "Not forgotten: the reason is over 200 characters.\n",
    )
    assert ran.item(FISH.id) == FISH
    ran = run(["forget", FISH.id, "x" * 200], (FISH,))
    assert ran.item(FISH.id).reason == "forgotten: " + "x" * 200


def test_forget_session_asks_once_and_forgets_each_item_in_use_or_held() -> None:
    kept = from_session("m-0000000000c3", "rejected")
    chosen = (
        from_session("m-0000000000c1"),
        from_session("m-0000000000c2", "quarantined"),
    )
    ran = run(["forget-session", "s-9d9d"], (*chosen, kept, FISH), typed=["yes"])
    assert ran.asked == ["Forget these 2? yes / no "]
    assert [ran.item(each.id).status for each in chosen] == ["forgotten", "forgotten"]
    assert ran.item(kept.id) == kept and ran.item(FISH.id) == FISH
    no = run(["forget-session", "s-9d9d"], chosen, typed=["no"])
    assert all(no.item(each.id) == each for each in chosen)


def test_forget_session_run_again_after_a_kill_finds_the_rest() -> None:
    first, second = from_session("m-0000000000c1"), from_session("m-0000000000c2")
    half = item(first.id, first.text, "forgotten", session_id="s-9d9d", reason="x")
    ran = run(["forget-session", "s-9d9d"], (half, second), typed=["yes"])
    assert ran.asked == ["Forget these 1? yes / no "]
    assert ran.item(second.id).status == "forgotten"


def test_upkeep_asks_about_old_items_and_does_what_you_say() -> None:
    later = NOW + timedelta(days=91)
    other = by_command("m-0000000000cc", "Sam's thesis is due in March.")
    # Both were confirmed at once, so the one with the lower id comes first.
    ran = run(["upkeep"], (FISH, other), typed=["no", "yes"], now=later)
    assert ran.asked == ["Keep? yes / no / skip "] * 2
    assert ran.item(FISH.id).confirmed_at == utc_text(later)
    gone = ran.item(other.id)
    assert (gone.status, gone.reason) == ("forgotten", "forgotten: upkeep")
    assert [now for _, _, now in ran.moves()] == [None, "forgotten"]


def test_upkeep_asks_only_about_items_in_use() -> None:
    later = NOW + timedelta(days=91)
    ran = run(["upkeep"], (OLD, HELD), typed=["no", "no"], now=later)
    # The held item is not in use, so only the one it would replace is asked.
    assert ran.asked == ["Keep? yes / no / skip "]
    assert ran.item(HELD.id) == HELD


def test_upkeep_asks_about_twenty_items_at_most_oldest_first() -> None:
    later = NOW + timedelta(days=91)
    old = [
        by_command(f"m-0000000001{number:02x}", f"Sam fact {number}.")
        for number in range(21)
    ]
    ran = run(["upkeep"], old, typed=["skip"] * 21, now=later)
    assert ran.asked == ["Keep? yes / no / skip "] * 20
    # They were all confirmed at once, so the last id is the one left out.
    assert old[-1].id not in ran.out and old[-2].id in ran.out


def test_upkeep_leaves_an_item_confirmed_within_its_days() -> None:
    ran = run(["upkeep", "--days", "5"], (FISH,), typed=["no"])
    assert ran.asked == [] and ran.item(FISH.id) == FISH
    assert ran.out == "Every item in use was confirmed in the last 5 days.\n"


# check


class WithSkipped(InMemoryMemoryStore):
    """A store with one file that breaks a rule."""

    async def items(self) -> StoredItems | Failure:
        found = await super().items()
        assert not isinstance(found, Failure)
        return StoredItems(found.items, ("items/m-0000000000zz.md: bad status",))


def test_check_lets_a_kept_and_a_shared_copy_of_one_fact_be() -> None:
    kept_here = by_command("m-0000000000cc", FISH.text, kept_here=True)
    ran = run(["check"], (FISH, kept_here))
    assert "The same fact is in use twice" not in ran.out
    assert ran.code == 0


def test_check_names_problems_counts_statuses_and_fails_on_a_skipped_file() -> None:
    twin = by_command("m-0000000000cc", FISH.text)
    ran = run(["check"], (FISH, twin, HELD, OLD), store=WithSkipped())
    assert ran.errors == "items/m-0000000000zz.md: bad status\n"
    assert ran.out.splitlines() == [
        "Skipped files: 1, each named above.",
        f"The same fact is in use twice: {twin.id} and {FISH.id}.",
        "Items: active 3, quarantined 1, forgotten 0, rejected 0, replaced 0,"
        " emptied 0",
    ]
    assert ran.code == 1
