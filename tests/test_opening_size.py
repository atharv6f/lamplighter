"""How much a model on this Mac reads before the first word of a new chat's answer."""

from dataclasses import replace
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.adapters.builtin_tools import closed_web
from lamplighter.adapters.openai_chat.parts import render_request
from lamplighter.app.chat import Tooling
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import builtin_tooling
from lamplighter.app.model_set import ModelSet
from lamplighter.app.shared_work_folder import SharedWorkFolder
from lamplighter.app.tool_folders import make_tool_folders
from lamplighter.ports import BlobStore, ModelRequest
from tests.model_by_request import ModelByRequest, model_set
from tests.own_pages.kit import Talk, play_served
from tests.service_kit import SETTINGS, answers, in_use, served
from tests.tooling_kit import with_tool_folders

# Qwen4 on a Mac reads about a thousand of these letters in a third of a second, and
# you wait for it. Text that goes past this needs other text taken out, or a reason.
MOST_LETTERS = 50_000


def test_a_new_chat_opens_with_no_more_text_than_was_agreed(short_tmp: Path) -> None:
    opening = _opening_of_a_new_chat(short_tmp)
    assert {"make_artifact", "propose_job", "set_up_check", "shell"} <= {
        tool.name for tool in opening.tools
    }
    sent = render_request("made-up-local", opening, {}).decode("utf-8")
    assert len(sent) <= MOST_LETTERS


def _opening_of_a_new_chat(folder: Path) -> ModelRequest:
    # The service with the app's own settings and tools, and a made-up model.
    made = served(folder, paired=False)
    config = with_tool_folders(load_config(SETTINGS), folder / "store")
    assert make_tool_folders(config.tools) is None
    model = ModelByRequest(answers)

    def tooling(each: Config, blobs: BlobStore) -> Tooling:
        work = SharedWorkFolder(each.tools.work_dir)
        return builtin_tooling(each, SystemClock(), closed_web(), work)(blobs)

    def models(each: Config) -> ModelSet:
        return model_set(each, model)

    parts = replace(
        made.parts,
        models=models,
        tooling=tooling,
        rollout=in_use(config),
    )

    async def scene(you: Talk) -> None:
        await you.start("What is 17 times 3?")

    made = replace(made, config=config, parts=parts)
    play_served(made, scene, settings=SETTINGS.read_text("utf-8"))
    return model.requests[0]
