"""Which calls that ask are told as a delete that nothing brings back."""

import pytest

from lamplighter.core.deletes import deletes_for_good
from lamplighter.core.policy import NO_RULE, NO_UNDO
from lamplighter.ports import Action, ActionClass
from lamplighter.ports.json_value import JsonObject


def _action(
    tool: str, args: JsonObject, action_class: ActionClass = "irreversible"
) -> Action:
    return Action(
        session_id="s",
        reply_seq=1,
        call_index=0,
        attempt=0,
        tool=tool,
        args=args,
        action_class=action_class,
        target="made up",
        effect_key="k",
        action_hash="h",
        outward=False,
        seen_by_others=False,
    )


def _command(line: str) -> Action:
    return _action("shell", {"command": line})


@pytest.mark.parametrize(
    "line",
    [
        "rm -rf Lisbon",
        "cd trip && rm notes.txt",
        "/bin/rm notes.txt",
        "find . -name '*.tmp' -delete",
        "(rmdir empty)",
    ],
)
def test_a_command_that_deletes_where_no_copy_fits_deletes_for_good(line: str) -> None:
    assert deletes_for_good(_command(line), NO_UNDO)


def test_a_command_whose_copy_fits_can_be_undone() -> None:
    assert not deletes_for_good(_command("rm notes.txt"), NO_RULE)


@pytest.mark.parametrize("line", ["ls farm", "python firm.py", "echo inform"])
def test_a_command_that_only_looks_like_one_is_no_delete(line: str) -> None:
    assert not deletes_for_good(_command(line), NO_UNDO)


def test_a_tool_is_read_by_its_name() -> None:
    assert deletes_for_good(_action("notes__delete_page", {}), NO_RULE)
    assert not deletes_for_good(_action("notes__create_page", {}), NO_RULE)
    # One an undo takes back is no delete for good.
    moved = _action("notes__delete_page", {}, "compensable")
    assert not deletes_for_good(moved, NO_RULE)
