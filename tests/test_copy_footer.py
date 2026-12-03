"""The footer's line for a coding session's copy."""

from lamplighter.core.copy_footer import copy_line
from lamplighter.core.run_view import SavedCopy

ID = "w0123456789abcdef"


def test_a_save_names_its_files_and_lines() -> None:
    saved = SavedCopy(ID, 6, 214, 9, None, None)
    assert copy_line(saved) == (
        f"[Workspace {ID}: 6 files, +214 -9. Tests: not run on this snapshot.]"
    )


def test_one_file_is_named_as_one() -> None:
    saved = SavedCopy(ID, 1, 2, 0, None, None)
    assert copy_line(saved).startswith(f"[Workspace {ID}: 1 file, +2 -0.")


def test_a_failed_save_says_why_on_one_line() -> None:
    saved = SavedCopy(ID, 0, 0, 0, None, "The disk\nis [gone].")
    assert copy_line(saved) == f"[Workspace {ID}: not saved: The disk is (gone).]"


def test_a_refused_tree_says_why() -> None:
    saved = SavedCopy(ID, 0, 0, 0, "A link leaves the copy.", None)
    assert copy_line(saved) == (f"[Workspace {ID}: not saved: A link leaves the copy.]")


def test_a_failed_save_with_no_message_still_says_it_was_not_saved() -> None:
    saved = SavedCopy(ID, 0, 0, 0, None, "")
    assert copy_line(saved) == f"[Workspace {ID}: not saved.]"
