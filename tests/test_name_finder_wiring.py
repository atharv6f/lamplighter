"""The chat and the service both look for names in what they would send."""

import asyncio
import dataclasses
from pathlib import Path

from lamplighter.adapters import FakeNameFinder, FakeWebSearch, ScriptedReply
from lamplighter.adapters.builtin_tools import closed_web
from lamplighter.app.chat import Tooling
from lamplighter.app.config import Config
from lamplighter.app.main import builtin_tooling
from lamplighter.app.shared_work_folder import SharedWorkFolder
from lamplighter.ports import BlobStore, ModelRequest, TextPart, ToolCallPart
from tests.model_by_request import assistant_turns
from tests.service_kit import served
from tests.terminal_kit import typed
from tests.test_chat_command import chat_with, config_in
from tests.test_service_start import answered_then_stopped
from tests.waiting_clock import WaitingClock

READ = ToolCallPart("r1", "read_file", {"path": "note.md"})
SEARCH = ToolCallPart("s1", "web_search", {"query": "who is grant hollis"})


def _reads_then_searches(request: ModelRequest) -> ScriptedReply:
    done = assistant_turns(request)
    if done < 2:
        return ScriptedReply(((READ, SEARCH)[done],), "tool_calls")
    return ScriptedReply((TextPart("Answer 1."),), "end")


class _RealTools:
    """The built-in tools of each config, with a note to read and an empty web."""

    def __init__(self, work_dir: str) -> None:
        folder = Path(work_dir)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        (folder / "note.md").write_text("Lunch with Grant Hollis.")
        self.search = FakeWebSearch()
        self._web = dataclasses.replace(closed_web(), search=self.search)
        self._shared = SharedWorkFolder(work_dir)

    def __call__(self, config: Config, blobs: BlobStore) -> Tooling:
        build = builtin_tooling(config, WaitingClock(), self._web, self._shared)
        return build(blobs)


def test_the_chat_looks_for_names(tmp_path: Path) -> None:
    config = config_in(tmp_path)
    finder, tools = FakeNameFinder(), _RealTools(config.tools.work_dir)
    code, _, _ = chat_with(
        tmp_path,
        typed(b"Hello.\n"),
        choose=_reads_then_searches,
        config=config,
        changed=lambda parts: dataclasses.replace(
            parts, tooling=tools, name_finder=finder
        ),
    )
    assert code == 0
    assert finder.read == ["Grant Hollis"]


def test_the_service_looks_for_names(short_tmp: Path) -> None:
    made = served(short_tmp, _reads_then_searches)
    finder, tools = FakeNameFinder(), _RealTools(made.config.tools.work_dir)
    parts = dataclasses.replace(made.parts, tooling=tools, name_finder=finder)
    made = dataclasses.replace(made, parts=parts)
    assert asyncio.run(answered_then_stopped(made)) == 0
    assert finder.read == ["Grant Hollis"]
