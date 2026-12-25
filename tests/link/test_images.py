"""You add an image through the link, then name it as you send a message."""

import base64
from pathlib import Path

import pytest

from lamplighter.adapters.fake_images import FakeImagePreparer
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.app.link.images import (
    IMAGE_NOT_HERE,
    MOST_HELD_BYTES,
    ImageParts,
    image_add,
)
from lamplighter.app.link.sessions import ACTS, session_waiting
from lamplighter.ports import (
    MOST_IMAGE_BYTES,
    MOST_MESSAGE_IMAGES,
    Failure,
    ImagePart,
    PreparedImage,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.made_up_images import png

CHAT = "sess-chat"
PICTURE = png(280, 140)


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    made = chat_bench(tmp_path)
    made.started(CHAT)
    return made


def _piece(
    bench: ChatBench,
    piece: bytes,
    offset: int = 0,
    size: int = len(PICTURE),
    upload: str = "up-1",
) -> records.ImageAddReturns | Refusal | Failure:
    text = base64.b64encode(piece).decode("ascii")
    params = records.ImageAddParams(
        upload=upload, size=size, offset=offset, base64=text
    )
    return run(image_add(bench.context, params))


def _added(bench: ChatBench, data: bytes = PICTURE) -> records.MessageImage:
    found = _piece(bench, data, size=len(data))
    assert isinstance(found, records.ImageAddReturns) and found.image, found
    return found.image


def _reason(found: object) -> str:
    assert isinstance(found, Refusal), found
    return found.reason


def _parts(bench: ChatBench) -> ImageParts:
    return bench.context.own.get(ImageParts)


def _send(
    bench: ChatBench, images: tuple[str, ...], request_id: str = "req-1"
) -> object:
    params = records.SessionSendParams(
        session=CHAT, text="Look.", images=images, request_id=request_id
    )
    return run(bench.runner(ACTS).run("session.send", params, CLIENT))


def _saved_images(bench: ChatBench) -> list[tuple[ImagePart, ...]]:
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure), pending
    return [entry.inbound.images for entry in pending]


def test_an_image_comes_in_pieces_and_is_ready_with_the_last(bench: ChatBench) -> None:
    first = _piece(bench, PICTURE[:100])
    assert isinstance(first, records.ImageAddReturns)
    assert (first.received, first.image) == (100, None)
    last = _piece(bench, PICTURE[100:], offset=100)
    assert isinstance(last, records.ImageAddReturns) and last.image is not None
    assert last.received == len(PICTURE)
    assert (last.image.width, last.image.height) == (280, 140)
    assert last.image.media_type == "image/png"
    assert _parts(bench).pieces.coming == {}


def test_two_images_can_come_at_once(bench: ChatBench) -> None:
    _piece(bench, PICTURE[:100], upload="one")
    _piece(bench, PICTURE[:50], upload="two")
    for upload, offset in (("one", 100), ("two", 50)):
        found = _piece(bench, PICTURE[offset:], offset=offset, upload=upload)
        assert isinstance(found, records.ImageAddReturns) and found.image, upload


def test_a_piece_at_the_start_starts_the_image_over(bench: ChatBench) -> None:
    _piece(bench, b"x" * 100)
    assert _added(bench).width == 280


@pytest.mark.parametrize(
    ("piece", "offset", "size"),
    [
        (PICTURE[100:], 90, len(PICTURE)),
        (PICTURE[100:], 110, len(PICTURE)),
        (PICTURE[100:] + b"x", 100, len(PICTURE)),
        (PICTURE[100:], 100, len(PICTURE) + 1),
        (b"", 0, 0),
    ],
    ids=["again", "a gap", "past the end", "another size", "no size"],
)
def test_a_piece_out_of_place_is_refused(
    bench: ChatBench, piece: bytes, offset: int, size: int
) -> None:
    _piece(bench, PICTURE[:100])
    assert _reason(_piece(bench, piece, offset, size)) == "bad_request"


@pytest.mark.parametrize("text", ["YW Jj", "YWJ", "é"])
def test_a_piece_that_is_not_base64_is_refused(bench: ChatBench, text: str) -> None:
    params = records.ImageAddParams(upload="up-1", size=3, offset=0, base64=text)
    assert _reason(run(image_add(bench.context, params))) == "bad_request"


def test_a_file_that_cannot_be_opened_is_refused_with_the_preparer_s_words(
    bench: ChatBench,
) -> None:
    found = _piece(bench, b"no image", size=8)
    assert _reason(found) == "bad_image"
    assert isinstance(found, Refusal) and "not_an_image" in found.message.text
    assert _parts(bench).ready == {}


def test_a_file_over_the_limit_is_refused_at_its_first_piece(bench: ChatBench) -> None:
    assert _reason(_piece(bench, b"x", size=MOST_IMAGE_BYTES + 1)) == "bad_image"
    assert _parts(bench).pieces.coming == {}


def test_images_left_part_way_never_hold_more_than_the_bound(bench: ChatBench) -> None:
    half = b"x" * (MOST_IMAGE_BYTES // 2)
    for number in range(6):
        _piece(bench, half, size=MOST_IMAGE_BYTES, upload=f"up-{number}")
    coming = _parts(bench).pieces.coming
    assert sum(len(held) for _, held in coming.values()) <= MOST_HELD_BYTES
    # The oldest went first.
    assert list(coming) == ["up-2", "up-3", "up-4", "up-5"]


def test_a_message_carries_the_images_it_names_in_order(bench: ChatBench) -> None:
    one, two = _added(bench), _added(bench, png(560, 280))
    answer = _send(bench, (two.blob.id, one.blob.id))
    assert isinstance(answer, dict), answer
    ((first, second),) = _saved_images(bench)
    assert (first.width, second.width) == (560, 280)
    assert first.handle.sha256 == two.blob.id
    held = run(_parts(bench).blobs.get(first.handle))
    # The file kept is the prepared one, never the one that was added.
    made = run(_parts(bench).preparer.prepare(png(560, 280)))
    assert isinstance(made, PreparedImage) and held == made.data


def test_a_new_chat_can_start_with_an_image_alone(bench: ChatBench) -> None:
    image = _added(bench)
    params = records.SessionStartParams(
        text="", private=False, images=(image.blob.id,), request_id="req-2"
    )
    answer = run(bench.runner(ACTS).run("session.start", params, CLIENT))
    assert isinstance(answer, dict), answer
    waiting = run(session_waiting(bench.context, records.SessionWaitingParams()))
    assert isinstance(waiting, records.SessionWaitingReturns), waiting
    (row,) = waiting.messages
    assert row.message.images == (image,)
    words = row.session.first_words
    assert words is not None and words.text == "Image"


def test_a_message_that_names_no_ready_image_is_refused(bench: ChatBench) -> None:
    # A file the store holds for another reason is no image to send.
    handle = run(_parts(bench).blobs.put(b"a tool's result", "text/plain"))
    assert not isinstance(handle, Failure)
    found = _send(bench, (handle.sha256,))
    assert _reason(found) == "no_such"
    assert isinstance(found, Refusal) and found.message.text == IMAGE_NOT_HERE
    assert _saved_images(bench) == []


def test_an_image_whose_file_was_removed_is_refused(bench: ChatBench) -> None:
    image = _added(bench)
    blobs = _parts(bench).blobs
    assert isinstance(blobs, InMemoryBlobStore)
    blobs.by_hash.clear()
    assert _reason(_send(bench, (image.blob.id,))) == "no_such"


def test_an_image_whose_original_was_removed_is_sent_without_it(
    bench: ChatBench,
) -> None:
    large = png(4_000, 3_000)
    image, blobs = _added(bench, large), _parts(bench).blobs
    assert isinstance(blobs, InMemoryBlobStore)
    assert isinstance(_send(bench, (image.blob.id,)), dict)
    ((kept,),) = _saved_images(bench)
    assert kept.original is not None
    del blobs.by_hash[kept.original.sha256]
    assert isinstance(_send(bench, (image.blob.id,), "req-2"), dict)
    _, (again,) = _saved_images(bench)
    assert (again.handle, again.original) == (kept.handle, None)


def test_one_image_too_many_is_refused(bench: ChatBench) -> None:
    image = _added(bench)
    found = _send(bench, (image.blob.id,) * (MOST_MESSAGE_IMAGES + 1))
    assert _reason(found) == "bad_request"
    assert _saved_images(bench) == []


def test_a_preparer_that_cannot_run_is_a_failure_and_not_the_image_s_fault(
    bench: ChatBench,
) -> None:
    class Broken(FakeImagePreparer):
        async def prepare(self, data: bytes) -> PreparedImage | Failure:
            del data
            return Failure("unavailable", "none", "Made-up.", "test")

    _parts(bench).preparer = Broken()
    found = _piece(bench, PICTURE)
    assert isinstance(found, Failure) and found.kind == "unavailable"
