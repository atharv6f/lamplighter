"""The coding's wire: the service's copies as they are now, or the reader's own."""

import asyncio
import dataclasses
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from lamplighter.adapters.git_workspace import GitWorkspace
from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.app.config import Config, load_config
from lamplighter.app.link import WireSources
from lamplighter.app.link.wire_coding import wire_coding
from lamplighter.app.service import RunningService
from lamplighter.core import NO_CODE_SETTINGS, Held, NoCoding
from tests.fake_clock import FakeClock
from tests.test_coding_build import SETTINGS, coded
from tests.workspace_kit import CODE_RULES, REPOS


def sources(config: Config, service: object = None) -> WireSources:
    # Only the settings, the clock and the service are read by this wire.
    return WireSources(
        config=config,
        settings_file=SETTINGS,
        folder=Path("unused"),
        clock=FakeClock(),
        code_revision="made-up-revision",
        stores=cast(Any, None),
        configs=cast(Any, None),
        rollout=cast(Any, None),
        service=cast(RunningService | None, service),
    )


def test_the_reader_with_coding_sessions_off_has_no_copy() -> None:
    parts = wire_coding(sources(load_config(SETTINGS)))

    assert parts.copies() is None
    assert parts.holders() is None
    assert parts.settings() is None


def test_the_reader_reads_the_copies_the_settings_name_and_never_a_holder(
    tmp_path: Path,
) -> None:
    parts = wire_coding(sources(coded(tmp_path, "2.53.0")))

    copies = parts.copies()
    assert copies is not None and parts.copies() is copies
    assert isinstance(copies.workspace, GitWorkspace)
    assert copies.runner_files("shop") == ("conftest.py",)
    # The made-up repository names no remote and no GitHub name.
    assert (copies.default_branches, copies.github) == ({"shop": "main"}, {})
    assert asyncio.run(copies.workspace.workspaces()) == ()
    assert parts.holders() is None
    settings = parts.settings()
    assert settings is not None
    assert [repo.name for repo in settings.repos] == ["shop"]


def test_the_service_s_copies_are_its_coding_as_it_is_now(tmp_path: Path) -> None:
    workspace = InMemoryWorkspace(tmp_path, REPOS, {"shop": CODE_RULES})
    held = {"w" + "1" * 16: "a" * 64}
    now: list[object] = [NoCoding(NO_CODE_SETTINGS)]
    service = SimpleNamespace(coding=lambda: now[0], holders=lambda: held)
    parts = wire_coding(sources(load_config(SETTINGS), service))

    assert parts.copies() is None
    assert parts.settings() is None
    review = SimpleNamespace(github={"shop": "made-up/shop"})
    started = coded(tmp_path / "settings", "2.53.0").code
    assert started is not None
    code = Held(started)
    now[0] = SimpleNamespace(
        code=code,
        workspace=workspace,
        rules={"shop": CODE_RULES},
        default_branches={"shop": "trunk"},
        review=review,
    )
    copies = parts.copies()
    assert copies is not None and copies.workspace is workspace
    assert copies.runner_files("shop") == CODE_RULES.runner_files
    assert (copies.default_branches, copies.github) == (
        {"shop": "trunk"},
        {"shop": "made-up/shop"},
    )
    assert parts.holders() is held
    # The settings as held now: a repository saved since shows at once.
    saved = dataclasses.replace(started, repos=())
    code.put(saved)
    assert parts.settings() is saved
