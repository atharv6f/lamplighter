"""`run.change`: one action's changes path by path, from its undo recipe."""

from lamplighter.app.link import LinkContext
from lamplighter.app.link.run_change import run_change
from lamplighter.ports import BlobHandle, ChangeSet, Entry, Failure, PathChange
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.link.run_record_kit import (
    SHELL,
    WRITE,
    MadeUpPaths,
    record_context,
    saved_record,
)
from tests.link.test_session_reads import run

_KEPT = BlobHandle(sha256="9" * 64, size=1_204, media_type="text/plain")
_THREE_PATHS = ChangeSet(
    changes=(
        PathChange("a.txt", Entry("file", hash="1" * 64, blob=_KEPT), None),
        PathChange("b.txt", None, Entry("file", mode=0o644, hash="2" * 64)),
        PathChange("c", Entry("link", to="a.txt"), Entry("dir", mode=0o755)),
    )
)


def _asked(
    context: LinkContext, effect: int
) -> records.RunChangeReturns | Refusal | Failure:
    return run(run_change(context, records.RunChangeParams(effect=effect)))


def _shown(context: LinkContext, effect: int) -> records.RunChangeReturns:
    found = _asked(context, effect)
    assert isinstance(found, records.RunChangeReturns), found
    return found


def test_each_path_is_given_before_and_after() -> None:
    record = saved_record((WRITE, "run-1"), (SHELL, "run-1"))
    undoer = MadeUpPaths({1: ChangeSet(), 2: _THREE_PATHS})
    found = _shown(record_context(record, undoer), 2)
    assert found.why_not is None
    assert found.paths == (
        records.PathChange(
            path="a.txt",
            before=records.PathState(
                path_kind="file",
                hash="1" * 64,
                body=records.BlobRef(id="9" * 64, bytes=1_204),
            ),
            after=None,
        ),
        records.PathChange(
            path="b.txt",
            before=None,
            after=records.PathState(path_kind="file", hash="2" * 64),
        ),
        records.PathChange(
            path="c",
            before=records.PathState(path_kind="link", to="a.txt"),
            after=records.PathState(path_kind="dir"),
        ),
    )


def test_the_answer_is_read_at_the_log_head() -> None:
    record = saved_record((WRITE, "run-1"))
    found = _shown(record_context(record, MadeUpPaths({1: ChangeSet()})), 1)
    assert found.at_pos == record.events[-1].pos


def test_a_recipe_that_gives_a_reason_shows_why_and_no_path() -> None:
    record = saved_record((WRITE, "run-1"))
    undoer = MadeUpPaths({1: ChangeSet(reason="Made-up reason.")})
    found = _shown(record_context(record, undoer), 1)
    assert found.paths == ()
    assert found.why_not is not None
    assert (found.why_not.text, found.why_not.source) == (
        "Made-up reason.",
        "harness",
    )


def test_no_work_folder_shows_why_and_no_path() -> None:
    found = _shown(record_context(saved_record((WRITE, "run-1"))), 1)
    assert found.paths == ()
    assert found.why_not is not None and "work folder" in found.why_not.text


def test_a_change_set_that_cannot_be_read_fails_the_read() -> None:
    record = saved_record((WRITE, "run-1"))
    failure = Failure("unavailable", "none", "Made-up read failure.", "test")
    assert _asked(record_context(record, MadeUpPaths({1: failure})), 1) == failure


def test_an_action_never_saved_is_no_such() -> None:
    record = saved_record((WRITE, "run-1"))
    found = _asked(record_context(record, MadeUpPaths({})), 2)
    assert isinstance(found, Refusal) and found.reason == "no_such", found
