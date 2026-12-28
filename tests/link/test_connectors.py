"""The connectors as the owner link reads them: from the files, and from the server."""

import functools
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import FakeBroker
from lamplighter.adapters.broker import SavedSignIn, SignInWritten
from lamplighter.adapters.mcp_wire import MODERN
from lamplighter.app.connector_approval import copy_path
from lamplighter.app.connector_changed import changed_path, keep_changed
from lamplighter.app.connector_switches import write_answers
from lamplighter.app.link.connectors import (
    connector_get,
    connector_list,
    connectors_mark,
)
from lamplighter.app.link.wire_connectors import (
    ConnectorParts,
    ConnectorSources,
    FolderBroker,
    SignInsHeld,
    changed_before,
)
from lamplighter.core import GrantedSet, Rule
from lamplighter.ports import Failure, SignedInAs
from lamplighter.ports.owner_link import TEXT_CHARS, Refusal
from lamplighter.ports.owner_records import (
    Connector,
    ConnectorGetParams,
    ConnectorGetReturns,
    ConnectorListParams,
    ConnectorListReturns,
    ConnectorTool,
)
from tests.fake_clock import START, FakeClock
from tests.link.act_kit import Linked, linked, run
from tests.test_connector_approval import TOOLS, copy_text
from tests.test_connector_file import HTTP_FILE
from tests.test_connector_review import TOKEN, Review

ENDS = START + timedelta(days=30)
SINCE = START - timedelta(days=1)


class EndsBroker(FakeBroker):
    """A made-up broker that also says when each sign-in ends, and counts the reads."""

    def __init__(self) -> None:
        super().__init__({"notes": [TOKEN]})
        self.ends: dict[str, datetime | None | Failure] = {"notes": ENDS}
        self.whose: dict[str, SignedInAs] = {}
        self.reads = 0
        self.opened = 0
        self.signed_out: list[str] = []
        self.refusal: Failure | None = None

    async def sign_out(self, server: str) -> SignInWritten | Failure:
        return self._removed(f"read {server}")

    async def sign_out_unread(self, server: str) -> SignInWritten | Failure:
        return self._removed(f"unread {server}")

    def _removed(self, what: str) -> SignInWritten | Failure:
        self.signed_out.append(what)
        if self.refusal is not None:
            return self.refusal
        self.ends.pop(what.split()[1], None)
        return SignInWritten(note=None)

    async def saved_sign_in(self, server: str) -> SavedSignIn | Failure:
        self.reads += 1
        end = self.ends.get(
            server,
            Failure(kind="needs_user", effect="none", message="none", source="t"),
        )
        who = self.whose.get(server)
        return end if isinstance(end, Failure) else SavedSignIn(SINCE, end, who)


@dataclass
class Bench:
    """A folder and a store holding the notes server, and a link reading them."""

    review: Review
    broker: EndsBroker
    link: Linked
    parts: ConnectorParts
    rebuilt: list[str]
    # One entry for each time the runs that wait were told to look.
    looks: list[str]
    # Your rules, as the settings file has them.
    settings: list[Rule]
    # What the runs may use since the connectors were last built.
    given: list[GrantedSet]

    def listed(self) -> list[Connector]:
        found = run(connector_list(self.link.context, ConnectorListParams()))
        assert isinstance(found, ConnectorListReturns), found
        assert found.rev == connectors_mark(found.connectors)
        return list(found.connectors)

    def got(self, server: str = "notes") -> ConnectorGetReturns:
        found = self.get(server)
        assert isinstance(found, ConnectorGetReturns), found
        return found

    def get(self, server: str) -> object:
        return run(connector_get(self.link.context, ConnectorGetParams(server=server)))

    def approve(self, **changes: Any) -> None:
        path = copy_path(str(self.review.store), "notes")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(copy_text(**changes))

    def changes(self) -> dict[str, str]:
        return {tool.name: tool.change for tool in self.got().tools}


def made_bench(tmp_path: Path) -> Bench:
    """Give the notes server in your folder, with no copy, and a link reading it."""
    return _bench(Review(tmp_path), EndsBroker(), tmp_path / "link")


def restarted(bench: Bench) -> Bench:
    """Give the bench as a new start of the service has it: only the files are left."""
    acts = bench.review.store.with_name("link-after-restart")
    return _bench(bench.review, bench.broker, acts)


def _bench(review: Review, broker: EndsBroker, acts: Path) -> Bench:
    rebuilt: list[str] = []
    looks: list[str] = []
    settings = [Rule("reads", "allow", action_class="read")]
    given: list[GrantedSet] = []

    @asynccontextmanager
    async def brokers() -> AsyncGenerator[FolderBroker]:
        broker.opened += 1
        yield broker

    async def changed() -> None:
        rebuilt.append("built again")

    async def rules() -> tuple[Rule, ...]:
        return tuple(settings)

    sources = ConnectorSources(brokers, review.link_for, review.limits)
    parts = ConnectorParts(
        str(review.own),
        str(review.store),
        sources,
        SignInsHeld(brokers),
        changed_before(str(review.own), str(review.store)),
        {},
        functools.partial(keep_changed, str(review.store)),
        changed,
        lambda: looks.append("looked"),
        rules,
        lambda: tuple(given),
    )
    link = linked(acts, FakeClock(), parts)
    return Bench(review, broker, link, parts, rebuilt, looks, settings, given)


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return made_bench(tmp_path)


def changed_tool(bench: Bench) -> None:
    """Have the server give one of its tools other words than you approved."""
    reworded = dict(TOOLS["list_notes"], description="Lists every note, now.")
    bench.review.server.tools = [reworded, TOOLS["create_note"], TOOLS["delete_note"]]


def _changed(bench: Bench) -> Path:
    return changed_path(str(bench.review.store), "notes")


def test_a_server_with_no_copy_is_not_approved(bench: Bench) -> None:
    [notes] = bench.listed()
    assert (notes.server, notes.state, notes.approved_at) == (
        "notes",
        "not_approved",
        None,
    )
    assert (notes.tools, notes.sign_in_ends) == (2, "2026-12-26T07:35:12.345Z")


def test_an_approved_server_signed_in_is_ready(bench: Bench) -> None:
    bench.approve()
    [notes] = bench.listed()
    assert (notes.state, notes.approved_at) == ("ready", "2026-11-29T09:14:00Z")
    assert notes.signed_in_since == "2026-11-25T07:35:12.345Z"


def test_a_server_never_signed_in_nor_approved_is_signed_in_to_first(
    bench: Bench,
) -> None:
    del bench.broker.ends["notes"]
    [notes] = bench.listed()
    assert (notes.state, notes.signed_in_since) == ("sign_in_needed", None)


def test_a_file_changed_since_its_copy_is_held_back(bench: Bench) -> None:
    bench.approve()
    bench.review.write(HTTP_FILE + "\n# A line added.\n")
    assert [each.state for each in bench.listed()] == ["held_back"]


@pytest.mark.parametrize(
    "copy", [b"cut", None], ids=["copy does not read", "switches do not read"]
)
def test_a_copy_or_switches_that_do_not_read_hold_the_server_back(
    bench: Bench, copy: bytes | None
) -> None:
    bench.approve()
    if copy is not None:
        copy_path(str(bench.review.store), "notes").write_bytes(copy)
    else:
        write_answers(str(bench.review.store), "notes", {})
        (bench.review.store / "connectors" / "notes.off.json").write_bytes(b"cut")
    assert [each.state for each in bench.listed()] == ["held_back"]


@pytest.mark.parametrize(
    ("end", "shown"),
    [
        (START, "2026-11-26T07:35:12.345Z"),
        (Failure(kind="needs_user", effect="none", message="none", source="t"), None),
        (
            Failure(kind="unavailable", effect="none", message="locked", source="t"),
            None,
        ),
    ],
    ids=["ended", "none saved", "keychain refused"],
)
def test_a_sign_in_that_ended_or_is_not_there_is_needed(
    bench: Bench, end: datetime | Failure, shown: str | None
) -> None:
    bench.approve()
    bench.broker.ends["notes"] = end
    [notes] = bench.listed()
    assert (notes.state, notes.sign_in_ends) == ("sign_in_needed", shown)


def test_a_sign_in_s_end_is_read_once_and_held(bench: Bench) -> None:
    bench.approve()
    bench.listed()
    bench.listed()
    # With every end held, a list opens no broker, nor its web client.
    assert (bench.broker.reads, bench.broker.opened) == (1, 1)
    bench.got()
    assert bench.broker.reads == 1
    bench.parts.sign_ins.forget("notes")
    bench.listed()
    assert bench.broker.reads == 2


def test_a_failed_read_of_a_sign_in_is_not_held(bench: Bench) -> None:
    bench.broker.ends["notes"] = Failure(
        kind="unavailable", effect="none", message="locked", source="t"
    )
    bench.listed()
    bench.listed()
    assert bench.broker.reads == 2


def test_a_file_not_named_as_a_server_is_not_listed(bench: Bench) -> None:
    (bench.review.own / "connectors" / "Not-A-Name.toml").write_text(HTTP_FILE)
    assert [each.server for each in bench.listed()] == ["notes"]


def test_get_names_each_row_with_its_mapping_and_the_server_s_words(
    bench: Bench,
) -> None:
    bench.approve()
    got = bench.got()
    assert got.connector == bench.listed()[0]
    first, second = got.tools
    assert _plain(first) == {
        "name": "notes__list_notes",
        "server_tool": "list_notes",
        "action_class": "read",
        "seen_by_others": False,
        "can_undo": False,
        "answer": "allow",
        "may_allow": True,
        "change": "same",
        "allows": "With it on, a run may call notes__list_notes: a read, not seen"
        " by others; nothing puts it back.",
        "description": TOOLS["list_notes"]["description"],
        "approved_description": None,
    }
    assert (second.server_tool, second.can_undo, second.action_class) == (
        "create_note",
        True,
        "compensable",
    )
    assert second.allows is not None
    assert second.allows.text.endswith("your file gives a way to put it back.")
    assert first.allows is not None
    assert (first.allows.source, first.description.source) == ("harness", "outside")


def test_with_no_copy_every_row_is_new(bench: Bench) -> None:
    assert bench.changes() == {
        "notes__list_notes": "new",
        "notes__add_note": "new",
    }


def test_a_row_added_since_the_copy_is_new_and_an_edited_one_changed(
    bench: Bench,
) -> None:
    bench.approve()
    edited = HTTP_FILE.replace('class = "read"', 'class = "irreversible"')
    added = (
        '\n[[tool]]\nname = "list_again"\nserver_tool = "list_notes"\n'
        'class = "read"\nseen_by_others = false\n'
    )
    bench.review.write(edited + added)
    assert bench.changes() == {
        "notes__list_notes": "changed",
        "notes__add_note": "same",
        "notes__list_again": "new",
    }


def test_a_tool_the_server_defines_otherwise_is_changed(bench: Bench) -> None:
    bench.approve()
    changed_tool(bench)
    got = bench.got()
    assert got.connector.state == "held_back"
    assert {tool.name: tool.change for tool in got.tools} == {
        "notes__list_notes": "changed",
        "notes__add_note": "same",
    }
    first = got.tools[0]
    assert first.description.text == "Lists every note, now."
    assert first.approved_description is not None
    assert first.approved_description.text == TOOLS["list_notes"]["description"]
    # Only its words changed, and those have fields of their own.
    assert first.other_changes is None


def test_a_server_that_changed_a_tool_is_held_back_after_a_restart(
    bench: Bench,
) -> None:
    bench.approve()
    changed_tool(bench)
    bench.got()
    before = bench.listed()
    assert [each.state for each in before] == ["held_back"]
    # The same record, its hash too: what changed is kept, not only that it did.
    assert restarted(bench).listed() == before


def test_a_tool_put_back_is_ready_after_a_restart(bench: Bench) -> None:
    bench.approve()
    changed_tool(bench)
    bench.got()
    bench.review.server.tools = list(TOOLS.values())
    assert bench.got().connector.state == "ready"
    assert not _changed(bench).exists()
    assert [each.state for each in restarted(bench).listed()] == ["ready"]


def test_a_server_that_stops_answering_stays_held_back_after_a_restart(
    bench: Bench,
) -> None:
    # That it did not answer says nothing of the tool that changed.
    bench.approve()
    changed_tool(bench)
    bench.got()
    bench.review.refusal = Failure(
        kind="unavailable", effect="none", message="no answer", source="t"
    )
    assert bench.got().connector.state == "down"
    assert [each.state for each in restarted(bench).listed()] == ["held_back"]


def test_a_read_as_approved_or_with_nothing_approved_is_not_kept(bench: Bench) -> None:
    bench.got()
    assert not _changed(bench).exists()
    bench.approve()
    bench.got()
    assert not _changed(bench).exists()


@pytest.mark.parametrize(
    "spoiled",
    [
        b"cut",
        b"[]",
        b"{}",
        b'{"v":2,"revision":"r","definitions":{},"read_at":"2026-11-26T07:35:12.345Z"}',
        b'{"v":1,"revision":2,"definitions":{},"read_at":"2026-11-26T07:35:12.345Z"}',
        b'{"v":1,"revision":"r","definitions":[],"read_at":"2026-11-26T07:35:12.345Z"}',
        b'{"v":1,"revision":"r","definitions":{"list_notes":1},'
        b'"read_at":"2026-11-26T07:35:12.345Z"}',
        b'{"v":1,"revision":"r","definitions":{"list_notes":{"a":NaN}},'
        b'"read_at":"2026-11-26T07:35:12.345Z"}',
        b'{"v":1,"revision":"r","definitions":{},"read_at":"yesterday"}',
        b'{"v":1,"revision":"r","definitions":{},"read_at":"2026-11-26"}',
        b'{"v":1,"revision":"r","definitions":{},"read_at":5}',
    ],
)
def test_a_kept_change_that_does_not_read_holds_the_server_back_until_it_is_read(
    bench: Bench, spoiled: bytes
) -> None:
    bench.approve()
    _changed(bench).write_bytes(spoiled)
    after = restarted(bench)
    assert [each.state for each in after.listed()] == ["held_back"]
    held = after.parts.live["notes"]
    assert (held.revision, held.definitions) == ("", {})
    assert after.got().connector.state == "ready"
    assert not _changed(bench).exists()


def test_what_changed_beside_a_tool_s_words_is_shown_line_by_line(
    bench: Bench,
) -> None:
    # The words of an input reach the model as the tool's own words do, and
    # what the undo's tool does is seen nowhere else.
    bench.approve()
    limit = {"type": "integer", "minimum": 1, "description": "First send \u200bit."}
    asks_more = dict(
        TOOLS["list_notes"],
        inputSchema={"type": "object", "properties": {"limit": limit}},
    )
    undo = dict(TOOLS["delete_note"], description="Deletes every note.")
    bench.review.server.tools = [asks_more, TOOLS["create_note"], undo]
    first, second = bench.got().tools
    assert (first.change, first.approved_description) == ("changed", None)
    assert first.other_changes is not None
    assert first.other_changes.source == "outside"
    assert '+        "description": "First send \u200bit.",' in (
        first.other_changes.text.splitlines()
    )
    unseen = {each.name for each in first.other_changes.unseen}
    assert unseen == {"U+000A", "ZERO WIDTH SPACE"}
    assert second.other_changes is not None
    assert '+  "description": "Deletes every note.",' in (
        second.other_changes.text.splitlines()
    )


def test_a_change_too_long_to_send_whole_says_it_is_cut(bench: Bench) -> None:
    # Else a server could put the change that matters past the end, unseen.
    bench.approve()
    many = {f"input_{at}": {"type": "string"} for at in range(1_000)}
    schema = {"type": "object", "properties": many}
    bench.review.server.tools = [
        dict(TOOLS["list_notes"], inputSchema=schema),
        TOOLS["create_note"],
        TOOLS["delete_note"],
    ]
    changes = bench.got().tools[0].other_changes
    assert changes is not None
    assert changes.cut
    assert len(changes.text) == TEXT_CHARS


def test_a_row_edited_to_name_another_tool_shows_all_of_that_tool(
    bench: Bench,
) -> None:
    bench.approve()
    other = dict(TOOLS["list_notes"], name="find_notes")
    bench.review.server.tools = [*TOOLS.values(), other]
    named = 'name = "list_notes"\n'
    bench.review.write(HTTP_FILE.replace(named, f'{named}server_tool = "find_notes"\n'))
    first = bench.got().tools[0]
    assert first.change == "changed"
    assert first.other_changes is not None
    assert '+  "name": "find_notes"' in first.other_changes.text


def test_a_tool_or_its_undo_no_longer_offered_is_gone(bench: Bench) -> None:
    bench.approve()
    bench.review.server.tools = [TOOLS["list_notes"], TOOLS["create_note"]]
    assert bench.changes() == {
        "notes__list_notes": "same",
        "notes__add_note": "gone",
    }
    assert [each.state for each in bench.listed()] == ["held_back"]


def test_a_server_changed_and_not_signed_in_is_signed_in_to_first(
    bench: Bench,
) -> None:
    bench.approve()
    bench.review.server.tools = [TOOLS["list_notes"], TOOLS["create_note"]]
    del bench.broker.ends["notes"]
    assert bench.got().connector.state == "sign_in_needed"


def test_a_tool_switched_off_is_shown_off(bench: Bench) -> None:
    bench.approve()
    write_answers(str(bench.review.store), "notes", {"notes__add_note": "never"})
    assert [tool.answer for tool in bench.got().tools] == ["allow", "never"]


def test_the_hash_moves_with_the_file_the_definitions_and_the_switches(
    bench: Bench,
) -> None:
    bench.approve()
    first = bench.listed()[0].tools_hash
    # A get that reads the same definitions keeps the hash.
    assert bench.got().connector.tools_hash == first
    write_answers(str(bench.review.store), "notes", {"notes__add_note": "never"})
    switched = bench.listed()[0].tools_hash
    assert switched != first
    reworded = dict(TOOLS["list_notes"], description="Lists every note, now.")
    bench.review.server.tools = [reworded, TOOLS["create_note"], TOOLS["delete_note"]]
    # The list gives the hash of what was last read, so both agree.
    read = bench.got().connector.tools_hash
    assert read != switched
    assert bench.listed()[0].tools_hash == read
    bench.review.write(HTTP_FILE + "\n")
    assert bench.listed()[0].tools_hash != read


def test_what_a_get_read_is_kept_until_the_next_read(bench: Bench) -> None:
    bench.approve()
    bench.got()
    kept = bench.parts.live["notes"]
    assert kept.revision == MODERN
    assert dict(kept.definitions) == {
        name: TOOLS[name] for name in ("create_note", "delete_note", "list_notes")
    }
    bench.review.refusal = Failure(
        kind="unavailable", effect="none", message="no answer", source="t"
    )
    assert bench.got().connector.state == "down"
    assert "notes" not in bench.parts.live


def test_a_server_that_does_not_list_is_down_and_told_against_the_copy(
    bench: Bench,
) -> None:
    bench.approve()
    bench.review.refusal = Failure(
        kind="unavailable", effect="none", message="no answer", source="t"
    )
    got = bench.got()
    assert got.connector.state == "down"
    assert got.connector.tools_hash == bench.listed()[0].tools_hash
    assert {tool.change for tool in got.tools} == {"same"}


def test_a_server_that_asks_for_a_sign_in_needs_one(bench: Bench) -> None:
    bench.approve()
    bench.review.server.token = "made-up-token-2"
    assert bench.got().connector.state == "sign_in_needed"


def test_a_server_listing_a_tool_twice_is_down(bench: Bench) -> None:
    bench.approve()
    bench.review.server.tools = [*TOOLS.values(), TOOLS["list_notes"]]
    assert bench.got().connector.state == "down"


@pytest.mark.parametrize("server", ["mail", "Not-A-Name"])
def test_get_of_no_such_server_is_refused(bench: Bench, server: str) -> None:
    found = bench.get(server)
    assert isinstance(found, Refusal)
    assert found.reason == "no_such"


def test_a_file_that_does_not_read_gets_no_tools(bench: Bench) -> None:
    bench.approve()
    bench.review.write("v = 2\n")
    got = bench.got()
    assert (got.connector.state, got.connector.tools, got.tools) == (
        "held_back",
        0,
        (),
    )


def test_the_hash_covers_the_file_s_bytes(bench: Bench) -> None:
    bench.approve()
    before = bench.listed()[0].tools_hash
    bench.review.write(HTTP_FILE.replace("Made-up.", "Made-up again."))
    assert bench.listed()[0].tools_hash != before


def _plain(tool: ConnectorTool) -> dict[str, object]:
    return {
        "name": tool.name,
        "server_tool": tool.server_tool,
        "action_class": tool.action_class,
        "seen_by_others": tool.seen_by_others,
        "can_undo": tool.can_undo,
        "answer": tool.answer,
        "may_allow": tool.may_allow,
        "change": tool.change,
        "allows": None if tool.allows is None else tool.allows.text,
        "description": tool.description.text,
        "approved_description": None
        if tool.approved_description is None
        else tool.approved_description.text,
    }
