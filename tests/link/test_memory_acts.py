"""You change your facts through the link: add, keep or discard, confirm, forget."""

import asyncio
import dataclasses
from collections.abc import Coroutine
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

from lamplighter.adapters.in_memory.memory_store import InMemoryMemoryStore
from lamplighter.app.link import ActRunner
from lamplighter.core.link import fact_of
from lamplighter.ports import ByYou, ChangedBy, Failure, JsonObject, MemoryItem, in_use
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    MemoryAddParams,
    MemoryBringBackParams,
    MemoryConfirmParams,
    MemoryDecideParams,
    MemoryForgetParams,
    MemoryUseInEveryChatParams,
)
from tests.link.memory_link import (
    MemoryBench,
    NoteFails,
    acts_in,
    memory_bench,
    runner_on,
)
from tests.memory_kit import changes_of, item, moves_of

CLIENT = "Made-up Mac app"
# The fake clock's time, as a fact saves it.
NOW = "2026-11-26T07:35:12.345Z"


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def _numbered(n: int, **fields: Any) -> MemoryItem:
    return item(f"m-{n:012x}", f"Sam's made-up fact number {n}.", **fields)


class Desk:
    """A bench, its act store, and its runner, with a request id for each ask."""

    def __init__(self, folder: Path, bench: MemoryBench) -> None:
        self.bench = bench
        self.acts: NoteFails = acts_in(folder, bench)
        self.runner: ActRunner = runner_on(bench, self.acts)
        self.asked = 0

    def act(self, call: str, params_of: Any, **given: Any) -> object:
        """Run one act with a new request id."""
        self.asked += 1
        params = params_of(request_id=f"req-{self.asked}", **given)
        return run(self.runner.run(call, params, CLIENT))

    def again(self, call: str, params_of: Any, **given: Any) -> object:
        """Run the last act again with its request id, as a client after a kill."""
        params = params_of(request_id=f"req-{self.asked}", **given)
        return run(self.runner.run(call, params, CLIENT))

    def saved(self, memory_id: str) -> MemoryItem:
        return self.bench.store.by_id[memory_id]


def _desk(tmp_path: Path, *items: MemoryItem, **bench: Any) -> Desk:
    return Desk(tmp_path, memory_bench(*items, **bench))


def _answer(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    return cast(JsonObject, found)


def _fact(found: object) -> JsonObject:
    fact = _answer(found)["fact"]
    assert isinstance(fact, dict), fact
    return fact


def _refused(found: object, reason: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found
    return found


def _add(desk: Desk, text: str) -> object:
    return desk.act(
        "memory.add",
        MemoryAddParams,
        text=text,
        memory_type="user",
    )


# Adding a fact.


def test_a_fact_you_add_is_in_use_at_once_and_recorded(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    fact = _fact(_add(desk, "Sam's made-up sister is called Ines."))
    saved = desk.saved(str(fact["id"]))
    assert (saved.status, saved.source, saved.via, saved.kept_here) == (
        "active",
        "you",
        "command",
        False,
    )
    assert fact["status"] == "active" and fact["said_by"] == "you"
    assert moves_of(desk.bench.store) == [(saved.id, None, "active")]
    (change,) = changes_of(run(desk.bench.store.changes(saved.id)))
    assert change.by == ByYou(CLIENT)


def test_a_fact_in_use_already_is_given_back_confirmed_and_not_saved_twice(
    tmp_path: Path,
) -> None:
    old = _numbered(1, confirmed_at="2026-01-01T00:00:00.000Z")
    desk = _desk(tmp_path, old)
    fact = _fact(_add(desk, old.text))
    assert fact["id"] == old.id
    assert list(desk.bench.store.by_id) == [old.id]
    assert desk.saved(old.id).confirmed_at == NOW


def test_an_empty_long_or_secret_looking_fact_is_refused_and_not_saved(
    tmp_path: Path,
) -> None:
    def rule(text: str) -> str | None:
        return "a made-up key" if "sk-made-up" in text else None

    desk = _desk(tmp_path, looks_secret=rule)
    for text in ("   ", "x" * 301, "My made-up key is sk-made-up-0000."):
        _refused(_add(desk, text), "bad_fact")
    assert desk.bench.store.by_id == {} and moves_of(desk.bench.store) == []


def _add_again(desk: "Desk", text: str) -> object:
    return desk.again("memory.add", MemoryAddParams, text=text, memory_type="user")


def test_an_add_cut_off_before_it_was_noted_gives_the_same_fact_again(
    tmp_path: Path,
) -> None:
    desk = _desk(tmp_path)
    desk.acts.fail_next = True
    first = _add(desk, "Sam's made-up dog is called Pip.")
    assert isinstance(first, Failure) and first.effect == "done"
    desk.bench.clock.wall += timedelta(seconds=5)
    again = _fact(_add_again(desk, "Sam's made-up dog is called Pip."))
    assert list(desk.bench.store.by_id) == [again["id"]]
    # Later, it is the same fact added again, which confirms the one saved.
    assert moves_of(desk.bench.store) == [
        (again["id"], None, "active"),
        (again["id"], None, None),
    ]


def test_an_add_repeated_at_the_same_moment_records_its_fact_once(
    tmp_path: Path,
) -> None:
    desk = _desk(tmp_path)
    desk.acts.fail_next = True
    first = _add(desk, "Sam's made-up dog is called Pip.")
    assert isinstance(first, Failure) and first.effect == "done"
    again = _fact(_add_again(desk, "Sam's made-up dog is called Pip."))
    assert list(desk.bench.store.by_id) == [again["id"]]
    # The same moment makes the same fact, found saved: nothing is recorded twice.
    assert moves_of(desk.bench.store) == [(again["id"], None, "active")]


def test_a_repeat_of_an_add_gives_its_first_answer_and_saves_nothing(
    tmp_path: Path,
) -> None:
    desk = _desk(tmp_path)
    first = _fact(_add(desk, "Sam's made-up car is green."))
    desk.bench.clock.wall += timedelta(seconds=5)
    again = desk.again(
        "memory.add",
        MemoryAddParams,
        text="Sam's made-up car is green.",
        memory_type="user",
    )
    assert _fact(again) == first and len(moves_of(desk.bench.store)) == 1


# Changing a fact's words.


def _change(desk: Desk, fact: MemoryItem, text: str) -> object:
    return desk.act(
        "memory.add",
        MemoryAddParams,
        text=text,
        memory_type=fact.type,
        replaces=fact.id,
    )


def _in_use(desk: Desk) -> list[str]:
    items = tuple(desk.bench.store.by_id.values())
    return [each.text for each in items if in_use(each, items, kept_here=True)]


def test_a_fact_changed_only_in_its_capitals_and_full_stop_is_kept_as_changed(
    tmp_path: Path,
) -> None:
    old = item("m-00000000000a", "my made-up sister is ines")
    desk = _desk(tmp_path, old)
    fact = _fact(_change(desk, old, "My made-up sister is Ines."))
    assert fact["id"] != old.id
    assert _in_use(desk) == ["My made-up sister is Ines."]
    assert desk.saved(old.id).status == "replaced"
    assert desk.saved(old.id).replaced_by == fact["id"]


def test_a_changed_fact_takes_the_old_one_s_place_in_one_act(tmp_path: Path) -> None:
    old = _numbered(1)
    desk = _desk(tmp_path, old, _numbered(2))
    new = _fact(_change(desk, old, "Sam's made-up dog is called Pip."))
    assert _in_use(desk) == [_numbered(2).text, "Sam's made-up dog is called Pip."]
    assert sorted(moves_of(desk.bench.store), key=str) == sorted(
        [(new["id"], None, "active"), (old.id, "active", "replaced")], key=str
    )


def test_a_change_to_what_another_fact_says_leaves_that_one_in_use(
    tmp_path: Path,
) -> None:
    old, other = _numbered(1), _numbered(2)
    desk = _desk(tmp_path, old, other)
    fact = _fact(_change(desk, old, other.text))
    assert fact["id"] == other.id and _in_use(desk) == [other.text]
    assert desk.saved(old.id).replaced_by == other.id


def test_a_change_of_a_fact_that_is_gone_is_refused_and_saves_nothing(
    tmp_path: Path,
) -> None:
    gone = _numbered(1, status="forgotten", reason="forgotten: in the app")
    desk = _desk(tmp_path, gone)
    _refused(_change(desk, gone, "Sam's made-up dog."), "changed_since_shown")
    assert list(desk.bench.store.by_id) == [gone.id]


def test_a_change_cut_off_before_it_was_noted_gives_the_same_fact_again(
    tmp_path: Path,
) -> None:
    old = item("m-00000000000a", "my made-up sister is ines")
    desk = _desk(tmp_path, old)
    desk.acts.fail_next = True
    first = _change(desk, old, "My made-up sister is Ines.")
    assert isinstance(first, Failure) and first.effect == "done"
    # A kill between the two writes leaves the old fact still to be retired.
    desk.bench.store.by_id[old.id] = old
    desk.bench.clock.wall += timedelta(seconds=5)
    again = _fact(
        desk.again(
            "memory.add",
            MemoryAddParams,
            text="My made-up sister is Ines.",
            memory_type=old.type,
            replaces=old.id,
        )
    )
    assert sorted(desk.bench.store.by_id) == sorted([old.id, str(again["id"])])
    assert desk.saved(old.id).replaced_by == again["id"]


def test_a_change_to_another_fact_s_words_cut_off_gives_that_fact_again(
    tmp_path: Path,
) -> None:
    old, other = _numbered(1), _numbered(2)
    desk = _desk(tmp_path, old, other)
    desk.acts.fail_next = True
    # Other capitals than the fact has, which the first try took as the same.
    text = other.text.upper()
    first = _change(desk, old, text)
    assert isinstance(first, Failure) and first.effect == "done"
    desk.bench.clock.wall += timedelta(seconds=5)
    again = _fact(
        desk.again(
            "memory.add",
            MemoryAddParams,
            text=text,
            memory_type=old.type,
            replaces=old.id,
        )
    )
    assert again["id"] == other.id and _in_use(desk) == [other.text]
    assert desk.saved(old.id).replaced_by == other.id


def test_new_capitals_for_a_fact_changed_since_are_refused_not_dropped(
    tmp_path: Path,
) -> None:
    old = _numbered(1)
    desk = _desk(tmp_path, old)
    _fact(_change(desk, old, "Sam's made-up dog is called Pip."))
    desk.bench.clock.wall += timedelta(seconds=5)
    _refused(
        _change(desk, old, "Sam's made-up dog is called PIP."), "changed_since_shown"
    )


# Letting every chat use a fact kept on this Mac.


def _let_out(desk: Desk, fact: MemoryItem) -> object:
    return desk.act(
        "memory.use_in_every_chat",
        MemoryUseInEveryChatParams,
        memory=fact.id,
        fact_rev=fact_of(fact).fact_rev,
    )


def _told(desk: Desk) -> list[str]:
    """Give the facts that a chat on a paid model goes by."""
    items = tuple(desk.bench.store.by_id.values())
    return [each.text for each in items if in_use(each, items, kept_here=False)]


def test_a_fact_kept_here_is_told_to_every_chat_once_you_say_so(
    tmp_path: Path,
) -> None:
    kept = _numbered(1, kept_here=True)
    desk = _desk(tmp_path, kept)
    assert _told(desk) == []
    assert _fact(_let_out(desk, kept))["kept_here"] is False
    assert _told(desk) == [kept.text]


def test_a_correction_let_out_takes_the_place_of_the_shared_fact(
    tmp_path: Path,
) -> None:
    old = _numbered(1)
    correction = _numbered(2, kept_here=True, replaces=old.id)
    desk = _desk(tmp_path, old, correction)
    assert _told(desk) == [old.text]
    _fact(_let_out(desk, correction))
    assert _told(desk) == [correction.text]
    assert desk.saved(old.id).replaced_by == correction.id


def test_a_fact_every_chat_has_already_is_not_there_twice_once_let_out(
    tmp_path: Path,
) -> None:
    old, shared = _numbered(1), _numbered(3)
    kept = dataclasses.replace(
        _numbered(2, kept_here=True, replaces=old.id), text=shared.text
    )
    desk = _desk(tmp_path, old, shared, kept)
    assert _fact(_let_out(desk, kept))["id"] == shared.id
    assert _told(desk) == [shared.text]


def test_a_fact_changed_since_you_saw_it_is_not_let_out(tmp_path: Path) -> None:
    kept = _numbered(1, kept_here=True)
    desk = _desk(tmp_path, dataclasses.replace(kept, text="Sam's made-up secret."))
    _refused(_let_out(desk, kept), "changed_since_shown")
    assert _told(desk) == []


# Keeping or discarding a held fact.


def _decide(desk: Desk, fact: MemoryItem, keep: bool, rev: str | None = None) -> object:
    shown = fact_of(fact).fact_rev if rev is None else rev
    return desk.act(
        "memory.decide",
        MemoryDecideParams,
        memory=fact.id,
        keep=keep,
        fact_rev=shown,
    )


def test_a_held_fact_kept_is_used_stays_marked_and_retires_what_it_names(
    tmp_path: Path,
) -> None:
    old = _numbered(1)
    held = _numbered(
        2, status="quarantined", source="agent", tainted=True, replaces=old.id
    )
    desk = _desk(tmp_path, old, held)
    fact = _fact(_decide(desk, held, keep=True))
    kept = desk.saved(held.id)
    assert (kept.status, kept.reason, kept.tainted) == ("active", "approved", True)
    assert fact["read_outside"] is True
    assert desk.saved(old.id).status == "replaced"
    assert desk.saved(old.id).replaced_by == held.id


def test_a_held_fact_discarded_is_rejected(tmp_path: Path) -> None:
    held = _numbered(1, status="quarantined")
    desk = _desk(tmp_path, held)
    assert _fact(_decide(desk, held, keep=False))["status"] == "rejected"
    assert desk.saved(held.id).reason == "rejected"


def test_a_decision_on_a_fact_that_changed_since_you_saw_it_is_refused(
    tmp_path: Path,
) -> None:
    held = _numbered(1, status="quarantined")
    desk = _desk(tmp_path, held)
    seen = fact_of(dataclasses.replace(held, text="What it said before.")).fact_rev
    _refused(_decide(desk, held, keep=True, rev=seen), "changed_since_shown")
    assert desk.saved(held.id) == held


class ChangedBetween(InMemoryMemoryStore):
    """A store where a run changes each item between its read and its write."""

    async def change(
        self, before: MemoryItem, after: MemoryItem, by: ChangedBy
    ) -> None | Failure:
        return Failure(kind="conflict", effect="none", message="made up", source="t")


def test_a_fact_a_run_changes_meanwhile_is_refused_as_changed(
    tmp_path: Path,
) -> None:
    held = _numbered(1, status="quarantined")
    store = ChangedBetween()
    desk = _desk(tmp_path, held, store=store)
    _refused(_decide(desk, held, keep=True), "changed_since_shown")
    _refused(
        desk.act("memory.confirm", MemoryConfirmParams, memory=held.id),
        "changed_since_shown",
    )


def test_only_a_held_fact_is_decided_but_one_decided_so_already_is_given(
    tmp_path: Path,
) -> None:
    used = _numbered(1)
    kept = _numbered(2, reason="approved")
    desk = _desk(tmp_path, used, kept)
    _refused(_decide(desk, used, keep=False), "bad_request")
    # As a repeat after a kill finds it: the fact you kept, whatever you saw.
    fact = _fact(_decide(desk, kept, keep=True, rev="seen-before-the-kill"))
    assert fact["id"] == kept.id and desk.saved(kept.id) == kept


def test_a_decision_on_no_fact_is_no_such(tmp_path: Path) -> None:
    missing = _numbered(9, status="quarantined")
    _refused(_decide(_desk(tmp_path), missing, keep=True), "no_such")


# Confirming and forgetting.


def test_a_fact_you_confirm_is_confirmed_now(tmp_path: Path) -> None:
    old = _numbered(1, confirmed_at="2026-01-01T00:00:00.000Z")
    desk = _desk(tmp_path, old)
    _answer(desk.act("memory.confirm", MemoryConfirmParams, memory=old.id))
    assert desk.saved(old.id).confirmed_at == NOW
    assert moves_of(desk.bench.store) == [(old.id, None, None)]


def test_a_fact_you_forget_stays_marked_forgotten(tmp_path: Path) -> None:
    fact = _numbered(1)
    desk = _desk(tmp_path, fact)
    found = _answer(desk.act("memory.forget", MemoryForgetParams, memory=fact.id))
    assert found["forgotten"] == [fact.id]
    gone = desk.saved(fact.id)
    assert (gone.status, gone.reason) == ("forgotten", "forgotten: by you, in the app")
    reason = fact_of(gone).reason
    assert reason is not None and reason.source == "harness"


def test_a_forget_cut_off_before_it_was_noted_names_the_fact_again(
    tmp_path: Path,
) -> None:
    fact = _numbered(1)
    desk = _desk(tmp_path, fact)
    desk.acts.fail_next = True
    first = desk.act("memory.forget", MemoryForgetParams, memory=fact.id)
    assert isinstance(first, Failure) and first.effect == "done"
    gone = desk.saved(fact.id)
    desk.bench.clock.wall += timedelta(seconds=5)
    again = desk.again("memory.forget", MemoryForgetParams, memory=fact.id)
    assert _answer(again)["forgotten"] == [fact.id]
    # Found forgotten, so left as it was, with no second line recorded.
    assert desk.saved(fact.id) == gone
    assert moves_of(desk.bench.store) == [(fact.id, "active", "forgotten")]


def test_forgetting_a_session_forgets_its_facts_in_use_or_held_and_no_other(
    tmp_path: Path,
) -> None:
    used = _numbered(1, session_id="s-a")
    held = _numbered(2, session_id="s-a", status="quarantined")
    replaced = _numbered(3, session_id="s-a", status="rejected", reason="rejected")
    elsewhere = _numbered(4, session_id="s-b")
    desk = _desk(tmp_path, used, held, replaced, elsewhere)
    found = _answer(desk.act("memory.forget", MemoryForgetParams, session="s-a"))
    assert found["forgotten"] == [used.id, held.id]
    assert desk.saved(replaced.id) == replaced and desk.saved(elsewhere.id) == elsewhere


def test_a_forget_names_one_fact_or_one_session_and_a_real_fact(
    tmp_path: Path,
) -> None:
    desk = _desk(tmp_path, _numbered(1))
    _refused(desk.act("memory.forget", MemoryForgetParams), "bad_request")
    both = desk.act(
        "memory.forget", MemoryForgetParams, memory=_numbered(1).id, session="s-a"
    )
    _refused(both, "bad_request")
    missing = desk.act("memory.forget", MemoryForgetParams, memory=_numbered(9).id)
    _refused(missing, "no_such")


# Undoing a forget.


def _forget(desk: Desk, fact: MemoryItem) -> None:
    _answer(desk.act("memory.forget", MemoryForgetParams, memory=fact.id))


def _bring_back(desk: Desk, fact: MemoryItem) -> object:
    return desk.act("memory.bring_back", MemoryBringBackParams, memory=fact.id)


def test_a_fact_you_forgot_by_mistake_is_in_use_again(tmp_path: Path) -> None:
    fact = _numbered(1, tainted=True, reason="approved")
    desk = _desk(tmp_path, fact)
    _forget(desk, fact)
    assert _in_use(desk) == []
    assert _fact(_bring_back(desk, fact))["status"] == "active"
    assert _in_use(desk) == [fact.text]
    assert desk.saved(fact.id).tainted
    assert moves_of(desk.bench.store)[-1] == (fact.id, "forgotten", "active")
    assert changes_of(run(desk.bench.store.changes(fact.id)))[-1].by == ByYou(CLIENT)


def test_a_held_fact_you_forgot_comes_back_held_and_not_in_use(tmp_path: Path) -> None:
    held = _numbered(1, status="quarantined", tainted=True)
    desk = _desk(tmp_path, held)
    _forget(desk, held)
    # A confirm in between moves no status, and hides none.
    desk.act("memory.confirm", MemoryConfirmParams, memory=held.id)
    assert _fact(_bring_back(desk, held))["status"] == "quarantined"
    assert _in_use(desk) == []


def test_a_forgotten_fact_with_no_word_of_how_it_was_comes_back_held(
    tmp_path: Path,
) -> None:
    gone = _numbered(1, status="forgotten", reason="forgotten: no")
    desk = _desk(tmp_path, gone)
    assert _fact(_bring_back(desk, gone))["status"] == "quarantined"


def test_a_fact_brought_back_held_waits_thirty_days_from_then(tmp_path: Path) -> None:
    gone = _numbered(1, status="forgotten", reason="forgotten: no")
    old = "2026-09-01T10:00:00.000Z"
    gone = dataclasses.replace(gone, created_at=old, changed_at=old)
    desk = _desk(tmp_path, gone)
    back = _fact(_bring_back(desk, gone))
    assert back["discard_at"] == "2026-12-26T07:35:12.345Z"


def test_a_fact_said_again_since_you_forgot_it_is_not_brought_back_twice(
    tmp_path: Path,
) -> None:
    fact = _numbered(1)
    desk = _desk(tmp_path, fact)
    _forget(desk, fact)
    again = _fact(_add(desk, fact.text))
    assert _fact(_bring_back(desk, fact))["id"] == again["id"]
    assert _in_use(desk) == [fact.text]


def test_a_fact_kept_here_never_stands_in_for_a_shared_one(tmp_path: Path) -> None:
    fact = _numbered(1)
    desk = _desk(tmp_path, fact)
    _forget(desk, fact)
    # The same words, kept on this Mac, are a fact of their own.
    kept = item("m-0000000000ee", fact.text, kept_here=True)
    desk.bench.store.by_id[kept.id] = kept
    assert _fact(_bring_back(desk, fact))["id"] == fact.id


def test_a_fact_from_outside_text_never_stands_in_for_one_of_yours(
    tmp_path: Path,
) -> None:
    gone = _numbered(1, status="forgotten", reason="forgotten: no")
    outside = item("m-0000000000ff", gone.text, tainted=True)
    desk = _desk(tmp_path, gone, outside)
    assert _fact(_bring_back(desk, gone))["id"] == gone.id


def test_only_a_forgotten_fact_is_brought_back(tmp_path: Path) -> None:
    refused = _numbered(1, status="rejected", reason="rejected")
    desk = _desk(tmp_path, refused)
    _refused(_bring_back(desk, refused), "changed_since_shown")
    _refused(_bring_back(desk, _numbered(9)), "no_such")
    assert desk.saved(refused.id) == refused


def test_an_undo_cut_off_before_it_was_noted_gives_the_fact_again(
    tmp_path: Path,
) -> None:
    fact = _numbered(1)
    desk = _desk(tmp_path, fact)
    _forget(desk, fact)
    desk.acts.fail_next = True
    first = _bring_back(desk, fact)
    assert isinstance(first, Failure) and first.effect == "done"
    again = desk.again("memory.bring_back", MemoryBringBackParams, memory=fact.id)
    assert _fact(again)["status"] == "active"
    assert len(moves_of(desk.bench.store)) == 2
