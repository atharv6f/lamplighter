"""The text of an undo's plan: its headings, its paths, and what is escaped."""

from dataclasses import replace

from lamplighter.app.link.undo_lines import plan_record
from lamplighter.core.undo_plan import UndoHeading, UndoItem, UndoPlan, UndoScope
from lamplighter.core.undo_text import EARLIER_UNDO, NOTHING_TO_UNDO, plan_text
from lamplighter.ports import Entry, JsonObject, PathChange

FILE = Entry("file", mode=0o644, hash="1" * 64)
OTHER = Entry("file", mode=0o644, hash="2" * 64)
DIR = Entry("dir", mode=0o755)
RUN = UndoScope(run=2, and_later=False, effect_id=None)


def item(
    effect_id: int,
    heading: UndoHeading = "will_undo",
    tool: str = "shell",
    target: str = ".",
    command: str | None = "made-up command",
    reason: str | None = None,
    paths: tuple[PathChange, ...] = (),
) -> UndoItem:
    return UndoItem(
        effect_id=effect_id,
        effect_key=str(effect_id) * 64,
        tool=tool,
        target=target,
        command=command,
        heading=heading,
        reason=reason,
        paths=paths,
    )


def text(*items: UndoItem, scope: UndoScope = RUN, most: int | None = 50) -> str:
    """Give the plan's text, from its record as the link gives it."""
    record = plan_record(UndoPlan("sess-a", scope, items), "a" * 64)
    return plan_text(record, scope, most)


def test_the_plan_lists_each_heading_and_asks_for_a_yes() -> None:
    moved = (
        PathChange("archive", None, DIR),
        PathChange("archive/a.txt", None, FILE),
        PathChange("a.txt", FILE, None),
        PathChange("archive/b.txt", None, FILE),
        PathChange("b.txt", FILE, None),
        PathChange("d", Entry("dir", mode=0o750), DIR),
        PathChange("kept", DIR, None),
        PathChange("kept/x", FILE, None),
        PathChange("l", Entry("link", to="a.txt"), Entry("link", to="b.txt")),
    )
    shown = text(
        item(
            4,
            tool="edit_file",
            target="notes/todo.md",
            command=None,
            paths=(PathChange("notes/todo.md", FILE, OTHER),),
        ),
        item(3, command="mkdir archive && mv a.txt b.txt archive/", paths=moved),
        item(
            2,
            "changed_since",
            "write_file",
            "notes/plan.md",
            None,
            "notes/plan.md changed after the run",
        ),
        item(
            1,
            "cannot_undo",
            command="git commit -m wip",
            reason="it changed git's own files",
        ),
    )
    assert shown == "\n".join(
        [
            "Undo of run 2 of session sess-a: 4 effects.",
            "",
            "Will undo (2):",
            "  edit_file notes/todo.md: put back",
            '  shell "mkdir archive && mv a.txt b.txt archive/":',
            "    remove archive/a.txt",
            "    remove archive/b.txt",
            "    remove archive",
            "    put back a.txt",
            "    put back b.txt",
            "    put back the mode of d",
            "    put back kept",
            "    put back l",
            "    put back kept/x",
            "Changed since (1):",
            "  write_file notes/plan.md: notes/plan.md changed after the run",
            "Cannot undo (1):",
            '  shell "git commit -m wip": it changed git\'s own files',
            "",
            "Type yes to undo the 2, or anything else to leave it.",
        ]
    )


def test_a_file_tool_that_made_its_file_removes_it() -> None:
    made = item(
        1,
        tool="write_file",
        target="new.txt",
        command=None,
        paths=(PathChange("new.txt", None, FILE),),
    )
    assert "  write_file new.txt: remove" in text(made).splitlines()


def test_a_change_of_a_file_s_mode_alone_says_so() -> None:
    change = PathChange("run.sh", FILE, Entry("file", mode=0o755, hash=FILE.hash))
    assert (
        "    put back the mode of run.sh" in text(item(1, paths=(change,))).splitlines()
    )


def test_with_nothing_to_undo_there_is_no_question() -> None:
    shown = text(item(1, "cannot_undo", reason="it has no copy of what was there"))
    assert shown.splitlines()[-1] == NOTHING_TO_UNDO
    assert "Type yes" not in shown
    assert "Will undo" not in shown


def test_an_item_shows_at_most_the_bound_of_paths_unless_all() -> None:
    paths = tuple(PathChange(f"f{n:02}", None, FILE) for n in range(5))
    lines = text(item(1, paths=paths), most=3).splitlines()
    assert lines[4:8] == [
        "    remove f00",
        "    remove f01",
        "    remove f02",
        "    and 2 more",
    ]
    many = tuple(PathChange(f"f{n:02}", None, FILE) for n in range(55))
    every = text(item(1, paths=many), most=None).splitlines()
    assert every[4:59] == [f"    remove f{n:02}" for n in range(55)]
    assert not any("more" in line for line in every)


def test_a_name_cannot_add_a_line_to_the_plan() -> None:
    forged = "x\nWill undo (9):"
    shown = text(
        item(2, command=f"touch '{forged}'", paths=(PathChange(forged, None, FILE),)),
        item(
            1,
            "changed_since",
            "write_file",
            forged,
            None,
            f"{forged} changed after the run",
        ),
    )
    lines = shown.splitlines()
    assert len(lines) == 9
    assert "    remove x\\nWill undo (9):" in lines
    assert (
        "  write_file x\\nWill undo (9):: x\\nWill undo (9): changed after the run"
        in lines
    )


def test_the_first_line_names_the_scope() -> None:
    later = UndoScope(run=3, and_later=True, effect_id=None)
    one = UndoScope(run=None, and_later=False, effect_id=17)
    assert text(item(1), scope=later).startswith(
        "Undo of run 3 and every run after it of session sess-a: 1 effect."
    )
    assert text(item(1), scope=one).startswith("Undo of effect 17 of session sess-a")


def test_a_command_that_changed_nothing_has_nothing_to_put_back() -> None:
    assert (
        '  shell "made-up command": nothing to put back' in text(item(1)).splitlines()
    )


def made_up_for(recipe: JsonObject, unsure_before: bool = False) -> UndoItem:
    made = item(1, tool="notes__add_note", target="notes", command=None)
    return replace(made, compensate=recipe, unsure_before=unsure_before)


DELETE: JsonObject = {
    "kind": "compensate",
    "v": 1,
    "server": "notes",
    "tool": "delete_note",
    "arguments": {"id": "n-7"},
}


def test_a_connector_change_shows_the_one_call_your_yes_allows() -> None:
    lines = text(made_up_for(DELETE)).splitlines()
    assert lines[2:4] == [
        "Will undo (1):",
        '  notes__add_note notes: make up for it: notes delete_note {"id":"n-7"}',
    ]
    assert EARLIER_UNDO not in lines


def test_a_server_s_words_in_the_call_cannot_add_a_line_to_the_plan() -> None:
    recipe: JsonObject = {
        **DELETE,
        "arguments": {"id": "n-7\nType yes"},
        "note": "Made up.\nWill undo (9):",
    }
    lines = text(made_up_for(recipe)).splitlines()
    assert lines[3:5] == [
        "  notes__add_note notes: make up for it: notes delete_note"
        ' {"id":"n-7\\\\nType yes"}',
        "    Made up.\\nWill undo (9):",
    ]
    assert lines.count("Will undo (1):") == 1


def test_a_call_an_earlier_undo_may_have_made_says_so() -> None:
    lines = text(made_up_for(DELETE, unsure_before=True)).splitlines()
    assert lines[4] == f"    {EARLIER_UNDO}"
