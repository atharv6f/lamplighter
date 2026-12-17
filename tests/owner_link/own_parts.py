"""Each built capability's own parts on the tests' link, one line each.

A capability whose handlers read parts of their own adds a line here that
builds them on the test link's stores in memory, so the laws that call
every built handler, in safe mode too, find them.
"""

from collections.abc import Callable
from pathlib import Path
from zoneinfo import ZoneInfo

from lamplighter.app.link import JobsParts, OwnParts
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.link_coding import LinkCoding
from lamplighter.app.link.quiet_lanes import QuietLanes
from lamplighter.app.link.run_attention import IdleFolds
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.app.link.session_shelf import SessionShelf
from lamplighter.app.link.shown_plans import ShownPlans
from lamplighter.app.link.undo_parts import UndoParts
from lamplighter.app.link.wire_repos import RepoParts
from lamplighter.core import NO_JOBS
from lamplighter.core.day_tally import DailyCaps
from tests.loop_kit import Loop
from tests.owner_link.no_folders import folder_parts
from tests.run_history import MAX_RECORD_BYTES


def _chat_parts(loop: Loop) -> ChatParts:
    # No lane runs on the tests' link, so there is none to wake.
    caps = DailyCaps(loop.log, loop.clock, 5.0, 10, lambda: ZoneInfo("UTC"))
    return ChatParts(
        wake_lanes=lambda: None,
        ask_stop=lambda session_id: None,
        day=caps,
        max_record_bytes=MAX_RECORD_BYTES,
    )


def repo_parts(loop: Loop) -> RepoParts:
    """Give the repositories' parts on a settings file that is not there.

    Nothing is held, as in a service with coding sessions off: a look
    reads no file, and a save or a removal is refused. The tests in
    `tests/link/test_repos.py` write real files.
    """
    del loop
    return RepoParts(Path("/made-up/settings.toml"), None)


TEST_WIRES: tuple[Callable[[Loop], object], ...] = (
    _chat_parts,
    lambda loop: SessionShelf(),
    folder_parts,
    # No work folder on the tests' link, so no path of a change is known.
    lambda loop: RunRecordParts(
        effects=loop.ledger, blobs=loop.blobs, undoer=None, summarized_by=frozenset()
    ),
    lambda loop: IdleFolds(),
    # No lane runs on the tests' link, so work runs at once.
    lambda loop: QuietLanes(workers=lambda: None, working=tuple, clock=loop.clock),
    # No work folder either, so no undo can be worked out.
    lambda loop: UndoParts(
        service=lambda: None, own=None, shown=ShownPlans(loop.clock)
    ),
    # No coding sessions on the tests' link, so no copy.
    lambda loop: LinkCoding(
        copies=lambda: None, holders=lambda: None, settings=lambda: None
    ),
    repo_parts,
    # No jobs file, and a store folder with no checks in it.
    lambda loop: JobsParts(
        ledger=loop.jobs, reading=lambda: NO_JOBS, folder=Path("made-up-store")
    ),
)


def own_parts_on(loop: Loop) -> OwnParts:
    """Give every capability's parts, built on `loop`'s stores."""
    return OwnParts(wire(loop) for wire in TEST_WIRES)
