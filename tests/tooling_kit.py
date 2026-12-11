"""Settings and tools for a chat in a test, with folders of its own and no wall."""

import dataclasses
from collections.abc import Callable
from pathlib import Path

from lamplighter.adapters import FakeExecutor
from lamplighter.adapters.builtin_tools import BuiltinUndoer, open_work_folder
from lamplighter.app.chat import Connectors, Tooling
from lamplighter.app.config import Config
from lamplighter.ports import BlobStore, Command, ExecResult, Failure, ToolProvider

ENDED_WELL = ExecResult(0, None, b"", False, False, False)

type Answer = Callable[[Command], ExecResult | Failure]


def with_tool_folders(config: Config, store: Path) -> Config:
    """The config with the store in `store`, and the tools' folders beside it.

    Your own folder is moved beside it too, so no test reads your real
    connectors.
    """
    tools = dataclasses.replace(
        config.tools,
        work_dir=str(store.parent / f"{store.name}-work"),
        scratch_dir=str(store.parent / f"{store.name}-scratch"),
    )
    return dataclasses.replace(
        config,
        store=dataclasses.replace(config.store, dir=str(store)),
        tools=tools,
        context=dataclasses.replace(
            config.context, own_dir=str(store.parent / f"{store.name}-own")
        ),
    )


def tooling_for(
    config: Config,
    tools: ToolProvider,
    answer: Answer = lambda command: ENDED_WELL,
) -> Callable[[BlobStore], Tooling]:
    """Give `tools`, and a fake executor on the work folder that uses `answer`."""

    def build(blobs: BlobStore) -> Tooling:
        return Tooling(tools, FakeExecutor(Path(config.tools.work_dir), answer))

    return build


def undoing_tooling_for(
    config: Config,
    tools: ToolProvider,
    answer: Answer = lambda command: ENDED_WELL,
) -> Callable[[BlobStore], Tooling]:
    """Give the tools of `tooling_for`, and the built-in undoer on the work folder.

    It is for a chat or a service, which make the work folder before they
    build their tools, as the undoer opens it then. Closing the tools closes
    the undoer's handle on the folder.
    """
    given = tooling_for(config, tools, answer)

    def build(blobs: BlobStore) -> Tooling:
        folder = open_work_folder(config.tools.work_dir)
        undoer = BuiltinUndoer(folder, blobs)
        return dataclasses.replace(given(blobs), undoer=undoer, close=folder.close)

    return build


def with_connectors(
    build: Callable[[Config, BlobStore], Tooling], connectors: Connectors
) -> Callable[[Config, BlobStore], Tooling]:
    """Give the tools of `build`, holding `connectors` in place of their own."""

    def built(config: Config, blobs: BlobStore) -> Tooling:
        return dataclasses.replace(build(config, blobs), connectors=connectors)

    return built
