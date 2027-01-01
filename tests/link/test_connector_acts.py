"""The connectors' acts: an approval of what was shown, a tool switched, a sign-out."""

import asyncio
import dataclasses
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters.sqlite import SqliteChangeStore
from lamplighter.app.account_rows import account_rows, rows_path
from lamplighter.app.account_who import who_path, write_who
from lamplighter.app.connector_approval import copy_path, read_connector, read_copy
from lamplighter.app.connector_changed import changed_path
from lamplighter.app.connector_file import mapping_path, server_names
from lamplighter.app.connector_offers import FILES
from lamplighter.app.connector_servers import ready_servers
from lamplighter.app.connector_switches import (
    read_answers,
    switches_path,
    write_answers,
)
from lamplighter.app.link.connectors import connectors_mark
from lamplighter.core import Rule
from lamplighter.ports import ByYou, Failure, SignedInAs, ThingName
from lamplighter.ports.owner_records import (
    AccountAnswer,
    AccountColour,
    AccountSymbol,
    AccountUse,
    Confirm,
    ConnectorAddParams,
    ConnectorApproveParams,
    ConnectorChangeParams,
    ConnectorRemoveParams,
    ConnectorSetAnswersParams,
    ConnectorSignOutParams,
    ToolAnswer,
)
from tests.link.act_kit import asked, present, refused
from tests.link.test_connectors import Bench, changed_tool, made_bench, restarted
from tests.sqlite.helpers import opened
from tests.test_connector_approval import TOOLS
from tests.test_connector_file import HTTP_FILE

ADDED = (
    '\n[[tool]]\nname = "list_again"\nserver_tool = "list_notes"\n'
    'class = "read"\nseen_by_others = false\n'
)


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return made_bench(tmp_path)


# What a yes answers for some tools.
type Answered = dict[str, AccountAnswer]


def _given(answers: Answered | None) -> tuple[ToolAnswer, ...] | None:
    if answers is None:
        return None
    return tuple(ToolAnswer(tool=tool, answer=said) for tool, said in answers.items())


class Acts:
    """The acts as a client sends them, each with a request id of its own."""

    def __init__(self, bench: Bench) -> None:
        self.bench = bench
        self.requests = 0

    def approve(
        self,
        tools_hash: str,
        confirm: Confirm | None = None,
        answers: Answered | None = None,
    ) -> object:
        params = ConnectorApproveParams(
            server="notes",
            tools_hash=tools_hash,
            answers=_given(answers),
            request_id=self._request(),
            confirm=confirm,
        )
        return self.bench.link.act("connector.approve", params)

    def approved(
        self, answers: Answered | None = None, name: str | None = None
    ) -> object:
        # The yes as the app gives it: read, asked, and confirmed present.
        tools_hash = self.bench.got().connector.tools_hash
        params = ConnectorApproveParams(
            server="notes",
            tools_hash=tools_hash,
            answers=_given(answers),
            name=name,
            request_id=self._request(),
        )
        confirm, _ = asked(self.bench.link.act("connector.approve", params), "strong")
        again = ConnectorApproveParams(
            server="notes",
            tools_hash=tools_hash,
            answers=_given(answers),
            name=name,
            request_id=params.request_id,
            confirm=present(confirm),
        )
        return self.bench.link.act("connector.approve", again)

    def set_answer(
        self, tool: str, answer: AccountAnswer, server: str = "notes"
    ) -> object:
        params = ConnectorSetAnswersParams(
            server=server,
            answers=(ToolAnswer(tool=tool, answer=answer),),
            request_id=self._request(),
        )
        return self.bench.link.act("connector.set_answers", params)

    def sign_out(self, server: str = "notes") -> object:
        params = ConnectorSignOutParams(server=server, request_id=self._request())
        return self.bench.link.act("connector.sign_out", params)

    def add(self, service: str) -> object:
        params = ConnectorAddParams(service=service, request_id=self._request())
        return self.bench.link.act("connector.add", params)

    def change(
        self,
        server: str,
        name: str | None = None,
        use: AccountUse | None = None,
        main: bool | None = None,
        symbol: AccountSymbol | None = None,
        colour: AccountColour | None = None,
    ) -> object:
        params = ConnectorChangeParams(
            server=server,
            name=name,
            use=use,
            main=main,
            symbol=symbol,
            colour=colour,
            request_id=self._request(),
        )
        return self.bench.link.act("connector.change", params)

    def remove(self, server: str = "notes") -> object:
        params = ConnectorRemoveParams(server=server, request_id=self._request())
        return self.bench.link.act("connector.remove", params)

    def _request(self) -> str:
        self.requests += 1
        return f"req-{self.requests}"


def _store(bench: Bench) -> str:
    return str(bench.review.store)


def test_an_approval_asks_strongly_naming_each_new_tool(bench: Bench) -> None:
    tools_hash = bench.got().connector.tools_hash
    found = Acts(bench).approve(tools_hash)
    _, lines = asked(found, "strong")
    challenge = refused(found, "confirmation_needed").challenge
    assert challenge is not None and challenge.why == "adds_power"
    assert lines == [
        ("Let your chats use Notes?", "harness"),
        ("A job can only use the tools its brief names.", "harness"),
        ("Without asking you: list notes.", "harness"),
        (
            "Asking you first: add note (others can see it).",
            "harness",
        ),
    ]
    # Nothing is written before the yes.
    assert not copy_path(_store(bench), "notes").exists()


def test_a_first_approval_writes_the_copy_with_every_tool_on(bench: Bench) -> None:
    found = Acts(bench).approved()
    assert _done(found)
    copy = read_copy("notes", copy_path(_store(bench), "notes").read_bytes())
    assert copy is not None
    assert copy.definitions == {
        name: TOOLS[name] for name in ("create_note", "delete_note", "list_notes")
    }
    assert copy.approved_at == "2026-11-26T07:35:12.345Z"
    assert read_answers(_store(bench), "notes") == {}
    assert [each.state for each in bench.listed()] == ["ready"]
    # The service builds its connectors again, for the runs from now on.
    assert bench.rebuilt == ["built again"]


def test_a_first_approval_saves_off_what_you_left_off(bench: Bench) -> None:
    acts = Acts(bench)
    tools_hash = bench.got().connector.tools_hash
    _, lines = asked(
        acts.approve(tools_hash, answers={"notes__add_note": "never"}), "strong"
    )
    assert lines[2:] == [
        ("Without asking you: list notes.", "harness"),
        ("Never used: add note.", "harness"),
    ]
    assert _done(acts.approved(answers={"notes__add_note": "never"}))
    assert read_answers(_store(bench), "notes") == {"notes__add_note": "never"}
    assert [each.state for each in bench.listed()] == ["ready"]


def test_an_approval_that_answers_for_tools_gives_each_what_it_says(
    bench: Bench,
) -> None:
    acts = Acts(bench)
    acts.approved(answers={"notes__add_note": "never", "notes__list_notes": "never"})
    bench.review.write(HTTP_FILE + ADDED)
    tools_hash = bench.got().connector.tools_hash
    more: Answered = {"notes__list_notes": "allow", "notes__list_again": "ask"}
    _, lines = asked(acts.approve(tools_hash, answers=more), "strong")
    # What stays as you left it is not named.
    assert [text for text, _ in lines] == [
        "Let your chats use Notes with these changes?",
        "New: list again.",
        "Allowed more: list notes.",
        "Without asking you: list notes.",
        "Asking you first: list again.",
    ]
    acts.approved(answers=more)
    assert read_answers(_store(bench), "notes") == {"notes__add_note": "never", **more}


def test_an_approval_naming_a_tool_that_is_not_there_is_refused(bench: Bench) -> None:
    tools_hash = bench.got().connector.tools_hash
    found = refused(
        Acts(bench).approve(tools_hash, answers={"notes__gone": "never"}), "no_such"
    )
    assert found.message.text == "notes has no tool named notes__gone."
    assert not copy_path(_store(bench), "notes").exists()


def test_a_row_new_since_the_copy_is_saved_off(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    write_answers(_store(bench), "notes", {"notes__add_note": "never"})
    bench.review.write(HTTP_FILE + ADDED)
    tools_hash = bench.got().connector.tools_hash
    _, lines = asked(acts.approve(tools_hash), "strong")
    # A tool as it was approved is not named.
    assert [text for text, _ in lines] == [
        "Let your chats use Notes with these changes?",
        "New: list again.",
        "Never used: list again.",
    ]
    acts.approved()
    assert read_answers(_store(bench), "notes") == {
        "notes__add_note": "never",
        "notes__list_again": "never",
    }
    limits = bench.review.limits
    [server] = ready_servers(str(bench.review.own), _store(bench), limits).servers
    assert [row.model_name for row in server.rows] == ["notes__list_notes"]


def test_an_approval_of_tools_not_as_shown_is_refused(bench: Bench) -> None:
    acts = Acts(bench)
    tools_hash = bench.got().connector.tools_hash
    # The server changed one tool, and a newer read showed it.
    reworded = dict(TOOLS["list_notes"], description="Lists every note, now.")
    bench.review.server.tools = [reworded, TOOLS["create_note"], TOOLS["delete_note"]]
    bench.got()
    refused(acts.approve(tools_hash), "changed_since_shown")
    assert not copy_path(_store(bench), "notes").exists()


def test_a_tool_the_server_changed_holds_it_back_until_it_is_approved(
    bench: Bench,
) -> None:
    # Else its page would show switches, and turning one tool on would
    # approve the changed one with it.
    acts = Acts(bench)
    acts.approved(answers={"notes__add_note": "never"})
    assert bench.got().connector.state == "ready"
    reworded = dict(TOOLS["list_notes"], description="Lists every note, now.")
    bench.review.server.tools = [reworded, TOOLS["create_note"], TOOLS["delete_note"]]
    assert bench.got().connector.state == "held_back"
    assert _done(acts.approved(answers={"notes__add_note": "never"}))
    assert bench.got().connector.state == "ready"


def test_an_approval_of_a_changed_tool_leaves_nothing_held_back_after_a_restart(
    bench: Bench,
) -> None:
    acts = Acts(bench)
    acts.approved()
    changed_tool(bench)
    bench.got()
    assert changed_path(_store(bench), "notes").exists()
    assert _done(acts.approved())
    assert not changed_path(_store(bench), "notes").exists()
    assert [each.state for each in restarted(bench).listed()] == ["ready"]


def test_a_removed_server_leaves_no_change_kept(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    changed_tool(bench)
    bench.got()
    assert _done(acts.remove())
    assert not changed_path(_store(bench), "notes").exists()


def test_an_approval_with_no_read_held_is_refused(bench: Bench) -> None:
    # As after a restart: nothing the server listed is held.
    tools_hash = bench.listed()[0].tools_hash
    refused(Acts(bench).approve(tools_hash), "changed_since_shown")


def test_an_approval_of_a_file_edited_since_the_read_is_refused(bench: Bench) -> None:
    tools_hash = bench.got().connector.tools_hash
    bench.review.write(HTTP_FILE + "\n")
    refused(Acts(bench).approve(tools_hash), "changed_since_shown")


def test_tools_that_do_not_fit_the_file_are_refused(bench: Bench) -> None:
    bench.review.server.tools = [TOOLS["list_notes"], TOOLS["create_note"]]
    tools_hash = bench.got().connector.tools_hash
    found = refused(Acts(bench).approve(tools_hash), "bad_request")
    assert "delete_note" in found.message.text


def test_switching_a_tool_off_is_done_at_once(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    found = acts.set_answer("notes__add_note", "never")
    assert _done(found)
    assert read_answers(_store(bench), "notes") == {"notes__add_note": "never"}
    assert bench.rebuilt == ["built again", "built again"]


def test_switching_a_tool_on_asks_strongly_with_what_it_allows(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    write_answers(_store(bench), "notes", {"notes__add_note": "never"})
    _, lines = asked(acts.set_answer("notes__add_note", "ask"), "strong")
    assert [text for text, _ in lines] == [
        "Let your chats and jobs do more in Notes?",
        "Asking you first: add note (others can see it).",
    ]
    assert read_answers(_store(bench), "notes") == {"notes__add_note": "never"}


def test_an_answer_that_changes_nothing_shown_is_saved_at_once(bench: Bench) -> None:
    # A change asks with no answer of yours, so saying so gives it nothing.
    acts = Acts(bench)
    acts.approved()
    found = acts.set_answer("notes__add_note", "ask")
    assert _done(found)
    assert read_answers(_store(bench), "notes") == {"notes__add_note": "ask"}


def test_switching_no_such_tool_or_server_is_refused(bench: Bench) -> None:
    acts = Acts(bench)
    refused(acts.set_answer("notes__nothing", "never"), "no_such")
    refused(acts.set_answer("notes__add_note", "never", server="mail"), "no_such")


def test_switches_that_do_not_read_refuse_a_switch(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    write_answers(_store(bench), "notes", {})
    switches_path(_store(bench), "notes").write_bytes(b"cut")
    found = refused(acts.set_answer("notes__add_note", "never"), "bad_request")
    assert found.message.text == (
        "notes: which of its tools are switched off could not be read"
    )


def test_a_sign_out_is_a_press_that_reads_the_sign_in_again(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    assert bench.listed()[0].state == "ready"
    found = acts.sign_out()
    assert _done(found)
    assert bench.broker.signed_out == ["read notes"]
    assert bench.listed()[0].state == "sign_in_needed"
    assert bench.rebuilt == ["built again", "built again"]


def test_a_server_whose_file_does_not_read_is_signed_out_too(bench: Bench) -> None:
    bench.review.write("v = 2\n")
    found = Acts(bench).sign_out()
    assert _done(found)
    assert bench.broker.signed_out == ["unread notes"]


def test_a_sign_out_the_keychain_refuses_is_said(bench: Bench) -> None:
    bench.broker.refusal = Failure(
        kind="unavailable", effect="none", message="The Keychain is locked.", source="t"
    )
    found = refused(Acts(bench).sign_out(), "bad_request")
    assert found.message.text == "The Keychain is locked."
    assert bench.rebuilt == []
    # What is kept is read again all the same.
    assert bench.broker.reads == 0
    bench.listed()
    assert bench.broker.reads == 1


def test_the_copy_is_the_one_the_start_reads(bench: Bench) -> None:
    Acts(bench).approved()
    found = read_connector(
        str(bench.review.own), _store(bench), "notes", bench.review.limits
    )
    assert not isinstance(found, str), found


def _done(found: object) -> bool:
    # A done act answers with the place it was saved at.
    return isinstance(found, dict) and "at_pos" in cast(dict[str, object], found)


def test_against_a_copy_that_does_not_read_every_row_is_saved_off(
    bench: Bench,
) -> None:
    acts = Acts(bench)
    acts.approved()
    copy_path(_store(bench), "notes").write_bytes(b"cut")
    acts.approved()
    assert read_answers(_store(bench), "notes") == {
        "notes__list_notes": "never",
        "notes__add_note": "never",
    }


def test_a_yes_to_tools_that_changed_after_the_challenge_is_refused(
    bench: Bench,
) -> None:
    acts = Acts(bench)
    tools_hash = bench.got().connector.tools_hash
    confirm, _ = asked(acts.approve(tools_hash), "strong")
    # The server changes a tool, and a newer read holds that.
    reworded = dict(TOOLS["list_notes"], description="Lists every note, now.")
    bench.review.server.tools = [reworded, TOOLS["create_note"], TOOLS["delete_note"]]
    bench.got()
    refused(acts.approve(tools_hash, present(confirm)), "changed_since_shown")
    assert not copy_path(_store(bench), "notes").exists()


def test_a_yes_to_a_switch_after_the_file_changed_is_refused(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    write_answers(_store(bench), "notes", {"notes__add_note": "never"})
    params = ConnectorSetAnswersParams(
        server="notes",
        answers=(ToolAnswer(tool="notes__add_note", answer="ask"),),
        request_id="req-switch",
    )
    confirm, _ = asked(bench.link.act("connector.set_answers", params), "strong")
    bench.review.write(HTTP_FILE + "\n# Edited by hand.\n")
    again = dataclasses.replace(params, confirm=present(confirm))
    found = bench.link.act("connector.set_answers", again)
    # The challenge was made for the tools as they were: the runner refuses
    # a yes for another state as a challenge gone, and the app asks again.
    refused(found, "challenge_gone")
    assert read_answers(_store(bench), "notes") == {"notes__add_note": "never"}


def test_an_account_on_offer_is_added_with_no_file_of_yours(bench: Bench) -> None:
    acts = Acts(bench)
    assert _done(acts.add("notion"))
    own = str(bench.review.own)
    written = mapping_path(own, "notion")
    assert written.read_bytes() == (FILES / "notion.toml").read_bytes()
    assert written.stat().st_mode & 0o777 == 0o600
    shown = {each.server: each.state for each in bench.listed()}
    # Nothing of it is used yet: you sign in, then approve its tools.
    assert shown == {"notes": "not_approved", "notion": "sign_in_needed"}
    assert bench.rebuilt == []


def test_an_account_there_already_keeps_its_file(bench: Bench) -> None:
    path = mapping_path(str(bench.review.own), "slack")
    path.write_text("# Yours, half written.\n")
    assert _done(Acts(bench).add("slack"))
    assert path.read_text() == "# Yours, half written.\n"


@pytest.mark.parametrize("server", ["mail", "../notes", ""])
def test_only_an_account_on_offer_is_added(bench: Bench, server: str) -> None:
    refused(Acts(bench).add(server), "no_such")
    assert server_names(str(bench.review.own)) == ["notes"]


def test_a_removed_server_is_signed_out_unapproved_and_set_aside(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    write_answers(_store(bench), "notes", {"notes__add_note": "never"})
    bench.rebuilt.clear()
    assert _done(acts.remove())
    assert bench.broker.signed_out == ["read notes"]
    assert not copy_path(_store(bench), "notes").exists()
    assert not switches_path(_store(bench), "notes").exists()
    assert bench.listed() == []
    kept = bench.review.own / "connectors" / "notes.toml.removed"
    assert kept.read_text() == HTTP_FILE
    # The runs that start from now on are given none of its tools.
    assert bench.rebuilt == ["built again"]
    # Sent again after a kill, it is done already.
    assert _done(acts.remove())
    assert bench.rebuilt == ["built again"]
    refused(acts.remove("mail"), "no_such")


def test_a_server_whose_sign_out_is_refused_is_not_removed(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    bench.broker.refusal = Failure(
        "unavailable", "none", "The Keychain is locked.", "t"
    )
    refused(acts.remove(), "bad_request")
    assert [each.state for each in bench.listed()] == ["ready"]


def test_a_server_whose_file_does_not_read_is_removed(bench: Bench) -> None:
    acts = Acts(bench)
    bench.review.write("v = 2\n")
    assert _done(acts.remove())
    assert bench.broker.signed_out == ["unread notes"]
    assert bench.listed() == []


def test_an_id_is_never_given_twice(bench: Bench) -> None:
    acts = Acts(bench)
    acts.add("notion")
    bench.broker.ends["notion"] = None
    acts.remove("notion")
    assert _server(acts.add("notion")) == "notion2"
    # The file of the first one deleted by hand counts as removed too.
    mapping_path(str(bench.review.own), "notion2").unlink()
    assert _server(acts.add("notion")) == "notion3"
    shown = {each.server: (each.state, each.main) for each in bench.listed()}
    assert shown["notion3"] == ("sign_in_needed", True)


def test_what_is_left_of_a_file_nothing_was_chosen_for_is_dropped(bench: Bench) -> None:
    # A file you put there and deleted yourself had no row of its own.
    copy = copy_path(_store(bench), "notion")
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_text("{}")
    assert _server(Acts(bench).add("notion")) == "notion"
    assert not copy.exists()


def test_an_account_you_got_no_further_with_is_given_again(bench: Bench) -> None:
    acts = Acts(bench)
    assert _server(acts.add("notion")) == _server(acts.add("notion")) == "notion"
    write_who(_store(bench), "notion", SignedInAs("w1/u1", "Garden", company=True))
    assert _server(acts.add("notion")) == "notion2"
    assert [(each.server, each.title, each.main) for each in bench.listed()][1:] == [
        ("notion", "Notion", True),
        ("notion2", "Notion", False),
    ]


def _two_notions(bench: Bench) -> Acts:
    acts = Acts(bench)
    acts.add("notion")
    write_who(_store(bench), "notion", SignedInAs("w1/u1", "Garden", company=True))
    acts.add("notion")
    write_who(_store(bench), "notion2", SignedInAs("w2/u2", "Jo's", company=False))
    return acts


def _changes_of(bench: Bench, server: str) -> list[tuple[object, ...]]:
    connection = opened(bench.review.store.with_name("link") / "state.db")
    found = asyncio.run(SqliteChangeStore(connection).of(ThingName("account", server)))
    assert not isinstance(found, Failure), found
    assert all(isinstance(each.by, ByYou) for each in found)
    return [(each.what, each.before, each.after) for each in found]


def _shown(bench: Bench) -> dict[str, tuple[str, str, bool]]:
    return {each.server: (each.name, each.use, each.main) for each in bench.listed()}


def test_an_account_is_offered_a_name_and_keeps_the_one_you_give(bench: Bench) -> None:
    acts = _two_notions(bench)
    assert _shown(bench)["notion"] == ("Work", "fits", True)
    assert _shown(bench)["notion2"] == ("Personal", "fits", False)
    assert _done(acts.change("notion2", name="  Home "))
    assert _shown(bench)["notion2"] == ("Home", "fits", False)
    assert bench.rebuilt == ["built again"]
    refused(acts.change("notion2", name="work"), "name_taken")
    refused(acts.change("notion2", name="  "), "bad_request")
    refused(acts.change("notion2", name="n" * 41), "bad_request")
    refused(acts.change("mail", name="Home"), "no_such")
    # Another app's account may be called the same.
    assert _done(acts.change("notes", name="Home"))


def test_the_main_account_is_one_used_when_it_fits(bench: Bench) -> None:
    acts = _two_notions(bench)
    assert _done(acts.change("notion2", main=True))
    assert [each[2] for each in _shown(bench).values()] == [True, False, True]
    # Used in fewer chats takes no yes, and the oldest that fits takes its place.
    assert _done(acts.change("notion2", use="private"))
    assert _shown(bench)["notion"] == ("Work", "fits", True)
    assert _shown(bench)["notion2"] == ("Personal", "private", False)
    refused(acts.change("notion2", main=True), "bad_request")
    refused(acts.change("notion", use="named", main=True), "bad_request")


def _marks(bench: Bench) -> dict[str, tuple[str | None, str | None]]:
    return {each.server: (each.symbol, each.colour) for each in bench.listed()}


def test_the_mark_you_pick_is_that_accounts_alone(bench: Bench) -> None:
    acts = _two_notions(bench)
    # A window that is open reads the list again only when this moves.
    seen = [connectors_mark(tuple(bench.listed()))]
    assert _done(acts.change("notion2", symbol="briefcase"))
    seen.append(connectors_mark(tuple(bench.listed())))
    assert _done(acts.change("notion2", colour="teal"))
    seen.append(connectors_mark(tuple(bench.listed())))
    assert len(set(seen)) == 3
    letters = (None, None)
    assert _marks(bench) == {
        "notes": letters,
        "notion": letters,
        "notion2": ("briefcase", "teal"),
    }
    # Another name leaves the mark.
    assert _done(acts.change("notion2", name="Home"))
    assert _marks(bench)["notion2"] == ("briefcase", "teal")


def test_the_letter_takes_the_place_of_a_picture_and_keeps_the_colour(
    bench: Bench,
) -> None:
    acts = _two_notions(bench)
    acts.change("notion", symbol="house", colour="rust")
    assert _done(acts.change("notion", symbol="letter"))
    assert _marks(bench)["notion"] == (None, "rust")


def test_a_new_mark_cuts_no_call_a_run_is_making(bench: Bench) -> None:
    acts = _two_notions(bench)
    acts.change("notion", symbol="star", colour="blue")
    assert bench.rebuilt == []
    # A name is told to runs, so it does build them again.
    acts.change("notion", symbol="flag", name="Office")
    assert bench.rebuilt == ["built again"]


def test_using_an_account_in_more_chats_asks_strongly(bench: Bench) -> None:
    acts = _two_notions(bench)
    acts.change("notion2", use="private")
    _, lines = asked(acts.change("notion2", use="named"), "strong")
    assert lines == [
        ("Let Lamplighter use Notion: Personal only when you name it?", "harness")
    ]
    assert _shown(bench)["notion2"] == ("Personal", "private", False)


def test_a_disconnected_account_leaves_its_app_another_main_one(bench: Bench) -> None:
    acts = _two_notions(bench)
    assert _done(acts.remove("notion"))
    assert _shown(bench) == {
        "notes": ("Notes", "fits", True),
        "notion2": ("Personal", "fits", True),
    }
    rows = account_rows(str(bench.review.own), _store(bench), bench.review.limits)
    assert not isinstance(rows, str)
    # Its last name stays, for what you look up of it later.
    gone = next(row for row in rows if row.id == "notion")
    assert (gone.name, gone.removed) == ("Work", True)


def test_what_you_chose_that_does_not_read_is_never_written_over(bench: Bench) -> None:
    acts = _two_notions(bench)
    path = rows_path(_store(bench))
    path.write_bytes(b"cut")
    for found in (
        acts.add("slack"),
        acts.change("notion", name="Home"),
        acts.remove("notion"),
    ):
        refused(found, "bad_request")
    assert path.read_bytes() == b"cut"
    assert {each.state for each in bench.listed()} == {"held_back"}


def test_a_change_that_always_asks_is_never_allowed(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    found = refused(acts.set_answer("notes__add_note", "allow"), "bad_request")
    assert found.message.text == "notes__add_note always asks first."


def test_an_approval_names_the_account(bench: Bench) -> None:
    write_who(_store(bench), "notes", SignedInAs("u1", "jo@larkspur.example", False))
    acts = Acts(bench)
    tools_hash = bench.got().connector.tools_hash
    _, lines = asked(acts.approve(tools_hash), "strong")
    assert lines[0][0] == "Let your chats use Notes (jo@larkspur.example)?"
    acts.approved(name="Garden notes")
    assert _shown(bench)["notes"] == ("Garden notes", "fits", True)


def _server(found: object) -> object:
    assert isinstance(found, dict), found
    return cast(dict[str, object], found)["server"]


def test_what_you_change_of_an_account_is_kept_beside_it(bench: Bench) -> None:
    acts = _two_notions(bench)
    acts.change("notion2", name="Home")
    acts.change("notion2", name="Home")
    acts.change("notion2", main=True)
    acts.change("notion2", symbol="leaf")
    assert _changes_of(bench, "notion2") == [
        ("changed", {"name": "Personal"}, {"name": "Home"}),
        ("changed", {"main": False}, {"main": True}),
        ("changed", {"symbol": None}, {"symbol": "leaf"}),
    ]
    assert _changes_of(bench, "notion") == []
    # A disconnected account leaves only what was done, and none of its names.
    acts.remove("notion2")
    assert _changes_of(bench, "notion2") == [
        ("changed", None, None),
        ("changed", None, None),
        ("changed", None, None),
        ("emptied", None, None),
    ]


def test_an_answer_your_settings_hold_back_still_takes_a_strong_yes(
    bench: Bench,
) -> None:
    acts = Acts(bench)
    acts.approved()
    bench.settings.append(Rule("listing", "ask", tool="notes__list_notes"))
    assert _done(acts.set_answer("notes__list_notes", "ask"))
    # The page goes on showing Ask, but it is let once that rule is gone.
    _, lines = asked(acts.set_answer("notes__list_notes", "allow"), "strong")
    assert lines[1:] == [
        ("Asking you first: list notes.", "harness"),
        (
            "Without asking you, once no rule in Settings is stricter: list notes.",
            "harness",
        ),
    ]
    assert read_answers(_store(bench), "notes") == {"notes__list_notes": "ask"}


def test_an_approval_says_what_your_settings_hold_back(bench: Bench) -> None:
    acts = Acts(bench)
    bench.settings.append(Rule("listing", "deny", tool="notes__list_notes"))
    tools_hash = bench.got().connector.tools_hash
    answers: Answered = {"notes__list_notes": "ask", "notes__add_note": "never"}
    _, lines = asked(acts.approve(tools_hash, answers=answers), "strong")
    assert lines[2:] == [
        ("Never used: list notes, add note.", "harness"),
        (
            "Asking you first, once no rule in Settings forbids it: list notes.",
            "harness",
        ),
    ]


def test_a_change_that_always_asks_is_shown_so_whatever_your_settings_allow(
    bench: Bench,
) -> None:
    bench.settings.append(Rule("all", "allow", action_class="compensable"))
    shown = {tool.name: tool for tool in bench.got().tools}
    add = shown["notes__add_note"]
    assert (add.answer, add.may_allow) == ("ask", False)
    # So the page's answers can be sent as they are shown.
    answers: Answered = {name: tool.answer for name, tool in shown.items()}
    assert _done(Acts(bench).approved(answers=answers))


@pytest.mark.parametrize("name", ["Wo\u200brk", "\u202eWork", "Work\u2066"])
def test_a_name_holds_nothing_you_cannot_see(bench: Bench, name: str) -> None:
    refused(_two_notions(bench).change("notion2", name=name), "bad_request")


def test_two_names_that_read_the_same_are_one(bench: Bench) -> None:
    acts = _two_notions(bench)
    refused(acts.change("notion2", name="\uff37ork"), "name_taken")


def test_a_new_account_takes_nobody_from_one_whose_file_you_deleted(
    bench: Bench,
) -> None:
    acts = Acts(bench)
    who = who_path(_store(bench), "notion")
    write_who(_store(bench), "notion", SignedInAs("w1/u1", "Garden", company=True))
    assert _server(acts.add("notion")) == "notion"
    assert not who.exists()
