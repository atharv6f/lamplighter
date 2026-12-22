"""One handle on the work folder, shared by the tools of every config."""

import asyncio
import dataclasses
import errno
from pathlib import Path

import pytest

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.builtin_tools import BuiltinTools
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.app.config import load_config
from lamplighter.app.main import service_parts
from lamplighter.app.model_keys import held_keys
from lamplighter.app.shared_work_folder import SharedWorkFolder
from tests.builtin_kit import NO_WEB, settings_for, work_folder
from tests.closed_at_end import close_at_end
from tests.direct_executor import DirectExecutor
from tests.fake_clock import FakeClock
from tests.no_reader import no_reader
from tests.open_handles import handles_on
from tests.redaction_kit import NO_SECRETS
from tests.service_kit import SETTINGS, place_of
from tests.test_chat_connectors import closed
from tests.tooling_kit import with_tool_folders


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder.resolve()


def test_the_handle_is_opened_at_the_first_ask_and_given_to_each_after(
    work: Path,
) -> None:
    shared = SharedWorkFolder(str(work))
    close_at_end(shared.close)
    assert handles_on(work) == 0
    first = shared.opened()
    assert shared.opened() is first
    assert handles_on(work) == 1


def test_a_close_closes_the_handle_and_no_handle_is_opened_after(work: Path) -> None:
    shared = SharedWorkFolder(str(work))
    shared.opened()
    shared.close()
    assert handles_on(work) == 0
    with pytest.raises(OSError) as raised:
        shared.opened()
    assert raised.value.errno == errno.EBADF
    assert handles_on(work) == 0
    # A second close does nothing, as each config's tools close it at the end.
    shared.close()


def test_a_close_before_any_ask_opens_nothing(work: Path) -> None:
    shared = SharedWorkFolder(str(work))
    shared.close()
    with pytest.raises(OSError):
        shared.opened()
    assert handles_on(work) == 0


def test_the_tools_refuse_a_handle_on_another_folder(
    work: Path, tmp_path: Path
) -> None:
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(ValueError, match="not on"):
        BuiltinTools(
            settings_for(work),
            InMemoryBlobStore(1_000),
            DirectExecutor(work, FakeClock()),
            FakeClock(),
            NO_WEB,
            work=work_folder(other.resolve()),
            copies=None,
        )


def test_the_service_holds_one_handle_on_the_work_folder_for_every_config(
    tmp_path: Path,
) -> None:
    config = with_tool_folders(load_config(SETTINGS), tmp_path / "store")
    Path(config.tools.work_dir).mkdir(parents=True)
    # A second config that behaves otherwise, in the same place, as a
    # promotion or a candidate on trial would be.
    later = dataclasses.replace(
        config, run=dataclasses.replace(config.run, model_max_output=1_000)
    )
    built = service_parts(
        config,
        place_of(config),
        held_keys(),
        FakeSecrets({}),
        None,
        None,
        NO_SECRETS,
        FakeClock(),
        no_reader,
    )
    blobs = InMemoryBlobStore(10)
    toolings = [
        built.tooling(config, blobs),
        built.private_tooling(config, blobs),
        built.tooling(later, blobs),
        built.private_tooling(later, blobs),
    ]
    work = Path(config.tools.work_dir)
    assert handles_on(work) == 1
    # The service closes every config's tools as it stops.
    for each in toolings:
        each.close()
    assert handles_on(work) == 0
    asyncio.run(closed(toolings[0]))
