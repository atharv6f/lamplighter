"""The connectors' acts: an approval of what was shown, a tool switched, a sign-out."""

import dataclasses
from pathlib import Path
from typing import cast

import pytest

from lamplighter.app.connector_approval import copy_path, read_connector, read_copy
from lamplighter.app.connector_changed import changed_path
from lamplighter.app.connector_file import mapping_path, server_names
from lamplighter.app.connector_offers import FILES
from lamplighter.app.connector_servers import ready_servers
from lamplighter.app.connector_switches import (
    read_switched_off,
    switches_path,
    write_switched_off,
)
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import (
    Confirm,
    ConnectorAddParams,
    ConnectorApproveParams,
    ConnectorRemoveParams,
    ConnectorSetToolParams,
    ConnectorSignOutParams,
)
from tests.link.act_kit import asked, present, refused
from tests.link.test_connectors import Bench, changed_tool, made_bench, restarted
from tests.test_connector_approval import TOOLS
from tests.test_connector_file import HTTP_FILE

ADDED = (
    '\n[[tool]]\nname = "list_again"\nserver_tool = "list_notes"\n'
    'class = "read"\nseen_by_others = false\n'
)


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return made_bench(tmp_path)


class Acts:
    """The acts as a client sends them, each with a request id of its own."""

    def __init__(self, bench: Bench) -> None:
        self.bench = bench
        self.requests = 0

    def approve(
        self,
        tools_hash: str,
        confirm: Confirm | None = None,
        off: tuple[str, ...] | None = None,
    ) -> object:
        params = ConnectorApproveParams(
            server="notes",
            tools_hash=tools_hash,
            off=off,
            request_id=self._request(),
            confirm=confirm,
        )
        return self.bench.link.act("connector.approve", params)

    def approved(self, off: tuple[str, ...] | None = None) -> object:
        # The yes as the app gives it: read, asked, and confirmed present.
        tools_hash = self.bench.got().connector.tools_hash
        params = ConnectorApproveParams(
            server="notes", tools_hash=tools_hash, off=off, request_id=self._request()
        )
        confirm, _ = asked(self.bench.link.act("connector.approve", params), "strong")
        again = ConnectorApproveParams(
            server="notes",
            tools_hash=tools_hash,
            off=off,
            request_id=params.request_id,
            confirm=present(confirm),
        )
        return self.bench.link.act("connector.approve", again)

    def set_tool(self, tool: str, on: bool, server: str = "notes") -> object:
        params = ConnectorSetToolParams(
            server=server, tool=tool, on=on, request_id=self._request()
        )
        return self.bench.link.act("connector.set_tool", params)

    def sign_out(self, server: str = "notes") -> object:
        params = ConnectorSignOutParams(server=server, request_id=self._request())
        return self.bench.link.act("connector.sign_out", params)

    def add(self, server: str) -> object:
        params = ConnectorAddParams(server=server, request_id=self._request())
        return self.bench.link.act("connector.add", params)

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
        ("Let your chats use notes?", "harness"),
        ("A job can only use the tools its brief names.", "harness"),
        ("Without asking you: list notes.", "harness"),
        (
            "Asking you first, unless one of your rules allows it:"
            " add note (others can see it).",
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
    assert not switches_path(_store(bench), "notes").exists()
    assert [each.state for each in bench.listed()] == ["ready"]
    # The service builds its connectors again, for the runs from now on.
    assert bench.rebuilt == ["built again"]


def test_a_first_approval_saves_off_what_you_left_off(bench: Bench) -> None:
    acts = Acts(bench)
    tools_hash = bench.got().connector.tools_hash
    _, lines = asked(acts.approve(tools_hash, off=("notes__add_note",)), "strong")
    assert lines[2:] == [
        ("Without asking you: list notes.", "harness"),
        ("Turned off: add note.", "harness"),
    ]
    assert _done(acts.approved(off=("notes__add_note",)))
    assert read_switched_off(_store(bench), "notes") == {"notes__add_note"}
    assert [each.state for each in bench.listed()] == ["ready"]


def test_an_approval_with_the_tools_left_off_switches_the_others_on(
    bench: Bench,
) -> None:
    acts = Acts(bench)
    acts.approved(off=("notes__add_note", "notes__list_notes"))
    bench.review.write(HTTP_FILE + ADDED)
    tools_hash = bench.got().connector.tools_hash
    _, lines = asked(acts.approve(tools_hash, off=("notes__add_note",)), "strong")
    # What stays off, as you left it, is not named.
    assert [text for text, _ in lines] == [
        "Let your chats use notes with these changes?",
        "New: list again.",
        "Turned on: list notes.",
        "Without asking you: list again, list notes.",
    ]
    acts.approved(off=("notes__add_note",))
    assert read_switched_off(_store(bench), "notes") == {"notes__add_note"}


def test_an_approval_naming_a_tool_that_is_not_there_is_refused(bench: Bench) -> None:
    tools_hash = bench.got().connector.tools_hash
    found = refused(Acts(bench).approve(tools_hash, off=("notes__gone",)), "no_such")
    assert found.message.text == "notes has no tool named notes__gone."
    assert not copy_path(_store(bench), "notes").exists()


def test_a_row_new_since_the_copy_is_saved_off(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    write_switched_off(_store(bench), "notes", ["notes__add_note"])
    bench.review.write(HTTP_FILE + ADDED)
    tools_hash = bench.got().connector.tools_hash
    _, lines = asked(acts.approve(tools_hash), "strong")
    # A tool as it was approved is not named.
    assert [text for text, _ in lines] == [
        "Let your chats use notes with these changes?",
        "New: list again.",
        "Turned off: list again.",
    ]
    acts.approved()
    assert read_switched_off(_store(bench), "notes") == {
        "notes__add_note",
        "notes__list_again",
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
    acts.approved(off=("notes__add_note",))
    assert bench.got().connector.state == "ready"
    reworded = dict(TOOLS["list_notes"], description="Lists every note, now.")
    bench.review.server.tools = [reworded, TOOLS["create_note"], TOOLS["delete_note"]]
    assert bench.got().connector.state == "held_back"
    assert _done(acts.approved(off=("notes__add_note",)))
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
    found = acts.set_tool("notes__add_note", on=False)
    assert _done(found)
    assert read_switched_off(_store(bench), "notes") == {"notes__add_note"}
    assert bench.rebuilt == ["built again", "built again"]


def test_switching_a_tool_on_asks_strongly_with_what_it_allows(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    write_switched_off(_store(bench), "notes", ["notes__add_note"])
    _, lines = asked(acts.set_tool("notes__add_note", on=True), "strong")
    assert lines[0] == ("Switch notes__add_note of notes on.", "harness")
    assert lines[1][0].startswith("With it on, a run may call notes__add_note:")
    assert read_switched_off(_store(bench), "notes") == {"notes__add_note"}


def test_switching_on_a_tool_already_on_is_done(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    found = acts.set_tool("notes__add_note", on=True)
    assert _done(found)
    assert read_switched_off(_store(bench), "notes") == frozenset()


def test_switching_no_such_tool_or_server_is_refused(bench: Bench) -> None:
    acts = Acts(bench)
    refused(acts.set_tool("notes__nothing", on=False), "no_such")
    refused(acts.set_tool("notes__add_note", on=False, server="mail"), "no_such")


def test_switches_that_do_not_read_refuse_a_switch(bench: Bench) -> None:
    acts = Acts(bench)
    acts.approved()
    write_switched_off(_store(bench), "notes", [])
    switches_path(_store(bench), "notes").write_bytes(b"cut")
    found = refused(acts.set_tool("notes__add_note", on=False), "bad_request")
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
    return isinstance(found, dict) and list(cast(dict[str, object], found)) == [
        "at_pos"
    ]


def test_against_a_copy_that_does_not_read_every_row_is_saved_off(
    bench: Bench,
) -> None:
    acts = Acts(bench)
    acts.approved()
    copy_path(_store(bench), "notes").write_bytes(b"cut")
    acts.approved()
    assert read_switched_off(_store(bench), "notes") == {
        "notes__list_notes",
        "notes__add_note",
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
    write_switched_off(_store(bench), "notes", ["notes__add_note"])
    params = ConnectorSetToolParams(
        server="notes", tool="notes__add_note", on=True, request_id="req-switch"
    )
    confirm, _ = asked(bench.link.act("connector.set_tool", params), "strong")
    bench.review.write(HTTP_FILE + "\n# Edited by hand.\n")
    again = dataclasses.replace(params, confirm=present(confirm))
    found = bench.link.act("connector.set_tool", again)
    # The challenge was made for the tools as they were: the runner refuses
    # a yes for another state as a challenge gone, and the app asks again.
    refused(found, "challenge_gone")
    assert read_switched_off(_store(bench), "notes") == {"notes__add_note"}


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
    write_switched_off(_store(bench), "notes", ["notes__add_note"])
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
    refused(acts.remove(), "no_such")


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


def test_a_server_added_again_after_a_removal_starts_anew(bench: Bench) -> None:
    acts = Acts(bench)
    acts.add("notion")
    bench.broker.ends["notion"] = None
    acts.remove("notion")
    assert _done(acts.add("notion"))
    shown = {each.server: each.state for each in bench.listed()}
    assert shown["notion"] == "sign_in_needed"


def test_what_was_held_of_a_file_deleted_by_hand_is_dropped(bench: Bench) -> None:
    acts = Acts(bench)
    acts.add("notion")
    bench.broker.ends["notion"] = None
    bench.listed()
    mapping_path(str(bench.review.own), "notion").unlink()
    del bench.broker.ends["notion"]
    acts.add("notion")
    shown = {each.server: each.state for each in bench.listed()}
    assert shown["notion"] == "sign_in_needed"


def test_an_approval_of_a_file_deleted_by_hand_does_not_count(bench: Bench) -> None:
    acts = Acts(bench)
    acts.add("notion")
    # A copy approved before, whose file you then deleted yourself.
    copy = copy_path(_store(bench), "notion")
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_text("{}")
    mapping_path(str(bench.review.own), "notion").unlink()
    assert _done(acts.add("notion"))
    assert not copy.exists()
