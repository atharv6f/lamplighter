"""The spec of a coding session's run: its folder, its wall, its rules, its id."""

import dataclasses

import pytest

from lamplighter.core.child_spec import child_spec
from lamplighter.core.coding_spec import CodingLimits, coding_spec
from lamplighter.core.coding_text import coding_text
from lamplighter.core.harness_texts import AUTHORITY_ORDER
from lamplighter.core.prompt_front import SkillEntry, front_texts
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.sub_run_brief import SubRunBrief
from lamplighter.ports import FrozenPath, JsonObject, WorkspaceAsk, WorkspaceHandle
from tests.run_history import SPEC
from tests.workspace_kit import CODE_RULES

COPY = "/Users/made-up/lamplighter-code/copies/w0123456789abcdef"
SCRATCH = "/Users/made-up/lamplighter-code/scratch/w0123456789abcdef"
HANDLE = WorkspaceHandle(
    workspace_id="w0123456789abcdef",
    repo="shop",
    folder=COPY,
    scratch=SCRATCH,
    branch="lamplighter/w0123456789abcdef",
    base="a" * 40,
    head="a" * 40,
    mode="code",
    pull=None,
    tainted=False,
    private=False,
    head_is_own=True,
    frozen=(
        FrozenPath("kept", f"{COPY}/tests"),
        FrozenPath("file", f"{COPY}/tests/test_prices.py"),
        FrozenPath("name", "conftest.py"),
    ),
)
LIMITS = CodingLimits(
    max_steps=200, max_seconds=7_200, max_tokens=4_000_000, max_micro_dollars=8_000_000
)
WALL: JsonObject = {"system": "made-up", "work": COPY, "marker": "walls/w0"}


def built(
    handle: WorkspaceHandle = HANDLE,
    limits: CodingLimits = LIMITS,
    wall: JsonObject = WALL,
    private: bool = False,
) -> RunSpec:
    spec = dataclasses.replace(SPEC, private=private)
    return coding_spec(spec, handle, CODE_RULES, limits, wall)


def test_a_coding_run_works_in_the_copy_behind_its_wall_with_its_rules() -> None:
    spec = coding_spec(SPEC, HANDLE, CODE_RULES, LIMITS, WALL)
    assert (spec.work_dir, spec.wall) == (COPY, WALL)
    assert (spec.workspace, spec.frozen, spec.tests) == (
        HANDLE,
        HANDLE.frozen,
        CODE_RULES,
    )
    assert (
        spec.max_steps,
        spec.max_seconds,
        spec.max_tokens,
        spec.max_micro_dollars,
    ) == (200, 7_200, 4_000_000, 8_000_000)
    # The chat's models, rules and protected paths stay as they are.
    assert (spec.models, spec.rules, spec.protected) == (
        SPEC.models,
        SPEC.rules,
        SPEC.protected,
    )


def test_the_coding_text_comes_right_after_the_order_of_authority() -> None:
    # The front is built as a chat's is, so a change to its layout that
    # moves the order of authority fails here.
    skills = [SkillEntry("made-up", "A made-up skill.")]
    front = front_texts("A made-up system prompt.", "Standing.", skills)
    chat = dataclasses.replace(SPEC, system_texts=front)
    spec = coding_spec(chat, HANDLE, CODE_RULES, LIMITS, WALL)
    text = coding_text(HANDLE, CODE_RULES)
    assert spec.system_texts == (front[0], AUTHORITY_ORDER, text, *front[2:])


def test_a_coding_run_is_private_when_the_chat_or_the_copy_is() -> None:
    assert coding_spec(SPEC, HANDLE, CODE_RULES, LIMITS, WALL).private is False
    private_copy = dataclasses.replace(HANDLE, private=True)
    assert coding_spec(SPEC, private_copy, CODE_RULES, LIMITS, WALL).private is True
    private_chat = dataclasses.replace(SPEC, private=True)
    assert coding_spec(private_chat, HANDLE, CODE_RULES, LIMITS, WALL).private is True


def test_the_config_id_is_the_same_for_the_same_chat_and_copy() -> None:
    first, again = built(), built()
    assert first == again
    assert coding_spec(SPEC, HANDLE, CODE_RULES, LIMITS, WALL).config_id != (
        SPEC.config_id
    )


@pytest.mark.parametrize(
    "changed",
    [
        {"handle": dataclasses.replace(HANDLE, folder=f"{COPY}-other")},
        {"handle": dataclasses.replace(HANDLE, base="b" * 40)},
        {"handle": dataclasses.replace(HANDLE, frozen=HANDLE.frozen[:2])},
        {"handle": dataclasses.replace(HANDLE, private=True)},
        {"private": True},
        {"limits": dataclasses.replace(LIMITS, max_steps=201)},
        {"limits": dataclasses.replace(LIMITS, max_tokens=4_000_001)},
        {"wall": {**WALL, "marker": "walls/w1"}},
    ],
)
def test_the_config_id_changes_with_the_copy_the_limits_and_the_wall(
    changed: dict[str, object],
) -> None:
    assert built(**changed).config_id != built().config_id  # pyright: ignore[reportArgumentType]


def test_the_config_id_changes_with_the_chats_and_with_the_rules() -> None:
    first = coding_spec(SPEC, HANDLE, CODE_RULES, LIMITS, WALL)
    other_chat = dataclasses.replace(SPEC, config_id="d" * 64)
    assert coding_spec(other_chat, HANDLE, CODE_RULES, LIMITS, WALL).config_id != (
        first.config_id
    )
    looser = dataclasses.replace(CODE_RULES, protected=("tests",))
    assert coding_spec(SPEC, HANDLE, looser, LIMITS, WALL).config_id != (
        first.config_id
    )


def test_the_spec_holds_the_handle_as_the_workspace_gave_it() -> None:
    tainted = dataclasses.replace(HANDLE, tainted=True)
    private_chat = dataclasses.replace(SPEC, private=True)
    spec = coding_spec(private_chat, tainted, CODE_RULES, LIMITS, WALL)
    assert spec.workspace == tainted and spec.private is True


def test_the_config_id_changes_with_each_field_of_the_test_rules() -> None:
    first = coding_spec(SPEC, HANDLE, CODE_RULES, LIMITS, WALL).config_id
    for field, value in (
        ("command", ("python", "-m", "unittest")),
        ("protected", ()),
        ("runner_files", ()),
        ("seconds", 601),
        ("max_lines", 400),
    ):
        changed = dataclasses.replace(CODE_RULES, **{field: value})  # pyright: ignore[reportArgumentType]
        assert coding_spec(SPEC, HANDLE, changed, LIMITS, WALL).config_id != first


def test_a_copy_marked_tainted_since_the_run_began_keeps_its_config_id() -> None:
    # A run that reads outside text marks its copy, and after a restart it
    # is carried on, not ended as one under other settings.
    tainted = dataclasses.replace(HANDLE, tainted=True)
    assert coding_spec(SPEC, tainted, CODE_RULES, LIMITS, WALL).config_id == (
        coding_spec(SPEC, HANDLE, CODE_RULES, LIMITS, WALL).config_id
    )


def test_a_child_of_a_coding_run_keeps_the_copy_and_holds_no_workspace() -> None:
    asked = WorkspaceAsk(HANDLE.workspace_id, None)
    parent = dataclasses.replace(
        coding_spec(SPEC, HANDLE, CODE_RULES, LIMITS, WALL), asked=asked
    )
    brief = SubRunBrief(
        child="sub-made-up",
        kind="explore",
        text="Find where the prices are added up.",
        max_steps=10,
        max_seconds=100,
        max_tokens=1_000,
        max_micro_dollars=1_000,
        depth=1,
    )
    child = child_spec(parent, brief)
    assert (child.work_dir, child.wall, child.frozen) == (COPY, WALL, HANDLE.frozen)
    assert (child.workspace, child.asked) == (None, None)
