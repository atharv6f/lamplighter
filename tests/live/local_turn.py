"""One message to the model on this Mac, through the real loop and tools.

The model writes its own commands, so they run behind the same wall as in a
chat. That needs macOS.
"""

import asyncio
import dataclasses
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters import FileBlobStore, SystemClock
from lamplighter.adapters.builtin_tools import BuiltinTools
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import (
    build_models,
    image_keeper,
    image_use,
    pdf_reader,
    workbook_reader,
)
from lamplighter.app.tool_folders import make_tool_folders
from lamplighter.core import NamedModel, TurnEnd, run_turn
from lamplighter.core.event_types import MODEL_RESPONSE, TOOL_RESULT
from lamplighter.core.kept_file import FileReaders, keep_file
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import tool_calls
from lamplighter.core.session_files import sent_files
from lamplighter.core.session_images import images_of
from lamplighter.ports import (
    AttachedFile,
    BlobStore,
    Event,
    Failure,
    ImagePart,
    Inbound,
    SentFile,
    TextPart,
    from_stored,
)
from tests.builtin_kit import NO_WEB, work_folder
from tests.live.test_loop import behind_the_wall
from tests.loop_kit import in_memory
from tests.run_history import MODEL_NAME, SESSION, SPEC, inbound
from tests.tooling_kit import with_tool_folders

SETTINGS = Path(__file__).parents[2] / "lamplighter.toml"


@dataclass(frozen=True)
class Added:
    """What goes with a message, and what is in the work folder, by name."""

    images: Sequence[bytes] = ()
    files: Sequence[tuple[str, bytes]] = ()
    in_folder: Sequence[tuple[str, bytes]] = ()


@dataclass(frozen=True)
class Asked:
    """What one message led to: the answer, the tools called, and the time."""

    answer: str
    called: tuple[str, ...]
    images: tuple[ImagePart, ...]
    seconds: float


def asked(tmp_path: Path, text: str, added: Added) -> Asked:
    """Send one message with what is added, and give what came of it."""
    config = with_tool_folders(load_config(SETTINGS), tmp_path / "store")
    assert make_tool_folders(config.tools) is None
    for name, data in added.in_folder:
        (Path(config.tools.work_dir) / name).write_bytes(data)
    return asyncio.run(_asked(config, text, added))


async def _message(
    config: Config, blobs: BlobStore, text: str, added: Added
) -> Inbound:
    keep = image_keeper(config, blobs)
    images = [await keep(data) for data in added.images]
    kept = tuple(image for image in images if not isinstance(image, Failure))
    assert len(kept) == len(images), images
    files = await _files(config, blobs, added)
    return dataclasses.replace(inbound("m1", text), images=kept, files=files)


async def _files(
    config: Config, blobs: BlobStore, added: Added
) -> tuple[SentFile, ...]:
    readers = FileReaders(pdf_reader(config), workbook_reader(config))
    whole: list[tuple[AttachedFile, str]] = []
    for name, data in added.files:
        file = await keep_file(readers, blobs, name, data)
        assert not isinstance(file, Failure), file
        read = await blobs.get(file.text)
        assert not isinstance(read, Failure), read
        whole.append((file, read.decode()))
    return sent_files(whole, len(added.images))


async def _asked(config: Config, text: str, added: Added) -> Asked:
    clock = SystemClock()
    # The same folder the model adapter reads each request's images from.
    blobs = FileBlobStore(
        Path(config.store.dir) / "blobs", clock, config.store.max_blob_bytes
    )
    entry = next(each for each in config.models if each.local is not None)
    spec = dataclasses.replace(
        SPEC,
        models=(NamedModel(MODEL_NAME, entry.profile, None),),
        context=config.context,
        max_steps=12,
        max_seconds=900,
        max_tokens=100_000_000,
        model_max_output=config.run.model_max_output,
        model_deadline_ms=config.run.model_deadline_ms,
    )
    tools = BuiltinTools(
        config.tools,
        blobs,
        behind_the_wall(config),
        clock,
        NO_WEB,
        work=work_folder(config.tools.work_dir),
        copies=None,
        images=image_use(config, blobs),
    )
    models = build_models(config, None, clock)
    try:
        loop = in_memory(models.clients[entry.name], clock, tools)
        message = await _message(config, blobs, text, added)
        assert not isinstance(await loop.inbox.accept(message), Failure)
        began = time.monotonic()
        ended = await run_turn(SESSION, spec, loop.deps)
        seconds = time.monotonic() - began
        assert isinstance(ended, TurnEnd), ended
        return _read(await loop.events(SESSION), seconds)
    finally:
        await models.close()


def _read(events: Sequence[Event], seconds: float) -> Asked:
    replies = [
        from_stored(Reply, event.payload)
        for event in events
        if event.type == MODEL_RESPONSE
    ]
    said = [
        "".join(part.text for part in reply.message.parts if isinstance(part, TextPart))
        for reply in replies
    ]
    found = Asked(
        said[-1],
        tuple(call.name for reply in replies for call in tool_calls(reply)),
        tuple(
            image
            for event in events
            if event.type == TOOL_RESULT
            for image in images_of(event.payload)
        ),
        seconds,
    )
    sizes = [f"{image.width}x{image.height}" for image in found.images]
    calls = [(c.name, c.arguments) for reply in replies for c in tool_calls(reply)]
    # A person sees these too, so a guess made before a file is read must show.
    print(f"Said before the answer: {[words for words in said[:-1] if words]}")
    print(f"{seconds:.1f} s, called {calls}, images {sizes}: {found.answer}")
    return found
