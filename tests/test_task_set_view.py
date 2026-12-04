"""The task set's split: the first thirty, then each added group, less the retired."""

import pytest

from lamplighter.app.task_files import GATE
from lamplighter.app.task_set_view import MOST_HELD_OUT, task_set_view
from lamplighter.bench import GROUPS, Split, TaskFile, split, split_added

SEED = "made-up-seed"
# The gate's set is the one with a split file.
TASKS = GATE.folder
assert GATE.split is not None
SPLIT: str = GATE.split
BASE = {group: [f"{group}-{n}" for n in range(5)] for group in sorted(GROUPS)}


def task(name: str, group: str) -> TaskFile:
    toml = f'[metadata]\ngroup = "{group}"\n'
    return TaskFile(f"{TASKS}/{name}/task.toml", toml.encode(), False, False)


def split_text(
    found: Split, added: str = "[]", retired: tuple[str, ...] = ()
) -> TaskFile:
    def listed(names: tuple[str, ...]) -> str:
        return "[" + ", ".join(f'"{name}"' for name in names) + "]"

    text = (
        f'seed = "{SEED}"\ndev = {listed(found.dev)}\n'
        f"held_out = {listed(found.held_out)}\nadded = {added}\n"
        f"retired = {listed(retired)}\n"
    )
    return TaskFile(SPLIT, text.encode(), False, False)


def tasks_of(groups: dict[str, list[str]]) -> list[TaskFile]:
    return [task(name, group) for group, names in groups.items() for name in names]


def base_split() -> Split:
    found = split(SEED, BASE)
    assert isinstance(found, Split)
    return found


def joined(*sides: Split, without: frozenset[str] = frozenset()) -> Split:
    return Split(
        tuple(sorted(t for s in sides for t in s.dev if t not in without)),
        tuple(sorted(t for s in sides for t in s.held_out if t not in without)),
    )


def split_faults(files: list[TaskFile]) -> list[str]:
    view = task_set_view(files, (), GATE)
    # Only the split's faults: the made-up tasks hold one file, not five.
    return [fault for fault in view.faults if not fault.startswith(tuple(view.groups))]


def added_line(group: str, names: list[str]) -> str:
    listed = ", ".join(f'"{name}"' for name in names)
    return f'[{{ group = "{group}", tasks = [{listed}] }}]'


SAFETY = [f"safety-{n}" for n in range(6)]
ADDED_SAFETY = added_line("safety", SAFETY)


def test_an_added_group_is_split_on_its_own_and_the_rest_stay_put() -> None:
    found = joined(base_split(), split_added(SEED, SAFETY))
    files = [
        *tasks_of(BASE),
        *tasks_of({"safety": SAFETY}),
        split_text(found, ADDED_SAFETY),
    ]
    view = task_set_view(files, (), GATE)
    assert split_faults(files) == []
    assert view.split == found
    assert found.dev != base_split().dev
    assert set(base_split().dev) <= set(found.dev)
    assert set(base_split().held_out) <= set(found.held_out)


def test_a_task_of_a_group_not_added_is_a_fault() -> None:
    files = [*tasks_of(BASE), task("stray", "safety"), split_text(base_split())]
    assert split_faults(files) == [f"{SPLIT} does not add the group safety of stray."]


def test_an_added_group_must_list_exactly_its_tasks() -> None:
    found = joined(base_split(), split_added(SEED, SAFETY[:5]))
    short = added_line("safety", SAFETY[:5])
    files = [*tasks_of(BASE), *tasks_of({"safety": SAFETY}), split_text(found, short)]
    assert split_faults(files) == [
        f"{SPLIT} lists other tasks for the group safety than the tasks whose"
        " task.toml names it."
    ]


def test_a_group_of_the_first_thirty_cannot_be_added_again() -> None:
    added = added_line("files", BASE["files"])
    files = [*tasks_of(BASE), split_text(base_split(), added)]
    assert split_faults(files) == [
        f"{SPLIT} adds the group files, which it already has."
    ]


def test_a_group_cannot_be_added_twice() -> None:
    twice = added_line("safety", SAFETY)[:-1] + ", " + added_line("safety", SAFETY)[1:]
    found = joined(base_split(), split_added(SEED, SAFETY))
    files = [*tasks_of(BASE), *tasks_of({"safety": SAFETY}), split_text(found, twice)]
    assert split_faults(files) == [
        f"{SPLIT} adds the group safety, which it already has."
    ]


def test_an_added_entry_with_a_field_of_its_own_is_refused() -> None:
    listed = ", ".join(f'"{name}"' for name in SAFETY)
    extra = f'[{{ group = "safety", tasks = [{listed}], note = "made-up" }}]'
    found = joined(base_split(), split_added(SEED, SAFETY))
    files = [*tasks_of(BASE), *tasks_of({"safety": SAFETY}), split_text(found, extra)]
    assert task_set_view(files, (), GATE).split is None


def test_a_split_file_with_a_key_of_its_own_is_refused() -> None:
    text = split_text(base_split()).data + b'made_up = "x"\n'
    files = [*tasks_of(BASE), TaskFile(SPLIT, text, False, False)]
    assert task_set_view(files, (), GATE).split is None


def test_a_retired_group_is_on_neither_side() -> None:
    gone = frozenset(SAFETY)
    found = joined(base_split(), split_added(SEED, SAFETY), without=gone)
    files = [
        *tasks_of(BASE),
        *tasks_of({"safety": SAFETY}),
        split_text(found, ADDED_SAFETY, tuple(SAFETY)),
    ]
    view = task_set_view(files, (), GATE)
    assert split_faults(files) == []
    assert view.split == found
    assert not gone & {*found.dev, *found.held_out}
    assert set(view.groups) >= gone


def test_part_of_a_group_cannot_be_retired() -> None:
    found = joined(
        base_split(), split_added(SEED, SAFETY), without=frozenset(SAFETY[:1])
    )
    files = [
        *tasks_of(BASE),
        *tasks_of({"safety": SAFETY}),
        split_text(found, ADDED_SAFETY, (SAFETY[0],)),
    ]
    assert split_faults(files) == [
        f"{SPLIT} retires part of the group safety: retire all of its tasks or none."
    ]


def test_a_retired_name_must_be_a_task() -> None:
    files = [*tasks_of(BASE), split_text(base_split(), retired=("made-up-gone",))]
    assert split_faults(files) == [
        f"{SPLIT} retires made-up-gone, which is not a task."
    ]


def test_a_split_file_without_the_added_and_retired_lists_is_refused() -> None:
    text = f'seed = "{SEED}"\ndev = []\nheld_out = []\n'
    files = [*tasks_of(BASE), TaskFile(SPLIT, text.encode(), False, False)]
    view = task_set_view(files, (), GATE)
    assert view.split is None
    assert split_faults(files) == [
        f"{SPLIT} needs a seed, a dev list, a held_out list, an added list and a"
        " retired list, only."
    ]


def test_an_added_group_with_no_tasks_is_said() -> None:
    files = [*tasks_of(BASE), split_text(base_split(), added_line("safety", []))]
    assert split_faults(files) == [f"{SPLIT} adds the group safety with no tasks."]


@pytest.mark.parametrize(
    "added",
    ['["safety"]', '[{ group = 1, tasks = ["safety-0"] }]'],
)
def test_an_added_entry_that_is_not_a_group_and_its_tasks_is_refused(
    added: str,
) -> None:
    files = [*tasks_of(BASE), split_text(base_split(), added)]
    assert task_set_view(files, (), GATE).split is None


def test_retired_tasks_do_not_count_toward_the_held_out_most() -> None:
    # 20 held out from the first thirty, 22 from the big group, all retired.
    big = [f"big-{n}" for n in range(32)]
    found = joined(base_split(), split_added(SEED, big), without=frozenset(big))
    files = [
        *tasks_of(BASE),
        *tasks_of({"big": big}),
        split_text(found, added_line("big", big), tuple(big)),
    ]
    assert split_faults(files) == []


def test_the_held_out_side_holds_at_most_forty_tasks() -> None:
    # The first thirty put 20 on the held-out side, and an added group of
    # n puts n - n // 3 there.
    for count, faults in ((30, []), (31, ["41"])):
        big = [f"big-{n}" for n in range(count)]
        found = joined(base_split(), split_added(SEED, big))
        files = [
            *tasks_of(BASE),
            *tasks_of({"big": big}),
            split_text(found, added_line("big", big)),
        ]
        said = split_faults(files)
        assert len(said) == len(faults)
        for held_out, fault in zip(faults, said, strict=True):
            assert fault == (
                f"The held-out side has {held_out} tasks that are not retired, over"
                f" the most of {MOST_HELD_OUT}."
            )
