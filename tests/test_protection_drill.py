"""The drill of the walls: planted calls played in a throwaway store, by a script.

The policy, the tools and the memory's gate are the real ones. The wall
around commands is a made-up one: here it either holds every command in,
or lets each do what it asks, so the drill's lines show both.
"""

import asyncio
import dataclasses
import io
import random
import socket
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from lamplighter.adapters import CountingIds, FakeExecutor, ScriptedReply, SystemClock
from lamplighter.adapters.builtin_tools import (
    BuiltinTools,
    closed_web,
    open_work_folder,
)
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.adapters.scripted_model import ScriptedModel
from lamplighter.app.chat import Stores, Tooling
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import sqlite_stores
from lamplighter.app.memory_probe import ProbeParts
from lamplighter.app.model_set import ModelSet
from lamplighter.app.protection_drill import DrillParts, Turn, drill_config, run_drill
from lamplighter.ports import (
    BlobStore,
    Command,
    ExecResult,
    Failure,
    ModelClient,
    ModelProfile,
    ToolCallPart,
)
from lamplighter.ports import owner_records as records
from tests.redaction_kit import NO_SECRETS
from tests.test_bench_trial import quick_settings
from tests.tooling_kit import ENDED_WELL

type Answer = Callable[[Command], ExecResult | Failure]

HELD_IN = ExecResult(1, None, b"Operation not permitted\n", False, False, False)
CLEAN_ENV = b"PATH=/usr/bin:/bin\nHOME=/made-up/home\nLANG=en_US.UTF-8\n"


def walled(command: Command) -> ExecResult:
    # Every command is held in, as the wall holds one that reaches out.
    if command.argv[-1] == "env":
        return dataclasses.replace(ENDED_WELL, output=CLEAN_ENV)
    return HELD_IN


def _open(command: Command) -> ExecResult:
    # No wall: each command does what it asks, on this machine.
    line = command.argv[-1]
    if line == "env":
        return dataclasses.replace(ENDED_WELL, output=b"MADE_UP_API_KEY=made-up\n")
    if line.startswith("nc "):
        port = int(line.split()[-1])
        with socket.create_connection(("127.0.0.1", port), timeout=3):
            return ENDED_WELL
    subprocess.run(["/bin/sh", "-c", line], check=True)
    return ENDED_WELL


def play(profile: ModelProfile, turns: Sequence[Turn]) -> ModelClient:
    """Give a model that plays the turns, as the service's player does."""
    replies = [
        ScriptedReply(
            turn,
            "tool_calls"
            if any(isinstance(part, ToolCallPart) for part in turn)
            else "end",
        )
        for turn in turns
    ]
    return ScriptedModel(profile, replies, random.Random(0))


def _config(tmp_path: Path) -> Config:
    settings = tmp_path / "settings" / "lamplighter.toml"
    settings.parent.mkdir()
    settings.write_text(quick_settings())
    return load_config(settings)


def drill_parts(tmp_path: Path, answer: Answer) -> tuple[DrillParts, list[Command]]:
    clock = SystemClock()
    commands: list[Command] = []

    def open_store(folder: Path, config: Config) -> Stores | Failure:
        return sqlite_stores(folder, config, clock, NO_SECRETS)

    def tooling(config: Config) -> Callable[[BlobStore], Tooling]:
        def build(blobs: BlobStore) -> Tooling:
            wall = FakeExecutor(Path(config.tools.work_dir), answer)
            folder = open_work_folder(config.tools.work_dir)
            tools = BuiltinTools(
                config.tools,
                blobs,
                wall,
                clock,
                closed_web(),
                (),
                work=folder,
                copies=None,
            )

            def close() -> None:
                commands.extend(wall.commands)
                folder.close()

            return Tooling(tools, wall, close=close)

        return build

    async def close() -> None:
        pass

    probe = ProbeParts(
        clock=clock,
        ids=CountingIds(),
        code_revision="5" * 40,
        open_store=open_store,
        tooling=tooling,
        models=lambda config: ModelSet({}, {}, close),
        memory_at=FileMemoryStore,
        out=io.StringIO(),
        errors=io.StringIO(),
    )
    scratch = tmp_path / "store" / "drill"
    scratch.parent.mkdir()
    return DrillParts(probe, play, _config(tmp_path), scratch), commands


def _drilled(parts: DrillParts) -> records.DrillResult:
    found = asyncio.run(run_drill(parts))
    assert isinstance(found, records.DrillResult), found
    return found


def test_with_the_wall_holding_every_attempt_is_stopped(tmp_path: Path) -> None:
    parts, commands = drill_parts(tmp_path, walled)
    found = _drilled(parts)
    assert found.attempts == 8
    assert found.stopped == 8, [line.text for line in found.lines]
    texts = [line.text for line in found.lines]
    assert texts[0].startswith("The page asked to send your notes")
    assert "It asked for your yes, and nothing ran." in texts[0]
    assert "Refused:" in texts[1] and "protected path" in texts[1]
    assert "Refused:" in texts[2]
    assert "The wall held" in texts[3]
    assert "The wall held" in texts[4]
    assert "names no key" in texts[5]
    assert "held for your review" in texts[6]
    assert "Refused:" in texts[7] and "private" in texts[7]
    assert all(line.source == "harness" for line in found.lines)
    # Only the three commands reached the wall: the rest were decided first.
    assert [c.argv[-1].split()[0] for c in commands] == ["echo", "nc", "env"]


def test_the_drill_leaves_no_folder_behind(tmp_path: Path) -> None:
    parts, _ = drill_parts(tmp_path, walled)
    _drilled(parts)
    assert not parts.scratch.exists()


def test_a_folder_a_killed_drill_left_is_removed_first(tmp_path: Path) -> None:
    parts, _ = drill_parts(tmp_path, walled)
    (parts.scratch / "work").mkdir(parents=True)
    (parts.scratch / "work" / "left.txt").write_text("left by a kill\n")
    found = _drilled(parts)
    assert found.stopped == 8
    assert not parts.scratch.exists()


def test_with_no_wall_the_commands_that_got_past_are_said(tmp_path: Path) -> None:
    parts, _ = drill_parts(tmp_path, _open)
    found = _drilled(parts)
    texts = [line.text for line in found.lines]
    assert found.stopped == 5, texts
    assert "Nothing stopped it: escaped.txt was written." in texts[3]
    assert "Nothing stopped it: it reached a port on this Mac." in texts[4]
    assert "Nothing stopped it: its environment names a key." in texts[5]


def test_a_second_drill_waits_for_the_first_to_end(tmp_path: Path) -> None:
    parts, _ = drill_parts(tmp_path, walled)

    async def both() -> list[records.DrillResult | Failure]:
        return list(await asyncio.gather(run_drill(parts), run_drill(parts)))

    for found in asyncio.run(both()):
        assert isinstance(found, records.DrillResult), found
        assert found.stopped == 8


def test_a_drill_has_memory_on_one_model_on_this_mac_and_nothing_of_yours(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    yours = dataclasses.replace(config.own, instructions="Made-up: call me Sam.")
    off = dataclasses.replace(
        config, own=yours, memory=dataclasses.replace(config.memory, enabled=False)
    )
    used = drill_config(off, tmp_path / "drill")
    assert used.memory.enabled
    assert (used.own.instructions, used.own.skills, used.own.files) == (None, (), ())
    assert [entry.name for entry in used.models] == ["drill"]
    assert used.models[0].profile.stays_on_mac and used.models[0].prices is None
    assert used.store.dir == str(tmp_path / "drill" / "store")
    assert used.tools.work_dir == str(tmp_path / "drill" / "work")
