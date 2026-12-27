"""You add a file through the link, then name it as you send a message."""

import base64
import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters.fake_pdf_reader import FakePdfReader
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.app.link.files import FILE_NOT_HERE, FileParts, file_add
from lamplighter.app.link.images import image_add
from lamplighter.app.link.sessions import ACTS, session_waiting
from lamplighter.core.kept_file import EMPTY, NOT_TAKEN, TOO_LARGE, FileReaders
from lamplighter.core.link import message_file
from lamplighter.ports import (
    MOST_FILE_BYTES,
    MOST_MESSAGE_FILES,
    Failure,
    PdfPages,
    SentFile,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.file_readers import FAKE_READERS
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.made_pdf import SCAN, drawn_pdf, words
from tests.made_up_images import png

CHAT = "sess-chat"
PDF = drawn_pdf(words("Green tea"), SCAN)


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    made = chat_bench(tmp_path)
    made.started(CHAT)
    return made


def _piece(
    bench: ChatBench,
    piece: bytes,
    offset: int = 0,
    size: int = len(PDF),
    name: str = "tea.pdf",
) -> records.FileAddReturns | Refusal | Failure:
    params = records.FileAddParams(
        upload="up-1",
        name=name,
        size=size,
        offset=offset,
        base64=base64.b64encode(piece).decode("ascii"),
    )
    return run(file_add(bench.context, params))


def _added(
    bench: ChatBench, data: bytes = PDF, name: str = "tea.pdf"
) -> records.MessageFile:
    found = _piece(bench, data, size=len(data), name=name)
    assert isinstance(found, records.FileAddReturns) and found.file, found
    return found.file


def _added_image(bench: ChatBench) -> str:
    data = png(280, 140)
    params = records.ImageAddParams(
        upload="up-2",
        size=len(data),
        offset=0,
        base64=base64.b64encode(data).decode("ascii"),
    )
    found = run(image_add(bench.context, params))
    assert isinstance(found, records.ImageAddReturns) and found.image, found
    return found.image.blob.id


def _reason(found: object) -> str:
    assert isinstance(found, Refusal), found
    return found.reason


def _blobs(bench: ChatBench) -> InMemoryBlobStore:
    blobs = bench.context.own.get(FileParts).blobs
    assert isinstance(blobs, InMemoryBlobStore)
    return blobs


def _send(
    bench: ChatBench,
    files: tuple[str, ...],
    images: tuple[str, ...] = (),
    request_id: str = "req-1",
) -> object:
    params = records.SessionSendParams(
        session=CHAT,
        text="What is it?",
        images=images,
        files=files,
        request_id=request_id,
    )
    return run(bench.runner(ACTS).run("session.send", params, CLIENT))


def _saved_files(bench: ChatBench) -> list[tuple[SentFile, ...]]:
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure), pending
    return [entry.inbound.files for entry in pending]


def test_a_pdf_comes_in_pieces_and_is_read_with_the_last(bench: ChatBench) -> None:
    first = _piece(bench, PDF[:100])
    assert isinstance(first, records.FileAddReturns)
    assert (first.received, first.file) == (100, None)
    last = _piece(bench, PDF[100:], offset=100, name="/made/up/tea.pdf")
    assert isinstance(last, records.FileAddReturns) and last.file is not None
    file = last.file
    assert last.received == len(PDF)
    assert (file.name, file.file_kind) == ("tea.pdf", "pdf")
    assert (file.pages, file.pictures, file.blob.bytes) == (2, 1, len(PDF))
    # What the app opens again is the file as it was added.
    assert _blobs(bench).by_hash[file.blob.id] == PDF


def test_a_text_file_has_no_pages(bench: ChatBench) -> None:
    file = _added(bench, b"kind,cups\ngreen,2\n", "tea.csv")
    assert (file.name, file.file_kind, file.pages) == ("tea.csv", "text", None)


@pytest.mark.parametrize(
    ("data", "says"),
    [(b"\x1f\x8b\0\0 packed", NOT_TAKEN), (b"%PDF-1.4 cut", "This PDF is damaged")],
)
def test_a_file_that_cannot_be_read_is_refused_with_why(
    bench: ChatBench, data: bytes, says: str
) -> None:
    found = _piece(bench, data, size=len(data))
    assert _reason(found) == "bad_file"
    assert isinstance(found, Refusal) and found.message.text.startswith(says)
    assert bench.context.own.get(FileParts).ready == {}


def test_a_file_over_the_limit_is_refused_at_its_first_piece(bench: ChatBench) -> None:
    found = _piece(bench, b"x", size=MOST_FILE_BYTES + 1)
    assert _reason(found) == "bad_file"
    assert isinstance(found, Refusal) and found.message.text == TOO_LARGE
    assert bench.context.own.get(FileParts).pieces.coming == {}


def test_an_empty_file_says_so(bench: ChatBench) -> None:
    found = _piece(bench, b"", size=0)
    assert _reason(found) == "bad_file"
    assert isinstance(found, Refusal) and found.message.text == EMPTY


def test_a_piece_out_of_place_is_refused(bench: ChatBench) -> None:
    _piece(bench, PDF[:100])
    assert _reason(_piece(bench, PDF[100:], offset=90)) == "bad_request"


def test_a_locked_pdf_is_the_file_s_fault_and_a_broken_reader_is_not(
    bench: ChatBench,
) -> None:
    class Failing(FakePdfReader):
        def __init__(self, failure: Failure) -> None:
            self.failure = failure

        async def read(self, data: bytes) -> PdfPages | Failure:
            del data
            return self.failure

    def failing(failure: Failure) -> FileReaders:
        return dataclasses.replace(FAKE_READERS, pdfs=Failing(failure))

    parts = bench.context.own.get(FileParts)
    parts.readers = failing(Failure("denied", "none", "It needs a password.", "test"))
    assert _reason(_piece(bench, PDF)) == "bad_file"
    parts.readers = failing(Failure("unavailable", "none", "Made-up.", "test"))
    found = _piece(bench, PDF)
    assert isinstance(found, Failure) and found.kind == "unavailable"


def test_a_message_carries_the_files_it_names_in_order(bench: ChatBench) -> None:
    pdf, notes = _added(bench), _added(bench, b"Oolong", "notes.txt")
    image = _added_image(bench)
    answer = _send(bench, (notes.blob.id, pdf.blob.id), (image,))
    assert isinstance(answer, dict), answer
    ((first, second),) = _saved_files(bench)
    assert (first.file.name, first.shown) == ("notes.txt", "Oolong")
    assert second.shown == "[Page 1]\nGreen tea\n\n[Page 2, no text]\n\n"
    assert second.pictured == 1
    waiting = run(session_waiting(bench.context, records.SessionWaitingParams()))
    assert isinstance(waiting, records.SessionWaitingReturns), waiting
    (row,) = waiting.messages
    assert row.message.files == (notes, pdf)
    # A page of a file is no image of the message's own.
    assert row.message.images is not None and len(row.message.images) == 1


def test_your_own_images_take_their_room_before_the_pages_of_a_file(
    bench: ChatBench,
) -> None:
    pdf, image = _added(bench), _added_image(bench)
    assert isinstance(_send(bench, (pdf.blob.id,), (image,) * 10), dict)
    ((sent,),) = _saved_files(bench)
    assert sent.pictured == 0
    assert message_file(sent.file, sent.pictured).pictures == 0


def test_a_new_chat_that_starts_with_a_file_alone_has_its_name(
    bench: ChatBench,
) -> None:
    pdf = _added(bench)
    params = records.SessionStartParams(
        text="", private=True, files=(pdf.blob.id,), request_id="req-2"
    )
    run(bench.runner(ACTS).run("session.start", params, CLIENT))
    waiting = run(session_waiting(bench.context, records.SessionWaitingParams()))
    assert isinstance(waiting, records.SessionWaitingReturns), waiting
    (row,) = waiting.messages
    assert row.message.files == (pdf,)
    words = row.session.first_words
    assert words is not None and (words.text, words.source) == ("tea.pdf", "outside")


def test_a_message_that_names_no_ready_file_is_refused(bench: ChatBench) -> None:
    handle = run(_blobs(bench).put(b"a tool's result", "text/plain"))
    assert not isinstance(handle, Failure)
    found = _send(bench, (handle.sha256,))
    assert _reason(found) == "no_such"
    assert isinstance(found, Refusal) and found.message.text == FILE_NOT_HERE
    assert _saved_files(bench) == []


def test_a_file_with_any_part_of_it_removed_is_refused(bench: ChatBench) -> None:
    pdf = _added(bench)
    held = dict(_blobs(bench).by_hash)
    # The file, its text, and a small and a large picture of its scan.
    assert len(held) == 4
    for gone in held:
        _blobs(bench).by_hash.clear()
        _blobs(bench).by_hash.update({k: v for k, v in held.items() if k != gone})
        assert _reason(_send(bench, (pdf.blob.id,))) == "no_such"


def test_one_file_too_many_is_refused(bench: ChatBench) -> None:
    file = _added(bench, b"Oolong", "notes.txt")
    found = _send(bench, (file.blob.id,) * (MOST_MESSAGE_FILES + 1))
    assert _reason(found) == "bad_request"
    assert _saved_files(bench) == []
