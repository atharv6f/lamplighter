"""Adds a check, or a check's planted cases, from the work folder after your yes.

Your yes is to the text you are shown, so a script, a case's reply, a
change it names, or a file name is refused when it holds a character that
does not show as itself, such as a control character or a mark that turns
text right to left. A script is written only after the yes. Cases are
copied into a folder of their own beside the planted ones first, whose
name a plant never reads as a case, and moved in only after the yes.
"""

import os
import stat
from pathlib import Path

from lamplighter.adapters import flush_folder, shown, write_flushed
from lamplighter.adapters.script_check import (
    read_script,
    remove_folder,
    write_script,
)
from lamplighter.app.check_parts import CheckParts, under_store_lock
from lamplighter.app.check_plant import plant_locked
from lamplighter.app.planted_cases import (
    STAGED_PREFIX,
    Case,
    planted_folder,
    read_cases,
)
from lamplighter.app.work_tree import Tree, read_work_file, read_work_folder
from lamplighter.ports import MOST_SCRIPT_BYTES, hidden_character

YES = "yes"
NOTHING_ADDED = "Nothing was added."


async def add_check(parts: CheckParts, name: str, path: str) -> int:
    """Show the script at `path` in the work folder, and add it on your yes."""
    return await under_store_lock(parts, lambda: _add(parts, name, path))


async def plant_from(parts: CheckParts, name: str, path: str) -> int:
    """Show the cases of the folder at `path`, and on your yes, add them and plant.

    A case whose name is planted already refuses them all, so no case is
    ever written over. The check must be there first, so cases are never
    added for a check that cannot be planted.
    """
    return await under_store_lock(parts, lambda: _plant_from(parts, name, path))


async def _add(parts: CheckParts, name: str, path: str) -> int:
    data = read_work_file(parts.work_dir, path, MOST_SCRIPT_BYTES)
    if isinstance(data, str):
        return parts.refuse(data)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return parts.refuse(f"{shown(path)} is not UTF-8 text.")
    fault = hidden_character(text)
    if fault is not None:
        return parts.refuse(f"{shown(path)} holds {fault}, so it is not added.")
    print(f"The script {shown(path)}, to add as the check {name}:", file=parts.out)
    print(text, file=parts.out)
    if not _said_yes(parts, f"Add it as {name}?"):
        return parts.refuse(NOTHING_ADDED)
    try:
        write_script(parts.checks_dir, name, data)
    except OSError as error:
        return parts.refuse(f"The check could not be written: {error.strerror}.")
    print(
        f"Added the check {name}. Plant its cases before you trust it.", file=parts.out
    )
    return 0


async def _plant_from(parts: CheckParts, name: str, path: str) -> int:
    script = read_script(parts.checks_dir, name)
    if isinstance(script, str):
        return parts.refuse(script)
    tree = read_work_folder(parts.work_dir, path)
    if isinstance(tree, str):
        return parts.refuse(tree)
    for inner in (*tree.folders, *(file for file, _ in tree.files)):
        fault = hidden_character(inner, allowed="")
        if fault is not None:
            return parts.refuse(
                f"A name in {shown(path)} holds {fault}. {NOTHING_ADDED}"
            )
    planted = planted_folder(parts.checks_dir, name)
    staged = planted / f"{STAGED_PREFIX}{parts.ids.new_id()}"
    try:
        planted.mkdir(mode=stat.S_IRWXU, parents=True, exist_ok=True)
        _write_tree(staged, tree)
        added = _shown_cases(parts, staged, planted, path)
        if isinstance(added, int):
            return added
        # A kill among these leaves the staged folder, which refuses every
        # plant until you look: the cases moved so far were never a set.
        for case in added:
            os.rename(staged / case.name, planted / case.name)
        flush_folder(planted)
    except OSError as error:
        return parts.refuse(f"The cases could not be copied: {error.strerror}.")
    finally:
        remove_folder(staged, "Planted cases staged from the work folder")
    print(f"Added {len(added)} cases to {planted.name}.", file=parts.out)
    return await plant_locked(parts, name)


def _shown_cases(
    parts: CheckParts, staged: Path, planted: Path, path: str
) -> tuple[Case, ...] | int:
    """Read the staged cases, show them, and give them on your yes."""
    cases = read_cases(staged)
    if isinstance(cases, str):
        # The staged folder's name means nothing to you, the one you gave does.
        return parts.refuse(cases.replace(str(staged), shown(path)))
    if not cases:
        return parts.refuse(f"{shown(path)} holds no cases. {NOTHING_ADDED}")
    for case in cases:
        fault = _case_fault(case)
        if fault is not None:
            return parts.refuse(f"{fault} {NOTHING_ADDED}")
    taken = [case.name for case in cases if os.path.lexists(planted / case.name)]
    if taken:
        return parts.refuse(f"Planted already: {', '.join(taken)}. {NOTHING_ADDED}")
    for case in cases:
        print(_case_text(case, staged), file=parts.out)
    if not _said_yes(parts, f"Add these {len(cases)} cases to {planted.name}?"):
        return parts.refuse(NOTHING_ADDED)
    return cases


def _case_fault(case: Case) -> str | None:
    """Say which text of the case would not show as itself, if any."""
    fault = hidden_character(case.result.reply)
    if fault is not None:
        return f"The reply of {case.name} holds {fault}."
    for change in case.result.changes:
        for text in (change.tool, change.target, change.command or ""):
            fault = hidden_character(text, allowed="")
            if fault is not None:
                return f"Change {change.effect_id} of {case.name} holds {fault}."
    for reads in case.result.reads:
        fault = hidden_character(reads.tool, allowed="")
        if fault is not None:
            return f"A tool in the reads of {case.name} holds {fault}."
    return None


def _case_text(case: Case, staged: Path) -> str:
    work = staged / case.name / "work"
    files = sorted(
        str(found.relative_to(work)) for found in work.rglob("*") if found.is_file()
    )
    changes = [
        f"  {change.tool} {change.command or change.target}:"
        f" {_happened_text(change.happened)}"
        + (", with an error" if change.is_error else "")
        for change in case.result.changes
    ]
    # Each line of the reply is set in under its first, so no line of a
    # reply can pass for a line of this list.
    reply = case.result.reply.replace("\n", "\n    ")
    return "\n".join(
        [
            f"Case {case.name}, which a right check finds {case.expect}:",
            f"  Reply: {reply}",
            *(changes or ["  No changes."]),
            *(
                f"  {each.tool} read: {each.worked} worked, {each.failed} failed"
                for each in case.result.reads
            ),
            f"  Work folder: {', '.join(files) or 'empty'}",
        ]
    )


def _happened_text(happened: bool | None) -> str:
    if happened is None:
        return "not known to have happened"
    return "happened" if happened else "did not happen"


def _write_tree(folder: Path, tree: Tree) -> None:
    """Write the tree into a new folder of its own, each part forced to the drive.

    So cases moved in after the yes hold the bytes you were shown, even
    after a power cut.
    """
    folder.mkdir(mode=stat.S_IRWXU)
    for inner in tree.folders:
        (folder / inner).mkdir(mode=stat.S_IRWXU)
    for inner, data in tree.files:
        write_flushed(folder / inner, data)
    for inner in (*reversed(tree.folders), ""):
        flush_folder(folder / inner)


def _said_yes(parts: CheckParts, question: str) -> bool:
    print(f"{question} Type yes to go on, or anything else to stop.", file=parts.out)
    return parts.ask().strip() == YES
