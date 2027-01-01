"""Changes made to a copy in Google Docs, Word or Pages, and what you do with them.

The files are real Word files. Google Drive is a made-up one.
"""

import asyncio
import base64
import io
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from itertools import count
from pathlib import Path
from typing import Any, cast

import docx
import pytest
from docx.document import Document

from lamplighter.adapters import FakeWorkbookReader
from lamplighter.adapters.docx_reader import DocxReader
from lamplighter.adapters.in_memory import InMemorySentDocuments
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.adapters.word_documents import WordDocuments
from lamplighter.app.chat import Connectors
from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link import came_back
from lamplighter.app.link.artifact_change import ChangeParts
from lamplighter.app.link.artifact_sends import (
    SendParts,
    agreed_file,
    artifact_sent_file,
)
from lamplighter.app.link.came_back import CameBackParts, artifact_came_back
from lamplighter.core import artifact_parts
from lamplighter.core.artifact_tabs import Tab, held_as, tab_part, with_first_tab
from lamplighter.core.returned_changes import words_of
from lamplighter.ports import (
    FIRST,
    LAST,
    AddPart,
    ArtifactAt,
    ArtifactSend,
    BlobHandle,
    Failure,
    JsonObject,
    MovePart,
    SentDocument,
    TakeOutPart,
    WritePart,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.artifact_form import Unreadable
from lamplighter.ports.owner_link import Refusal
from tests.artifact_kit import ARTIFACT, change, done, new
from tests.link.act_kit import refused
from tests.link.test_artifact_sends import DRIVE, GMAIL, LEE, Desk, desk_with
from tests.link.test_manage_sessions import CLIENT, chats_bench, run
from tests.sheet_kit import NO_EXCEL

FORM = MarkdownDocuments()
TEXT = """# Spring trip

We leave on Friday at six.

Bring a coat, since evenings are cold.

We come home on Sunday."""
MAP = Tab("p-0000000000b1", "Map", "document")
IN_MAP = "p-0000000000b2"
AT = "2026-12-28T09:30:00.000Z"
PLACES: tuple[records.SendPlace, ...] = ("google_drive", "word", "pages")


async def write(at: ArtifactAt, today: date) -> bytes | Failure:
    del today
    return await WordDocuments().write(at, {})


@dataclass
class Trip:
    """A document, a copy of it in another app, and what comes back from there."""

    desk: Desk
    drive: InMemorySentDocuments
    connectors: Connectors
    place: records.SendPlace
    copy: str = ""

    @property
    def now(self) -> ArtifactAt:
        found = run(
            self.desk.bench.context.own.get(KeptThings).artifacts.library.get(ARTIFACT)
        )
        assert isinstance(found, ArtifactAt)
        return found

    @property
    def text(self) -> list[str]:
        return [words_of(part) for part in self.now.parts]

    def goes_out(self, **more: Any) -> None:
        """Send the copy, with your yes where one is asked for."""
        if self.place == "google_drive":
            self.desk.answers(self.desk.sent(**more), "yes")
        else:
            answer = self.desk.presses(self.place, **more)
            assert isinstance(answer, dict), answer
        self.copy = self.shown().id

    def shown(self) -> records.ArtifactSend:
        return self.desk.shown()[0]

    def file(self) -> bytes:
        """The file that you and the copy last agreed on."""
        file = agreed_file(self.saved())
        assert file is not None
        data = run(self.desk.bench.blobs.get(file.file))
        assert isinstance(data, bytes), data
        return data

    def saved(self) -> ArtifactSend:
        """Give the copy's own row."""
        send = run(self.desk.context.own.get(SendParts).sends.get(self.copy))
        assert isinstance(send, ArtifactSend), send
        return send

    def comes_back(self, *changes: Callable[[Document], Any]) -> records.CameBack:
        """Give what you are shown after these changes to the copy."""
        found = self.look(changed(self.file(), *changes))
        assert isinstance(found, records.ArtifactCameBackReturns), found
        return found.came

    def look(self, data: bytes) -> object:
        added = None
        if self.place == "google_drive":
            self.drive.held[("drive", "f-1")] = SentDocument(data, AT)
        else:
            kept = run(self.desk.bench.blobs.put(data, "made-up/bytes"))
            assert isinstance(kept, BlobHandle), kept
            added = kept.sha256
        return self.asks(added)

    def asks(self, added: str | None) -> object:
        params = records.ArtifactCameBackParams(send=self.copy, file=added)
        return run(artifact_came_back(self.desk.context, params))

    def settles(
        self, came: records.CameBack, *take: str, request: str | None = None
    ) -> object:
        params = records.ArtifactSettleParams(
            send=self.copy,
            file=came.blob.id,
            version=came.version,
            take=take,
            request_id=request or self.desk.bench.request(),
        )
        return run(self.desk.runner.run("artifact.settle", params, CLIENT))

    def saves(self, *edits: Any) -> None:
        """Change the document here, as you do in the app."""
        store = self.desk.bench.context.own.get(KeptThings).artifacts.store
        request = f"change-{self.now.version}"
        done(run(store.save(change(*edits, change_id=request))))

    def gets_tabs(self) -> None:
        """Put the document in its first tab, and add one more with a line in it."""
        ids = count(0xA1)
        first = with_first_tab(self.now, lambda: f"p-{next(ids):012x}")
        line = AddPart(IN_MAP, "text", MAP.part_id, FIRST, words("Take the ferry."))
        self.saves(*first, tab_part(MAP, LAST), line)

    def in_tab(self, name: str) -> list[str]:
        """Give what stands in the tab with this name."""
        ((_, held),) = [
            each for each in held_as(self.now, "document") if each[0] == name
        ]
        return [words_of(part) for part in held.parts]


def words(text: str) -> JsonObject:
    return {"runs": [{"text": text}]}


def changed(data: bytes, *changes: Callable[[Document], Any]) -> bytes:
    """Change a Word file as a person does."""
    file = docx.Document(io.BytesIO(data))
    for each in changes:
        each(file)
    out = io.BytesIO()
    file.save(out)
    return out.getvalue()


def say(start: str, words: str) -> Callable[[Document], None]:
    """Write a paragraph anew."""

    def to(file: Document) -> None:
        paragraph = next(p for p in file.paragraphs if p.text.startswith(start))
        paragraph.runs[0].text = words

    return to


def add(words: str) -> Callable[[Document], Any]:
    """Write a paragraph at the end."""
    return lambda file: file.add_paragraph(words)


def trip_in(folder: Path, place: records.SendPlace) -> Trip:
    bench = chats_bench(folder)
    stores = bench.context.own.get(KeptThings).artifacts
    ids = count(1)
    edits = FORM.read(TEXT, lambda: f"p-{next(ids):012x}")
    assert not isinstance(edits, Unreadable)
    done(run(stores.store.make(new(*cast(Any, edits)))))
    drive = InMemorySentDocuments()
    connectors = Connectors(
        sent_documents=drive, document_accounts=frozenset({"drive"})
    )
    words = DocxReader([])
    changes = artifact_parts.ArtifactParts(
        stores.store,
        stores.library,
        stores.comments,
        {"document": FORM},
        FakeWorkbookReader(),
        words,
        NO_EXCEL,
    )
    trip = Trip(cast(Desk, None), drive, connectors, place)
    parts = CameBackParts(words, bench.blobs, lambda: trip.connectors)
    more = [ChangeParts(changes), parts]
    trip.desk = desk_with(bench, write, [DRIVE, GMAIL], more)
    trip.goes_out()
    return trip


@pytest.fixture(params=PLACES)
def trip(request: pytest.FixtureRequest, tmp_path: Path) -> Trip:
    return trip_in(tmp_path, request.param)


@pytest.fixture
def in_drive(tmp_path: Path) -> Trip:
    return trip_in(tmp_path, "google_drive")


@pytest.fixture
def in_word(tmp_path: Path) -> Trip:
    return trip_in(tmp_path, "word")


def test_a_copy_nobody_changed_has_nothing_to_show(trip: Trip) -> None:
    came = trip.comes_back()
    assert (came.changes, came.shown_only, came.version) == ((), False, 1)


def test_what_was_changed_there_is_shown_beside_yours(trip: Trip) -> None:
    came = trip.comes_back(say("Bring", "Bring two coats."), add("Call Mira."))
    told = [(each.sort, each.old.text, each.new.text) for each in came.changes]
    assert told == [
        ("changed", "Bring a coat, since evenings are cold.", "Bring two coats."),
        ("added", "", "Call Mira."),
    ]
    assert trip.text[2].startswith("Bring a coat")
    writer = "outside" if trip.place == "google_drive" else "you"
    assert {each.new.source for each in came.changes} == {writer}


def test_the_ones_you_take_are_one_new_version_of_yours(trip: Trip) -> None:
    came = trip.comes_back(say("Bring", "Bring two coats."), add("Call Mira."))
    assert trip.settles(came, *[each.id for each in came.changes])
    assert trip.now.version == 2
    assert trip.text[2:] == [
        "Bring two coats.",
        "We come home on Sunday.",
        "Call Mira.",
    ]
    assert trip.now.head.outside == (trip.place == "google_drive")
    assert trip.comes_back().changes == ()


def test_what_you_leave_out_is_not_told_of_again(trip: Trip) -> None:
    came = trip.comes_back(say("Bring", "Bring two coats."), add("Call Mira."))
    trip.settles(came)
    assert trip.now.version == 1
    assert trip.comes_back().changes == ()
    (more,) = trip.comes_back(say("We come", "We stay.")).changes
    assert more.new.text == "We stay."


def test_a_part_you_changed_here_too_is_marked_and_kept_until_you_choose(
    trip: Trip,
) -> None:
    part = trip.now.parts[2]
    body: JsonObject = {
        "runs": [{**cast(Any, part.body)["runs"][0], "text": "No coat."}]
    }
    trip.saves(WritePart(part.part_id, 1, body, "No coat."))
    came = trip.comes_back(say("Bring", "Bring two coats."))
    (both,) = came.changes
    assert (both.both, both.old.text, came.version) == (True, "No coat.", 2)
    trip.settles(came, both.id)
    assert trip.text[2] == "Bring two coats."


def test_a_change_made_here_since_you_looked_is_never_written_over(
    in_word: Trip,
) -> None:
    came = in_word.comes_back(say("Bring", "Bring two coats."))
    in_word.saves(TakeOutPart(in_word.now.parts[2].part_id, 1))
    refused(in_word.settles(came, came.changes[0].id), "changed_since_shown")
    assert len(in_word.text) == 3


def test_the_same_press_again_adds_nothing_twice(in_word: Trip) -> None:
    came = in_word.comes_back(add("Call Mira."))
    first = in_word.settles(came, came.changes[0].id, request="req-again")
    assert in_word.settles(came, came.changes[0].id, request="req-again") == first
    assert in_word.text.count("Call Mira.") == 1


def test_a_kill_after_the_version_was_saved_adds_nothing_twice(in_word: Trip) -> None:
    came = in_word.comes_back(add("Call Mira."))
    taken = in_word.settles(came, came.changes[0].id, request="req-killed")
    connection = in_word.desk.bench.connection
    connection.execute("UPDATE artifact_sends SET settled = NULL")
    connection.execute("DELETE FROM act_requests")
    assert in_word.settles(came, came.changes[0].id, request="req-killed") == taken
    assert in_word.text.count("Call Mira.") == 1
    assert in_word.comes_back().changes == ()


def test_a_change_that_is_not_in_the_file_is_not_taken(in_word: Trip) -> None:
    came = in_word.comes_back(add("Call Mira."))
    refused(in_word.settles(came, "new-77"), "bad_request")


def test_a_file_that_is_not_kept_any_more_is_looked_at_again(in_word: Trip) -> None:
    refused(in_word.asks("ab" * 32), "no_such")


def test_a_file_that_is_no_word_file_says_so(in_word: Trip) -> None:
    refused(in_word.look(b"not a Word file"), "not_brought_back")


def test_the_file_of_a_copy_is_given_whole(in_word: Trip) -> None:
    params = records.ArtifactSentFileParams(send=in_word.copy, offset=None)
    found = run(artifact_sent_file(in_word.desk.context, params))
    assert isinstance(found, records.ArtifactSentFileReturns)
    assert base64.b64decode(found.base64) == in_word.file()
    assert found.next_offset is None
    beyond = replace(params, offset=10_000_000)
    refused(run(artifact_sent_file(in_word.desk.context, beyond)), "bad_request")


def test_a_copy_opened_on_this_mac_asks_nobody(in_word: Trip) -> None:
    shown = in_word.shown()
    assert (shown.state, shown.session, shown.can_undo) == ("sent", None, False)
    assert shown.file is not None and shown.file.name == "Picnic plan.docx"
    assert run(in_word.desk.loop.due()) == ()
    refused(in_word.desk.presses("pages", people=(LEE,)), "bad_request")


def test_a_copy_can_be_opened_here_while_all_work_is_kept_here(in_word: Trip) -> None:
    held = in_word.desk.context.settings.held
    held.put(replace(held.get(), keep_here=True))
    assert isinstance(in_word.desk.presses("word"), dict)


def test_a_copy_in_an_account_that_is_gone_says_so(in_drive: Trip) -> None:
    in_drive.connectors = Connectors()
    refused(in_drive.asks(None), "no_account")


def test_why_google_did_not_give_it_is_said(in_drive: Trip) -> None:
    in_drive.drive.failure = Failure("denied", "none", "The API is off.", "made-up")
    found = in_drive.asks(None)
    assert isinstance(found, Refusal)
    assert (found.reason, found.message.text) == ("not_brought_back", "The API is off.")


def test_a_sign_in_that_ran_out_says_what_to_do(in_drive: Trip) -> None:
    in_drive.drive.failure = Failure("needs_user", "none", "drive: 400", "made-up")
    found = in_drive.asks(None)
    assert isinstance(found, Refusal)
    assert found.message.text == "Google Drive needs you to sign in again."


def test_only_a_copy_on_this_mac_is_handed_in(in_drive: Trip) -> None:
    refused(in_drive.asks("ab" * 32), "bad_request")


def test_nothing_comes_back_from_an_email(in_drive: Trip) -> None:
    in_drive.desk.answers(in_drive.desk.sent("gmail", people=(LEE,)), "yes")
    in_drive.copy = in_drive.shown().id
    assert in_drive.shown().file is None
    refused(in_drive.asks(None), "bad_request")


def test_too_many_changes_are_not_shown(
    in_word: Trip, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(came_back, "MOST_CHANGES", 1)
    data = changed(in_word.file(), add("One."), add("Two."))
    refused(in_word.look(data), "not_brought_back")


def test_of_a_long_part_you_see_the_place_that_differs(in_word: Trip) -> None:
    long = "All of this stays. " * 400
    first = in_word.comes_back(add(long + "Go left."))
    (added,) = first.changes
    assert added.new.cut and len(added.new.text) == 4_000
    in_word.settles(first, added.id)
    (other,) = in_word.comes_back(say(long, long + "Go right.")).changes
    # You see a few words of what stayed, and then the place.
    assert (other.sort, other.new.cut, len(other.new.text)) == ("changed", True, 66)
    assert other.new.text.endswith("All of this stays. Go right.")
    assert other.old.text.endswith("All of this stays. Go left.")


def test_a_copy_of_a_deleted_document_is_not_read(in_word: Trip) -> None:
    params = records.ArtifactDeleteParams(artifact=ARTIFACT, request_id="req-gone")
    gone = asyncio.run(in_word.desk.runner.run("artifact.delete", params, CLIENT))
    assert isinstance(gone, dict), gone
    refused(in_word.asks("ab" * 32), "no_such")
    file = records.ArtifactSentFileParams(send=in_word.copy, offset=None)
    refused(run(artifact_sent_file(in_word.desk.context, file)), "no_such")


def test_what_a_copy_was_settled_with_is_kept(in_word: Trip) -> None:
    came = in_word.comes_back(add("Call Mira."))
    in_word.settles(came)
    send = in_word.saved()
    assert send.settled is not None
    assert send.settled.file.file.sha256 == came.blob.id
    assert send.settled.part_ids[-1] is None
    file = in_word.shown().file
    assert file is not None and file.settled


def test_a_copy_that_was_never_settled_says_so(in_word: Trip) -> None:
    file = in_word.shown().file
    assert file is not None and not file.settled


def test_a_look_at_google_keeps_a_file_only_when_there_is_something_to_settle(
    in_drive: Trip,
) -> None:
    blobs = in_drive.desk.bench.blobs
    # Google makes the file anew each time, with other bytes that say the same.
    same = in_drive.comes_back(
        lambda document: setattr(document.core_properties, "author", "G")
    )
    assert same.changes == ()
    assert run(blobs.held_as(same.blob.id)) is None
    other = in_drive.comes_back(add("Call Mira."))
    assert run(blobs.held_as(other.blob.id)) is not None


def test_a_copy_of_one_tab_holds_only_that_and_comes_back_into_it(trip: Trip) -> None:
    trip.gets_tabs()
    trip.goes_out(version=2, tab=MAP.part_id)
    assert trip.shown().tab == MAP.part_id
    sent = trip.shown().file
    assert sent is not None and sent.name == "Picnic plan - Map.docx"
    file = docx.Document(io.BytesIO(trip.file()))
    assert [each.text for each in file.paragraphs] == ["Take the ferry."]
    came = trip.comes_back(add("Then walk up."))
    before = trip.in_tab("Document")
    trip.settles(came, came.changes[0].id)
    assert trip.in_tab("Map") == ["Take the ferry.", "Then walk up."]
    assert trip.in_tab("Document") == before
    assert trip.comes_back().changes == ()


def test_a_copy_from_before_the_tabs_comes_back_into_the_tab_with_its_text(
    trip: Trip,
) -> None:
    trip.gets_tabs()
    trip.saves(MovePart(MAP.part_id, 2, None, FIRST))
    came = trip.comes_back(say("Bring", "Bring two coats."), add("Call Mira."))
    assert len(came.changes) == 2
    trip.settles(came, *[each.id for each in came.changes])
    assert trip.in_tab("Document")[2:] == [
        "Bring two coats.",
        "We come home on Sunday.",
        "Call Mira.",
    ]
    assert trip.in_tab("Map") == ["Take the ferry."]
    # What it is compared with from now on has tabs too.
    (more,) = trip.comes_back(say("We come", "We stay.")).changes
    assert (more.sort, more.old.text) == ("changed", "We come home on Sunday.")


def test_a_copy_of_a_deleted_tab_has_nowhere_to_come_back_to(in_word: Trip) -> None:
    in_word.gets_tabs()
    in_word.goes_out(version=2, tab=MAP.part_id)
    in_word.saves(TakeOutPart(IN_MAP, 2), TakeOutPart(MAP.part_id, 2))
    refused(in_word.look(changed(in_word.file(), add("Late."))), "no_such")


def test_an_artifact_with_tabs_goes_out_one_tab_at_a_time(in_word: Trip) -> None:
    in_word.gets_tabs()
    refused(in_word.desk.presses("word", version=2), "no_such")
    refused(in_word.desk.presses("word", version=2, tab=IN_MAP), "no_such")
