"""An image in a request, as each provider's wire format carries it."""

import asyncio
import base64
import dataclasses
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
import pytest

from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.adapters.openai_chat import GOOGLE
from lamplighter.adapters.request_images import IMAGE_GONE, IMAGE_NOT_SEEN
from lamplighter.adapters.responses import OPENAI
from lamplighter.ports import (
    MOST_PREPARED_BYTES,
    BlobHandle,
    BlobStore,
    ImagePart,
    Message,
    ModelClient,
    ModelRequest,
    TextPart,
    ToolCallPart,
    ToolResultPart,
)
from tests.anthropic import fake_server as anthropic
from tests.contract.model_clients import ask
from tests.made_up_images import png
from tests.ollama import fake_server as ollama
from tests.openai_chat import fake_server as local
from tests.openai_chat import hosted_server as hosted
from tests.responses import fake_server as responses
from tests.streams import collect

PICTURE = png(40, 30)
AS_BASE64 = base64.b64encode(PICTURE).decode("ascii")
AS_URL = f"data:image/png;base64,{AS_BASE64}"


def _anthropic(server: anthropic.Handler, blobs: BlobStore, sees: bool) -> ModelClient:
    profile = dataclasses.replace(anthropic.PROFILE, images=sees)
    return anthropic.client_for(server, profile=profile, blobs=blobs)


def _local(server: anthropic.Handler, blobs: BlobStore, sees: bool) -> ModelClient:
    profile = dataclasses.replace(local.profile_for("llama_cpp"), images=sees)
    return local.client_for(server, "llama_cpp", profile=profile, blobs=blobs)


def _hosted(server: anthropic.Handler, blobs: BlobStore, sees: bool) -> ModelClient:
    profile = dataclasses.replace(hosted.profile_for(GOOGLE), images=sees)
    return hosted.client_for(server, GOOGLE, profile=profile, blobs=blobs)


def _responses(server: anthropic.Handler, blobs: BlobStore, sees: bool) -> ModelClient:
    profile = dataclasses.replace(responses.profile_for(OPENAI), images=sees)
    return responses.client_for(server, OPENAI, profile=profile, blobs=blobs)


@dataclass(frozen=True)
class Wire:
    """One wire format: its client, and an image and a text as it writes them."""

    client: Callable[[anthropic.Handler, BlobStore, bool], ModelClient]
    turns: str
    image: dict[str, Any]
    text: str
    # Whether a text alone goes as plain text, with no list around it.
    plain: bool
    # How many calls a request and its count make: one with no way to count.
    calls: int = 2


WIRES = {
    "anthropic": Wire(
        _anthropic,
        "messages",
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/png",
                "data": AS_BASE64,
            },
        },
        "text",
        plain=False,
    ),
    "openai_chat": Wire(
        _local,
        "messages",
        {"type": "image_url", "image_url": {"url": AS_URL}},
        "text",
        plain=True,
    ),
    "hosted chat": Wire(
        _hosted,
        "messages",
        {"type": "image_url", "image_url": {"url": AS_URL}},
        "text",
        plain=True,
        calls=1,
    ),
    "responses": Wire(
        _responses,
        "input",
        {"type": "input_image", "image_url": AS_URL},
        "input_text",
        plain=True,
    ),
}


@pytest.fixture(params=list(WIRES.values()), ids=list(WIRES))
def wire(request: pytest.FixtureRequest) -> Wire:
    return request.param


def kept(blobs: InMemoryBlobStore) -> ImagePart:
    handle = asyncio.run(blobs.put(PICTURE, "image/png"))
    assert isinstance(handle, BlobHandle)
    return ImagePart(handle, 40, 30)


def sent_by(
    wire: Wire, blobs: BlobStore, request: ModelRequest, sees: bool = True
) -> list[bytes]:
    """Give the body of every call the client makes for a request and its count."""
    bodies: list[bytes] = []

    async def serve(given: httpx.Request) -> httpx.Response:
        bodies.append(given.content)
        return httpx.Response(400, content=b"{}")

    client = wire.client(serve, blobs, sees)
    collect(client, request)
    asyncio.run(client.count_tokens(request))
    assert len(bodies) == wire.calls
    return bodies


def last_turn(wire: Wire, body: bytes) -> dict[str, Any]:
    return json.loads(body)[wire.turns][-1]


def with_parts(*parts: ImagePart | TextPart) -> ModelRequest:
    return dataclasses.replace(ask(), messages=(Message("user", parts),))


def test_an_image_goes_out_before_its_text_in_a_call_and_in_a_count(wire: Wire) -> None:
    blobs = InMemoryBlobStore(MOST_PREPARED_BYTES)
    request = with_parts(kept(blobs), TextPart("What is this?"))
    for body in sent_by(wire, blobs, request):
        turn = last_turn(wire, body)
        assert turn["role"] == "user"
        words = {"type": wire.text, "text": "What is this?"}
        assert turn["content"] == [wire.image, words]


def test_the_same_request_with_an_image_gives_the_same_bytes(wire: Wire) -> None:
    blobs = InMemoryBlobStore(MOST_PREPARED_BYTES)
    request = with_parts(kept(blobs), TextPart("What is this?"))
    assert sent_by(wire, blobs, request) == sent_by(wire, blobs, request)


def test_an_image_whose_blob_is_gone_becomes_words_and_the_call_goes_on(
    wire: Wire,
) -> None:
    blobs = InMemoryBlobStore(MOST_PREPARED_BYTES)
    request = with_parts(kept(blobs), TextPart("What is this?"))
    blobs.by_hash.clear()
    for body in sent_by(wire, blobs, request):
        words = f"{IMAGE_GONE}\n\nWhat is this?"
        content = last_turn(wire, body)["content"]
        expected = words if wire.plain else [{"type": wire.text, "text": words}]
        assert content == expected


def test_a_model_that_cannot_see_is_told_so_in_words(wire: Wire) -> None:
    blobs = InMemoryBlobStore(MOST_PREPARED_BYTES)
    request = with_parts(kept(blobs), TextPart("What is this?"))
    for body in sent_by(wire, blobs, request, sees=False):
        words = f"{IMAGE_NOT_SEEN}\n\nWhat is this?"
        content = last_turn(wire, body)["content"]
        expected = words if wire.plain else [{"type": wire.text, "text": words}]
        assert content == expected


def test_each_image_keeps_its_place_after_its_label(wire: Wire) -> None:
    blobs = InMemoryBlobStore(MOST_PREPARED_BYTES)
    image = kept(blobs)
    labels = [TextPart("[Image 1]"), TextPart("[Image 2]")]
    request = with_parts(labels[0], image, labels[1], image, TextPart("Same?"))
    for body in sent_by(wire, blobs, request):
        said = [{"type": wire.text, "text": part.text} for part in labels]
        last = {"type": wire.text, "text": "Same?"}
        turn = last_turn(wire, body)
        assert turn["content"] == [said[0], wire.image, said[1], wire.image, last]


def test_an_image_sent_after_a_tool_s_result_follows_it(wire: Wire) -> None:
    blobs = InMemoryBlobStore(MOST_PREPARED_BYTES)
    call = Message("assistant", (ToolCallPart("call_1", "look", {}),))
    answer = Message(
        "user",
        (
            ToolResultPart("call_1", "made-up result", is_error=False),
            kept(blobs),
            TextPart("And this?"),
        ),
    )
    request = dataclasses.replace(
        ask(), messages=(*ask().messages, call, answer), max_output=100
    )
    body = sent_by(wire, blobs, request)[0].decode("utf-8")
    assert body.index("made-up result") < body.index(AS_BASE64)
    assert body.index(AS_BASE64) < body.index("And this?")


def with_result(*images: ImagePart | TextPart) -> ModelRequest:
    call = Message("assistant", (ToolCallPart("call_1", "look", {}),))
    result = ToolResultPart("call_1", "A chart.", is_error=False, images=images)
    answer = Message("user", (result, TextPart("And now?")))
    return dataclasses.replace(ask(), messages=(*ask().messages, call, answer))


LABEL, LAST = TextPart("[Image 1]"), TextPart("[A note.]")


def test_claude_gets_a_tool_s_image_inside_its_result() -> None:
    blobs = InMemoryBlobStore(MOST_PREPARED_BYTES)
    wire = WIRES["anthropic"]
    for body in sent_by(wire, blobs, with_result(LABEL, kept(blobs), LAST)):
        result, after = last_turn(wire, body)["content"]
        assert result["tool_use_id"] == "call_1"
        assert result["content"] == [
            {"type": "text", "text": "A chart."},
            {"type": "text", "text": "[Image 1]"},
            wire.image,
            {"type": "text", "text": "[A note.]"},
        ]
        assert after == {"type": "text", "text": "And now?"}


@pytest.mark.parametrize("name", ["openai_chat", "responses"])
def test_the_others_get_it_after_the_results_under_the_same_label(name: str) -> None:
    blobs, wire = InMemoryBlobStore(MOST_PREPARED_BYTES), WIRES[name]
    for body in sent_by(wire, blobs, with_result(LABEL, kept(blobs), LAST)):
        result, after = json.loads(body)[wire.turns][-2:]
        said = result["content" if name == "openai_chat" else "output"]
        assert said == "A chart.\n\n[Image 1]"
        assert after["role"] == "user"
        assert after["content"] == [
            {"type": wire.text, "text": "[Image 1]"},
            wire.image,
            {"type": wire.text, "text": "[A note.]\n\nAnd now?"},
        ]


def test_a_tool_s_image_that_cannot_be_sent_becomes_words_in_its_result(
    wire: Wire,
) -> None:
    blobs = InMemoryBlobStore(MOST_PREPARED_BYTES)
    request = with_result(LABEL, kept(blobs), LAST)
    blind = sent_by(wire, blobs, request, sees=False)
    blobs.by_hash.clear()
    gone = sent_by(wire, blobs, request)
    for bodies, words in ((blind, IMAGE_NOT_SEEN), (gone, IMAGE_GONE)):
        for body in bodies:
            assert AS_BASE64 not in body.decode()
            turn = json.dumps(json.loads(body)[wire.turns][-2:])
            assert turn.index("A chart.") < turn.index("[Image 1]") < turn.index(words)
            assert turn.index(words) < turn.index("And now?")


def test_a_result_with_no_image_goes_as_the_plain_text_it_always_was(
    wire: Wire,
) -> None:
    for body in sent_by(wire, InMemoryBlobStore(MOST_PREPARED_BYTES), with_result()):
        found = json.dumps(json.loads(body)[wire.turns])
        assert '"content": "A chart."' in found or '"output": "A chart."' in found


def test_an_image_sent_twice_is_read_once(wire: Wire) -> None:
    class Counting(InMemoryBlobStore):
        reads = 0

        async def get(self, handle: BlobHandle) -> Any:
            self.reads += 1
            return await super().get(handle)

    blobs = Counting(MOST_PREPARED_BYTES)
    part = kept(blobs)
    sent_by(wire, blobs, with_parts(part, part, TextPart("Same?")))
    assert blobs.reads == wire.calls


def ollama_turn(request: ModelRequest, blobs: BlobStore, sees: bool = True) -> Any:
    """Give the last message the Ollama client sends for a request."""
    server = anthropic.FakeServer(httpx.Response(400, content=b"{}"))
    profile = dataclasses.replace(ollama.PROFILE, images=sees)
    collect(ollama.client_for(server, profile=profile, blobs=blobs), request)
    return json.loads(server.requests[0].content)["messages"][-1]


def test_ollama_takes_the_images_of_a_message_in_order_beside_its_text() -> None:
    blobs = InMemoryBlobStore(MOST_PREPARED_BYTES)
    other = png(50, 60)
    handle = asyncio.run(blobs.put(other, "image/png"))
    assert isinstance(handle, BlobHandle)
    parts = (
        TextPart("[Image 1]"),
        kept(blobs),
        TextPart("[Image 2]"),
        ImagePart(handle, 50, 60),
        TextPart("Same?"),
    )
    assert ollama_turn(with_parts(*parts), blobs) == {
        "role": "user",
        "content": "[Image 1]\n\n[Image 2]\n\nSame?",
        "images": [AS_BASE64, base64.b64encode(other).decode("ascii")],
    }


def test_ollama_tells_a_model_that_cannot_see_so_in_words() -> None:
    blobs = InMemoryBlobStore(MOST_PREPARED_BYTES)
    request = with_parts(kept(blobs), TextPart("What is this?"))
    assert ollama_turn(request, blobs, sees=False) == {
        "role": "user",
        "content": f"{IMAGE_NOT_SEEN}\n\nWhat is this?",
    }
