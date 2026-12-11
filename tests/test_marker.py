"""A full chat with a made-up key leaves no form of it in a store, span, request or log.

The key is a marker. You type it, a file the agent reads holds it, a
command prints it and its base64, the agent writes it to a file, and the
model's reply holds it and its base64. The chat crosses every store: the
inbox, the event log, the effect ledger and the blob store, which keeps
the long output in full and refuses the undo copy of a file that holds
the key.
"""

import base64
import io
import logging
import random
import string
from collections.abc import Callable
from pathlib import Path

import pytest

from lamplighter.adapters import FakeExecutor, ScriptedReply, SystemClock
from lamplighter.adapters.builtin_tools import (
    BuiltinTools,
    FolderCopies,
    ToolSettings,
    closed_web,
    open_work_folder,
)
from lamplighter.adapters.in_memory import InMemoryTraceCursor, InMemoryTraceSink
from lamplighter.adapters.redacting import Redaction
from lamplighter.app.chat import Tooling, chat
from lamplighter.app.main import chat_parts, guarded
from lamplighter.ports import (
    BlobStore,
    Command,
    ExecResult,
    ModelRequest,
    Secret,
    TextPart,
    ToolCallPart,
    canonical_json,
    to_plain,
)
from tests.model_by_request import ModelByRequest, assistant_turns, model_set
from tests.no_reader import no_reader
from tests.service_kit import place_of
from tests.terminal_kit import Screen, typed
from tests.test_chat_command import REVISION, USAGE, config_in, log_of
from tests.turn_parts_kit import make_active, same_models, same_tooling

_RNG = random.Random(9)
MARKER = "made-up-marker-key-" + "".join(
    _RNG.choice(string.ascii_letters + string.digits + "-_") for _ in range(90)
)
ENCODED = base64.b64encode(f"key={MARKER}".encode()).decode()
PLACEHOLDER = "<secret anthropic>"


def forms() -> Redaction:
    return Redaction((Secret("anthropic", MARKER),), lambda store, name: None)


def calls(*parts: ToolCallPart) -> ScriptedReply:
    return ScriptedReply(parts, "tool_calls", USAGE)


def played(request: ModelRequest) -> ScriptedReply:
    match assistant_turns(request):
        case 0:
            return calls(ToolCallPart("c1", "read_file", {"path": "notes.md"}))
        case 1:
            # Longer than a result may be, so the whole output is kept as a blob.
            line = {"command": "cat big.txt"}
            return calls(ToolCallPart("c2", "read_only_shell", line))
        case 2:
            # The file holds the key, so its undo copy is refused.
            change = {"path": "notes.md", "content": "Short notes."}
            return calls(ToolCallPart("c3", "write_file", change))
        case 3:
            change = {"path": "kept.md", "content": f"The key is {MARKER}."}
            return calls(ToolCallPart("c4", "write_file", change))
        case _:
            said = f"Done. The key is {MARKER}, or {ENCODED}."
            return ScriptedReply((TextPart(said),), "end", USAGE)


def printed(command: Command) -> ExecResult:
    del command
    filler = ("Made-up notes, " * 8 + "\n") * 400
    output = f"key: {MARKER}\nencoded: {ENCODED}\n{filler}".encode()
    return ExecResult(0, None, output, False, False, False)


def built_in(settings: ToolSettings) -> Callable[[BlobStore], Tooling]:
    def build(blobs: BlobStore) -> Tooling:
        executor = FakeExecutor(Path(settings.work_dir), printed)
        # A log line from a child logger, as a library would write one.
        logging.getLogger("made_up.tools").warning("the key is %s", MARKER)
        folder = open_work_folder(settings.work_dir)
        copies = FolderCopies(folder, blobs)
        tools = BuiltinTools(
            settings,
            blobs,
            executor,
            SystemClock(),
            closed_web(),
            (),
            work=folder,
            copies=copies,
        )
        return Tooling(tools, executor, close=folder.close)

    return build


def test_a_full_chat_leaves_no_form_of_the_key_anywhere(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = config_in(tmp_path)
    work = Path(config.tools.work_dir)
    work.mkdir(parents=True)
    (work / "notes.md").write_text(f"Old notes with {MARKER}.\n")
    model = ModelByRequest(played)
    sink = InMemoryTraceSink()
    screen = Screen()
    errors = io.StringIO()
    keyboard = typed(f"Keep this key: {MARKER}\n".encode())
    try:
        make_active(config)
        parts = chat_parts(
            config,
            place_of(config),
            same_models(model_set(config, model)),
            same_tooling(built_in(config.tools)),
            same_tooling(built_in(config.tools)),
            sink,
            InMemoryTraceCursor(),
            keyboard.reader,
            screen,
            errors,
            REVISION,
            no_reader,
            guarded(Secret("anthropic", MARKER)),
        )
        code = chat(config, None, parts)
    finally:
        keyboard.done()
    assert code == 0
    said = capsys.readouterr()
    scan = forms()

    store = tmp_path / "store"
    files = [p for p in store.rglob("*") if p.is_file()]
    assert any(p.parent.name == "blobs" for p in files), "the long output made no blob"
    for path in files:
        assert not scan.has_hit(path.read_bytes()), path
    assert sink.held
    for span in sink.held:
        assert not scan.has_hit(canonical_json(to_plain(span)).encode()), span.name
    assert len(model.requests) == 5
    for request in model.requests:
        assert not scan.has_hit(canonical_json(to_plain(request)).encode())
    assert not scan.has_hit((said.out + said.err).encode())
    assert not scan.has_hit((screen.getvalue() + errors.getvalue()).encode())
    # The log line was written, scrubbed, and the hits were said.
    assert f"the key is {PLACEHOLDER}" in said.err
    assert "[A secret's value (anthropic) reached the inbox" in said.err
    # A call's arguments are read back from the log, so the file holds the
    # placeholder; the file whose undo copy was refused is unchanged.
    assert (work / "kept.md").read_text() == f"The key is {PLACEHOLDER}."
    assert (work / "notes.md").read_text() == f"Old notes with {MARKER}.\n"
    assert PLACEHOLDER in screen.getvalue()
    texts = [str(e.payload.get("text")) for e in log_of(tmp_path)]
    assert any("so no undo copy is kept" in text for text in texts)
    assert any("full_output" in e.payload for e in log_of(tmp_path))
