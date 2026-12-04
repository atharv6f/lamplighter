"""The brief of a reviewer: the copy's change as saved, and nothing anyone wrote.

The harness writes it from the save made right before the call, so no
word of the coding model or of the person reaches the reviewer. The one
study that compared reviewers found one given only the change did best,
and one given the task's prompt as well did worst.
"""

from lamplighter.core.coding_text import BASE_CHARS
from lamplighter.core.copy_footer import lines_no_test_ran
from lamplighter.core.harness_texts import REVIEW_BRIEF_LINE
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import RunView, SavedCopy
from lamplighter.core.save_step import DIFF_TYPE
from lamplighter.ports import (
    BlobHandle,
    Failure,
    TestRules,
    TestsOnTree,
    output_id,
    visible_text,
    visible_within,
)

# The most a reviewer's shown diff keeps, well under the smallest blob
# setting, and far more than a reviewer's steps can read.
MOST_SHOWN_DIFF_BYTES = 8 * 1024 * 1024
SHOWN_DIFF_CUT = "\n[The rest of the diff was cut.]"


def why_nothing_to_review(saved: SavedCopy | None) -> str | None:
    """Say why the newest save holds no change to review, or give None.

    Raises ValueError with no save at all: a reviewer's call is given a
    save of the copy first.
    """
    if saved is None:
        raise ValueError("a reviewer's call is made after a save of its copy")
    if saved.failed is not None:
        return f"the copy could not be saved ({saved.failed})."
    if saved.problem is not None:
        return f"the copy's change was refused ({saved.problem})."
    if saved.diff is None:
        return "the copy is as it was at its start."
    return None


async def review_brief(
    view: RunView, spec: RunSpec, deps: Deps
) -> tuple[str, BlobHandle] | Failure:
    """Give the reviewer's one message, and the diff kept for it to read.

    The diff is kept again with each hidden character shown as its code
    point, cut at `MOST_SHOWN_DIFF_BYTES` with a note, and the message
    names it by its output id, which the reviewer's read_output opens.
    Keeping the same bytes twice keeps one blob, so a start made again
    after a kill gives the same message.
    """
    saved, handle = view.saved_copy, spec.workspace
    if saved is None or saved.diff is None or saved.commit is None or handle is None:
        raise ValueError("a reviewer is started only on a saved change of a copy")
    diff = await _shown_diff(saved.diff, deps)
    if isinstance(diff, Failure):
        return diff
    text = brief_of_change(saved, handle.base, output_id(diff), view.tests, spec.tests)
    return text, diff


def brief_of_change(
    saved: SavedCopy,
    base: str,
    diff_id: str,
    tests: TestsOnTree | None,
    rules: TestRules | None,
) -> str:
    """Give the reviewer's message for a save whose shown diff is `diff_id`. Pure.

    `tests` is the session's newest tests result and `rules` the run's test
    rules: the lines no test ran are named when that result is on this
    save. The paths are the coding model's, so their hidden characters are
    shown as well.
    """
    commit = saved.commit or ""
    files = "1 file" if saved.file_count == 1 else f"{saved.file_count} files"
    lines = [
        f"The change, from {base[:BASE_CHARS]} to {commit[:BASE_CHARS]}: {files},"
        f" +{saved.added} -{saved.removed}.",
        *(f"Binary: {f.path}, {f.size} bytes." for f in saved.files if f.added is None),
    ]
    missed = lines_no_test_ran(saved, tests, rules)
    if missed is not None:
        lines.append(missed)
    if saved.diff_cut:
        lines.append("The diff was cut: it holds only the first part of the change.")
    lines.append(
        f"The diff is saved as {diff_id}, with hidden characters shown: read it"
        " with read_output."
    )
    change = visible_text("\n".join(lines))
    return f"{REVIEW_BRIEF_LINE}\n\n{change}"


async def _shown_diff(saved: BlobHandle, deps: Deps) -> BlobHandle | Failure:
    data = await deps.blobs.get(saved)
    if isinstance(data, Failure):
        return data
    # Each hidden character grows to several, so the shown diff is cut
    # where a store at its smallest setting could no longer keep it.
    text = data.decode("utf-8", errors="replace")
    shown = visible_within(text, MOST_SHOWN_DIFF_BYTES, SHOWN_DIFF_CUT)
    return await deps.blobs.put(shown.encode("utf-8"), DIFF_TYPE)
