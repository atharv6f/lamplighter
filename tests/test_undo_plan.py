"""The undo planner: its scope, each rule of the plan, and the folder it walks."""

from dataclasses import replace

import pytest

from lamplighter.core.undo_plan import (
    MAY_HAVE_RUN,
    NO_MAKING_UP,
    NOT_KNOWN,
    NOT_UNSENT,
    RESULT_LACKS_UNDO,
    UNDO_TOOL,
    FolderMode,
    UndoItem,
    UndoPlan,
    UndoScope,
    undo_plan,
    undo_scope,
    unsure_undos,
)
from lamplighter.core.undo_saved import plan_bytes, plan_hash, saved_plan
from lamplighter.ports import (
    Action,
    ActionClass,
    BlobHandle,
    ChangeSet,
    Effect,
    EffectResult,
    EffectState,
    Entry,
    JsonObject,
    Outcome,
    PathChange,
    effect_key,
)

AT = "2026-11-29T08:00:00.000Z"
SCOPE = UndoScope(run=2, and_later=False, effect_id=None)
OLD = Entry("file", mode=0o644, hash="1" * 64, blob=BlobHandle("1" * 64, 5, "x/y"))
NEW = Entry("file", mode=0o644, hash="2" * 64)
YOURS = Entry("file", mode=0o644, hash="3" * 64)
DIR = Entry("dir", mode=0o755)


def effect(
    effect_id: int,
    tool: str = "shell",
    action_class: ActionClass = "irreversible",
    state: EffectState = "done",
    target: str = ".",
) -> Effect:
    """A made-up row of the session, done unless said otherwise."""
    return Effect(
        effect_id=effect_id,
        effect_key=effect_key("sess-a", 40 + effect_id, 0, 0),
        action=Action(
            session_id="sess-a",
            reply_seq=40 + effect_id,
            call_index=0,
            attempt=0,
            tool=tool,
            args={"command": f"made-up command {effect_id}"},
            action_class=action_class,
            target=target,
            effect_key=effect_key("sess-a", 40 + effect_id, 0, 0),
            action_hash="a" * 64,
            outward=False,
            seen_by_others=False,
        ),
        state=state,
        probe=None,
        undo=None,
        result=None,
        resolution=None,
        begun_at=AT,
        finished_at=AT,
        resolved_at=None,
    )


def plan(
    effects: list[Effect],
    changes: dict[int, tuple[PathChange, ...]],
    now: dict[str, Entry],
) -> UndoPlan:
    sets = {key: ChangeSet(changes=value) for key, value in changes.items()}
    return undo_plan("sess-a", SCOPE, effects, sets, now, frozenset())


def headings(made: UndoPlan) -> list[tuple[int, str, str | None]]:
    return [(item.effect_id, item.heading, item.reason) for item in made.items]


def test_the_scope_holds_what_may_have_changed_the_folder() -> None:
    settled = Outcome(happened=True, settled_by="probe", evidence={})
    never = Outcome(happened=False, settled_by="probe", evidence={})
    kept = [
        effect(4),
        effect(2, state="unknown"),
        effect(3, state="intended"),
        replace(effect(5, state="resolved"), resolution=settled),
    ]
    left = [
        effect(6, tool="read_file", action_class="read"),
        effect(7, tool=UNDO_TOOL, action_class="reversible_write"),
        effect(8, state="undone"),
        effect(9, state="failed"),
        replace(effect(10, state="resolved"), resolution=never),
    ]
    scope = undo_scope([*left, *kept])
    assert [one.effect_id for one in scope] == [2, 3, 4, 5]


@pytest.mark.parametrize("state", ["unknown", "intended"])
def test_an_effect_whose_outcome_is_not_known_cannot_be_undone(
    state: EffectState,
) -> None:
    made = plan([effect(1, state=state)], {1: (PathChange("a", None, NEW),)}, {})
    assert headings(made) == [(1, "cannot_undo", NOT_KNOWN)]


def test_a_message_and_a_change_made_up_for_cannot_be_undone() -> None:
    effects = [
        effect(1, "send_message", "external_message"),
        effect(2, "made_up_tool", "compensable"),
    ]
    made = plan(effects, {1: (), 2: ()}, {})
    assert headings(made) == [
        (2, "cannot_undo", NO_MAKING_UP),
        (1, "cannot_undo", NOT_UNSENT),
    ]


def test_a_change_set_s_reason_is_the_item_s_reason() -> None:
    sets = {1: ChangeSet(reason="it changed git's own files")}
    made = undo_plan("sess-a", SCOPE, [effect(1)], sets, {}, frozenset())
    assert headings(made) == [(1, "cannot_undo", "it changed git's own files")]
    assert made.items[0].paths == ()


def test_a_path_changed_since_names_the_first_in_path_order() -> None:
    changes = (PathChange("a", None, NEW), PathChange("b", None, NEW))
    made = plan([effect(1)], {1: changes}, {"a": YOURS, "b": YOURS})
    assert headings(made) == [(1, "changed_since", "a changed after the run")]


def test_a_command_s_changes_are_undone_whole_or_not_at_all() -> None:
    # It made a/ and a/x, and you then edited a/x: a/ stays as well.
    changes = (PathChange("a", None, DIR), PathChange("a/x", None, NEW))
    made = plan([effect(1)], {1: changes}, {"a": DIR, "a/x": YOURS})
    assert headings(made) == [(1, "changed_since", "a/x changed after the run")]
    assert made.items[0].paths == ()


def test_an_older_effect_is_judged_on_the_folder_the_newer_undo_leaves() -> None:
    # The older made f, the newer removed it: f is made again, then removed.
    effects = [effect(1), effect(2)]
    changes = {1: (PathChange("f", None, NEW),), 2: (PathChange("f", NEW, None),)}
    made = plan(effects, changes, {})
    assert headings(made) == [(2, "will_undo", None), (1, "will_undo", None)]


def test_a_path_to_make_needs_a_folder_the_undo_leaves_there() -> None:
    # The older removed a/x, the newer removed a/, and you then made a file a.
    effects = [effect(1), effect(2)]
    changes = {
        1: (PathChange("a/x", OLD, None),),
        2: (PathChange("a", DIR, None),),
    }
    made = plan(effects, changes, {"a": YOURS})
    assert headings(made) == [
        (2, "changed_since", "a changed after the run"),
        (1, "changed_since", "the folder of a/x changed after the run"),
    ]


def test_a_folder_to_remove_must_hold_only_what_the_undo_removes() -> None:
    # It made d/, and you then wrote two files in it: the first is named.
    made = plan(
        [effect(1)],
        {1: (PathChange("d", None, DIR),)},
        {"d": DIR, "d/mine.txt": YOURS, "d/zz.txt": YOURS},
    )
    assert headings(made) == [
        (1, "changed_since", "the folder of d/mine.txt changed after the run")
    ]


def test_a_folder_in_the_way_of_a_file_holding_more_does_not_fit() -> None:
    # It made a folder where a file was, and you then wrote in that folder.
    changes = (PathChange("p", OLD, DIR),)
    now = {"p": DIR, "p/deep": DIR, "p/deep/mine.txt": YOURS}
    made = plan([effect(1)], {1: changes}, now)
    assert headings(made) == [
        (1, "changed_since", "the folder of p/deep changed after the run")
    ]


def test_a_folder_the_undo_makes_takes_the_paths_made_in_it() -> None:
    # `rm -r keep`: keep/ and keep/a.txt are both made again.
    changes = (PathChange("keep", DIR, None), PathChange("keep/a.txt", OLD, None))
    made = plan([effect(1)], {1: changes}, {})
    assert headings(made) == [(1, "will_undo", None)]
    assert made.items[0].paths == changes


def test_a_folder_holding_only_what_the_undo_removes_fits() -> None:
    changes = (PathChange("d", None, DIR), PathChange("d/x", None, NEW))
    made = plan([effect(1)], {1: changes}, {"d": DIR, "d/x": NEW})
    assert headings(made) == [(1, "will_undo", None)]


def test_a_folder_s_mode_is_the_one_the_newer_undo_leaves() -> None:
    # The older made d/x, the newer took d/'s mode from 755 to 700.
    effects = [effect(1), effect(2)]
    changes = {
        1: (PathChange("d/x", None, NEW),),
        2: (PathChange("d", DIR, Entry("dir", mode=0o700)),),
    }
    now = {"d": Entry("dir", mode=0o700), "d/x": NEW}
    made = plan(effects, changes, now)
    assert [item.folders for item in made.items] == [(), (FolderMode("d", 0o755),)]


def test_the_folders_leave_out_the_work_folder_and_the_item_s_own_paths() -> None:
    changes = (
        PathChange("a", None, DIR),
        PathChange("a/x", None, NEW),
        PathChange("b/y", None, NEW),
        PathChange("top", None, NEW),
    )
    now = {"a": DIR, "a/x": NEW, "b": Entry("dir", mode=0o500), "b/y": NEW, "top": NEW}
    made = plan([effect(1)], {1: changes}, now)
    assert made.items[0].folders == (FolderMode("b", 0o500),)


def test_a_file_tool_s_change_with_no_mode_matches_any_mode() -> None:
    after = Entry("file", hash=NEW.hash)
    before = Entry("file", hash=OLD.hash, blob=OLD.blob)
    made = plan(
        [effect(1, "write_file", "reversible_write", target="a.txt")],
        {1: (PathChange("a.txt", before, after),)},
        {"a.txt": replace(NEW, mode=0o600)},
    )
    item = made.items[0]
    assert (item.heading, item.tool, item.target, item.command) == (
        "will_undo",
        "write_file",
        "a.txt",
        None,
    )


def test_every_effect_is_one_item_newest_first() -> None:
    effects = [
        effect(1),
        effect(2, state="unknown"),
        effect(3),
        effect(4, "send_message", "external_message"),
    ]
    changes = {
        1: (PathChange("a", None, NEW),),
        2: (),
        3: (PathChange("b", None, NEW),),
        4: (),
    }
    made = plan(effects, changes, {"a": NEW, "b": YOURS})
    assert [item.effect_id for item in made.items] == [4, 3, 2, 1]
    assert [item.heading for item in made.items] == [
        "cannot_undo",
        "changed_since",
        "cannot_undo",
        "will_undo",
    ]
    assert made.items[1] == UndoItem(
        effect_id=3,
        effect_key=effects[2].effect_key,
        tool="shell",
        target=".",
        command="made-up command 3",
        heading="changed_since",
        reason="b changed after the run",
    )
    assert (made.session_id, made.scope, made.v) == ("sess-a", SCOPE, 1)


def test_a_file_put_back_by_a_file_tool_keeps_the_mode_it_has() -> None:
    # The older command took f's mode to 755, the newer write changed its
    # words, and you then took its mode to 600: the write's undo leaves f at
    # 600, so the command's undo would meet a mode it did not make.
    words = Entry("file", hash=OLD.hash)
    effects = [effect(1), effect(2, "write_file", "reversible_write", target="f")]
    changes = {
        1: (
            PathChange(
                "f", replace(OLD, blob=None), replace(OLD, mode=0o755, blob=None)
            ),
        ),
        2: (
            PathChange(
                "f", replace(words, blob=OLD.blob), Entry("file", hash=NEW.hash)
            ),
        ),
    }
    made = plan(effects, changes, {"f": replace(NEW, mode=0o600)})
    assert headings(made) == [
        (2, "will_undo", None),
        (1, "changed_since", "f changed after the run"),
    ]


def test_a_path_a_newer_undo_removes_is_gone_for_the_older() -> None:
    # The older removed g, the newer made it again.
    effects = [effect(1), effect(2)]
    changes = {1: (PathChange("g", OLD, None),), 2: (PathChange("g", None, NEW),)}
    made = plan(effects, changes, {"g": NEW})
    assert headings(made) == [(2, "will_undo", None), (1, "will_undo", None)]


DELETE: JsonObject = {
    "kind": "compensate",
    "v": 1,
    "server": "notes",
    "tool": "delete_note",
    "arguments": {"id": "n-7"},
}


def connector_change(
    effect_id: int, recipe: JsonObject | None, state: EffectState = "done"
) -> Effect:
    made = effect(effect_id, "notes__add_note", "compensable", state, "notes")
    return replace(made, undo=recipe)


def test_a_connector_change_with_its_call_will_be_made_up_for() -> None:
    made = plan([connector_change(1, DELETE)], {1: ()}, {})
    assert headings(made) == [(1, "will_undo", None)]
    item = made.items[0]
    assert (item.compensate, item.paths, item.unsure_before) == (DELETE, (), False)


@pytest.mark.parametrize(
    ("recipe", "reason"),
    [
        ({"kind": "result_lacks_undo", "v": 1}, RESULT_LACKS_UNDO),
        (None, NO_MAKING_UP),
        ({"kind": "restore_file", "v": 1}, NO_MAKING_UP),
    ],
    ids=["result lacked it", "none", "another kind"],
)
def test_a_connector_change_with_no_call_cannot_be_undone(
    recipe: JsonObject | None, reason: str
) -> None:
    made = plan([connector_change(1, recipe)], {1: ()}, {})
    assert headings(made) == [(1, "cannot_undo", reason)]
    assert made.items[0].compensate is None


def test_a_connector_change_whose_outcome_is_not_known_cannot_be_undone() -> None:
    made = plan([connector_change(1, DELETE, "unknown")], {1: ()}, {})
    assert headings(made) == [(1, "cannot_undo", NOT_KNOWN)]


def test_a_connector_change_leaves_the_folder_as_it_judges_an_older_one() -> None:
    # The newer made up for nothing in the folder, so the older still fits.
    effects = [effect(1), connector_change(2, DELETE)]
    made = plan(effects, {1: (PathChange("a", None, NEW),), 2: ()}, {"a": NEW})
    assert headings(made) == [(2, "will_undo", None), (1, "will_undo", None)]


def test_a_call_an_earlier_undo_may_have_made_is_marked_unsure() -> None:
    effects = [effect(1), connector_change(2, DELETE), connector_change(3, DELETE)]
    changes = {
        1: ChangeSet(changes=(PathChange("a", None, NEW),)),
        2: ChangeSet(),
        3: ChangeSet(),
    }
    made = undo_plan("sess-a", SCOPE, effects, changes, {"a": NEW}, {1, 2})
    assert [(item.effect_id, item.unsure_before) for item in made.items] == [
        (3, False),
        (2, True),
        (1, False),
    ]


def undo_row(effect_id: int, undid: int, end: EffectResult | None) -> Effect:
    made = effect(effect_id, UNDO_TOOL, "reversible_write")
    action = replace(made.action, args={"effect_id": undid})
    state: EffectState = "intended" if end is None else end.outcome
    return replace(made, action=action, state=state, result=end)


def test_an_undo_whose_call_may_have_run_is_unsure() -> None:
    maybe = {"why": NOT_KNOWN, MAY_HAVE_RUN: True}
    rows = [
        undo_row(10, 1, EffectResult("failed", maybe)),
        undo_row(11, 2, EffectResult("failed", {"why": "notes was not reached."})),
        undo_row(12, 3, EffectResult("done", {"said": "Made up."})),
        undo_row(13, 4, None),
        undo_row(15, 5, EffectResult("failed", {"why": NOT_KNOWN})),
        replace(effect(14, state="failed"), result=EffectResult("failed", maybe)),
    ]
    assert unsure_undos(rows) == frozenset({1})


def test_your_yes_is_bound_to_the_call_s_every_argument() -> None:
    made = plan([connector_change(1, DELETE)], {1: ()}, {})
    other = {**DELETE, "arguments": {"id": "n-8"}}
    changed = plan([connector_change(1, other)], {1: ()}, {})
    assert saved_plan(plan_bytes(made)) == made
    assert plan_hash(made) != plan_hash(changed)
