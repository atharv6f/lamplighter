"""Images on the model on this Mac, through the real loop and tools. Costs no money.

The default test run leaves them out. Start the server, then run them by hand:

    scripts/local_model.sh lamplighter.toml local WEIGHTS
    uv run pytest -m live_local -s tests/live/test_local_images.py

The image program runs behind the real wall, so they need macOS. Each image
is drawn here: a screen of made-up tickets, each with a code. One is read
whole, one is so large that its text can only be read with a closer look,
and one is opened by the model from the work folder.
"""

import asyncio
import dataclasses
import random
import time
from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from lamplighter.adapters import FileBlobStore, SystemClock
from lamplighter.adapters.builtin_tools import BuiltinTools
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import build_models, image_keeper, image_use
from lamplighter.core import NamedModel, TurnEnd, run_turn
from lamplighter.core.event_types import MODEL_RESPONSE, TOOL_RESULT
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import tool_calls
from lamplighter.core.session_images import images_of
from lamplighter.ports import Event, Failure, ImagePart, TextPart, from_stored
from tests.builtin_kit import NO_WEB, settings_for, work_folder
from tests.direct_executor import DirectExecutor
from tests.loop_kit import in_memory
from tests.run_history import MODEL_NAME, SESSION, SPEC, inbound
from tests.tooling_kit import with_tool_folders

pytestmark = pytest.mark.live_local

SETTINGS = Path(__file__).parents[2] / "lamplighter.toml"
# With none of the letters and digits that look alike.
LETTERS = "ACDEFGHJKMNPQRTUVWXY34679"


@dataclass(frozen=True)
class Asked:
    """What one message led to: the answer, the tools called, and the time."""

    answer: str
    called: tuple[str, ...]
    images: tuple[ImagePart, ...]
    seconds: float


def tickets(width: int, height: int, text: int, seed: int) -> tuple[bytes, list[str]]:
    """Draw ten tickets over the whole screen, and give the PNG and their codes."""
    rng = random.Random(seed)
    codes = ["".join(rng.choices(LETTERS, k=6)) for _ in range(10)]
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(text)
    for number, code in enumerate(codes, 1):
        across = rng.randint(0, width * 7 // 10)
        down = (number * 2 - 1) * height // 21
        draw.text((across, down), f"Ticket {number}: {code}", "black", font)
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue(), codes


def asked(tmp_path: Path, text: str, *added: bytes, file: bytes = b"") -> Asked:
    """Send one message with these images, and give what came of it."""
    config = with_tool_folders(load_config(SETTINGS), tmp_path / "store")
    work = tmp_path / "work"
    work.mkdir()
    if file:
        (work / "tickets.png").write_bytes(file)
    return asyncio.run(_asked(config, work.resolve(), text, added))


async def _asked(
    config: Config, work: Path, text: str, added: Sequence[bytes]
) -> Asked:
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
        settings_for(work),
        blobs,
        DirectExecutor(work, clock),
        clock,
        NO_WEB,
        work=work_folder(work),
        copies=None,
        images=image_use(config, blobs),
    )
    models = build_models(config, None, clock)
    try:
        loop = in_memory(models.clients[entry.name], clock, tools)
        keep = image_keeper(config, blobs)
        images = [await keep(data) for data in added]
        kept = tuple(image for image in images if not isinstance(image, Failure))
        assert len(kept) == len(images), images
        message = dataclasses.replace(inbound("m1", text), images=kept)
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
    found = Asked(
        "".join(p.text for p in replies[-1].message.parts if isinstance(p, TextPart)),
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
    print(f"{seconds:.1f} s, called {found.called}, images {sizes}: {found.answer}")
    return found


def test_a_screenshot_in_a_message_is_read(tmp_path: Path) -> None:
    image, codes = tickets(1288, 812, 18, 1)
    found = asked(tmp_path, "What is the code of ticket 4?", image)
    assert codes[3] in found.answer


def test_small_text_in_a_large_image_is_read_with_a_closer_look(
    tmp_path: Path,
) -> None:
    # Half as large once the image is shrunk, too small to read there.
    image, codes = tickets(5152, 2896, 15, 2)
    found = asked(tmp_path, "What is the code of ticket 7?", image)
    assert "zoom_image" in found.called
    assert codes[6] in found.answer


def test_an_image_in_the_work_folder_is_opened_and_read(tmp_path: Path) -> None:
    image, codes = tickets(1288, 812, 18, 3)
    ask = "Open tickets.png and tell me the code of ticket 2."
    found = asked(tmp_path, ask, file=image)
    assert "read_file" in found.called and found.images
    assert codes[1] in found.answer
