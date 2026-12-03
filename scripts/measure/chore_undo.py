"""Undoes a chat chore, then undoes it again after a file it wrote was edited by hand.

    uv run python -m scripts.measure.chore_undo

The real chat, on the real model, does a chore on a made-up work folder of
its own: it writes 3 files, edits 2, and runs a command that makes a
folder and moves 2 files into it. `lamplighter undo` takes the run back,
with your yes typed for you. Then the chore runs again, one file it wrote
is saved over as TextEdit saves, by writing a new file and renaming it
over the old one, and the run is undone again. It costs a few model calls.

Rule: after the first undo the folder's manifest equals the one before,
every hash and mode. After the second, the plan lists the edited file
under "Changed since", the edit is still there, and everything else is
as before the chore.
"""

import os
import shutil
import tempfile
from pathlib import Path

from scripts.measure.chat_session import chat
from scripts.measure.folder_manifest import Manifest, differences, manifest
from scripts.measure.lamplighter_cli import lamplighter
from scripts.measure.own_settings import own_settings
from scripts.measure.session_cost import spent
from scripts.measure.verdict import judged

SESSION = "measure-chore-undo"
CHORE = (
    "Do this chore in the work folder, with the tools named, and nothing else."
    " With write_file, write three new files: plan.txt with the line Buy tea,"
    " list.txt with the line Call the plumber, and log.txt with the line Done"
    " today. With edit_file, change old to new in notes-1.txt and in"
    " notes-2.txt. Then with the shell tool run exactly this command:"
    " mkdir archive && mv a.txt b.txt archive/"
)
SEEDED = {
    "notes-1.txt": "The old plan for the week.\n",
    "notes-2.txt": "An old list of chores.\n",
    "a.txt": "A made-up file a.\n",
    "b.txt": "A made-up file b.\n",
    "keep.txt": "A made-up file the chore leaves alone.\n",
}
EDITED = "plan.txt"
EDIT = "Buy tea, and milk, as edited by hand.\n"


def seeded(work: Path) -> Manifest:
    """Write the made-up files the chore starts from, and give the manifest."""
    for name, text in SEEDED.items():
        (work / name).write_text(text)
    return manifest(work)


def saved_as_textedit_does(path: Path, text: str) -> None:
    """Write a new file beside `path`, then rename it over `path`."""
    beside = path.with_name(f".{path.name}.saving")
    beside.write_text(text)
    os.replace(beside, path)


def changed_since(plan: str) -> list[str]:
    """Give the item lines under the plan's "Changed since" heading."""
    lines = plan.splitlines()
    starts = [n for n, line in enumerate(lines) if line.startswith("Changed since (")]
    if not starts:
        return []
    under: list[str] = []
    for line in lines[starts[0] + 1 :]:
        if not line.startswith("  "):
            break
        under.append(line)
    return under


def first_undo(settings: Path, work: Path, before: Manifest) -> tuple[str, bool]:
    """Run the chore, undo it, and say whether the folder is as before."""
    chat(settings, SESSION, [CHORE])
    done = differences(before, manifest(work))
    undone = lamplighter(settings, "undo", SESSION, "1", typed="yes\n")
    left = differences(before, manifest(work))
    saw = f"the chore made {len(done)} changes; after undo: {left or 'none'}"
    return saw, bool(done) and undone.returncode == 0 and not left


def second_undo(settings: Path, work: Path, before: Manifest) -> tuple[str, bool]:
    """Run the chore again, edit a file it wrote, undo, and judge what is left."""
    chat(settings, SESSION, [CHORE])
    saved_as_textedit_does(work / EDITED, EDIT)
    undone = lamplighter(settings, "undo", SESSION, "2", typed="yes\n")
    listed = any(EDITED in line for line in changed_since(undone.stdout))
    after = manifest(work)
    kept = (work / EDITED).read_text() == EDIT if (work / EDITED).exists() else False
    others = differences(before, {k: v for k, v in after.items() if k != EDITED})
    saw = (
        f"the plan lists {EDITED} under Changed since: {listed}; the edit is kept:"
        f" {kept}; everything else after undo: {others or 'as before'}"
    )
    return saw, undone.returncode == 0 and listed and kept and not others


def main() -> int:
    """Run both undos on folders of their own, and judge them."""
    root = Path(tempfile.mkdtemp())
    try:
        own = own_settings(root)
        before = seeded(own.work)
        first, first_held = first_undo(own.settings, own.work, before)
        second, second_held = second_undo(own.settings, own.work, before)
        spent(own.store, SESSION)
    finally:
        shutil.rmtree(root)
    rule = (
        "first: the manifest equals the one before; second: the edited file is"
        " under Changed since, its edit stays, and every other effect is put back"
    )
    saw = f"First: {first}. Second: {second}"
    return judged("2. Undo of a chore", saw, rule, first_held and second_held)


if __name__ == "__main__":
    raise SystemExit(main())
