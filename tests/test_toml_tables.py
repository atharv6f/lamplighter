"""Tests for the writer that changes one table of a TOML file."""

import math
import tomllib
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters import (
    TablePath,
    TomlPlain,
    TomlTable,
    with_entry,
    with_entry_inserted,
    with_table,
    without_entry,
)
from lamplighter.ports import Failure

SETTINGS = Path(__file__).resolve().parent.parent / "lamplighter.toml"

# Made-up settings in the shape of the real file: comments above and inside
# tables, a list over several lines, and an array of tables with a
# sub-table under its first entry.
TEXT = """\
# Settings.

[service]
# The most a day may cost.
daily_dollars = 3.0
daily_runs = 100
names = [
  "one",  # the first
  "two",
]

# What the loop may use.
[loop]
month_dollars = 40

[code]
dir = "~/code"

# The first repository.
[[code.repos]]
name = "notes"
path = "~/notes"

[code.repos.tests]
seconds = 900

[[code.repos]]
name = "site"
path = "~/site"

# The end.
"""


def read(text: str) -> dict[str, Any]:
    return tomllib.loads(text)


def changed(result: str | Failure) -> str:
    assert isinstance(result, str), result
    return result


def refused(result: str | Failure) -> Failure:
    assert isinstance(result, Failure), result
    return result


def test_a_changed_key_rewrites_its_line_and_nothing_else() -> None:
    value = {"daily_dollars": 5.0, "daily_runs": 100, "names": ["one", "two"]}
    text = changed(with_table(TEXT, ("service",), value))
    assert text == TEXT.replace("daily_dollars = 3.0\n", "daily_dollars = 5.0\n")


def test_a_table_set_as_it_was_gives_the_text_unchanged() -> None:
    value = read(TEXT)["service"]
    assert with_table(TEXT, ("service",), value) == TEXT


def test_a_list_over_several_lines_is_one_key() -> None:
    value = {"daily_dollars": 3.0, "daily_runs": 100, "names": ["three"]}
    text = changed(with_table(TEXT, ("service",), value))
    old = 'names = [\n  "one",  # the first\n  "two",\n]\n'
    assert text == TEXT.replace(old, 'names = ["three"]\n')


def test_a_key_left_out_is_taken_out_and_a_new_one_goes_after_the_last() -> None:
    value = {"daily_runs": 100, "names": ["one", "two"], "weekly_runs": 500}
    text = changed(with_table(TEXT, ("service",), value))
    assert read(text)["service"] == value
    assert "daily_dollars" not in text
    assert '  "two",\n]\nweekly_runs = 500\n\n# What the loop may use.\n' in text
    # The comment above the key taken out stays, as it is outside the key.
    assert "# The most a day may cost.\n" in text


def test_a_table_with_no_header_is_added_at_the_end() -> None:
    text = changed(with_table(TEXT, ("traces",), {"port": 7007}))
    assert text == TEXT + "\n[traces]\nport = 7007\n"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("", "[traces]\nport = 7007\n"),
        ("a = 1", "a = 1\n\n[traces]\nport = 7007\n"),
        ("[traces]", "[traces]\nport = 7007\n"),
    ],
)
def test_a_text_with_no_line_end_at_its_end_takes_a_table(
    before: str, after: str
) -> None:
    assert with_table(before, ("traces",), {"port": 7007}) == after


def test_the_sub_tables_of_a_table_are_kept_and_cannot_be_set() -> None:
    text = changed(with_table(TEXT, ("code",), {"dir": "~/elsewhere"}))
    assert text == TEXT.replace('dir = "~/code"', 'dir = "~/elsewhere"')
    failure = refused(with_table(TEXT, ("code",), {"dir": "~/c", "repos": []}))
    assert "repos" in failure.message


def test_an_inline_table_in_the_body_is_kept() -> None:
    text = "[t]\ninline = { a = 1 }\nb = 2\n"
    assert with_table(text, ("t",), {"b": 3}) == "[t]\ninline = { a = 1 }\nb = 3\n"


def test_a_string_is_written_with_short_escapes() -> None:
    text = with_table("", ("t",), {"k": 'a "b" \\ c\td\x01'})
    assert text == '[t]\nk = "a \\"b\\" \\\\ c\\td\\u0001"\n'


def test_a_table_under_another_with_no_header_of_its_own_is_added() -> None:
    # [a] is made only by its sub-table, so a header of its own may follow.
    text = changed(with_table("[a.b]\nc = 1\n", ("a",), {"d": 2}))
    assert read(text) == {"a": {"b": {"c": 1}, "d": 2}}


@pytest.mark.parametrize(
    "text",
    [
        "service = { daily_runs = 100 }\n",
        "service.daily_runs = 100\n",
        "[service]\nnote = '''\n[loop]\n'''\n[loop]\nmonth_dollars = 40\n",
        "[[service]]\ndaily_runs = 100\n",
        # The keys of a made-up [loop] here are a string's text: a change
        # to them would read back as a changed string.
        "[service]\nnote = '''\n[loop]\nmonth_dollars = 40\n# end '''\n",
    ],
    ids=["inline", "dotted", "header_in_a_string", "array", "a_string_read_as_keys"],
)
def test_a_table_not_found_for_sure_is_refused(text: str) -> None:
    path: TablePath = ("loop",) if "[loop]" in text else ("service",)
    failure = refused(with_table(text, path, {"daily_runs": 1, "month_dollars": 1}))
    assert failure.kind == "invalid_input" and failure.effect == "none"


def test_text_that_is_not_toml_is_refused() -> None:
    failure = refused(with_table("[service\n", ("service",), {"daily_runs": 1}))
    assert "not TOML" in failure.message


@pytest.mark.parametrize(
    "value",
    [
        'a "quoted" word',
        "back\\slash",
        "two\nlines\ttab\rreturn\bback\fform",
        "\x00\x1f\x7f",
        "lampe à huile 🪔",
        "",
        0,
        -12,
        2**63 - 1,
        True,
        False,
        3.0,
        -0.0,
        1e16,
        1.5e-7,
        math.inf,
        -math.inf,
        [],
        ["a", 1, 2.5, True, ["nested"]],
    ],
)
def test_each_plain_value_reads_back_as_written(value: TomlPlain) -> None:
    text = changed(with_table("", ("t",), {"key": value}))
    assert_same(read(text)["t"]["key"], value)


def assert_same(read_back: object, value: object) -> None:
    # The written form tells 1, 1.0 and true apart, all the way down a list.
    assert repr(read_back) == repr(value)


def test_nan_reads_back_and_is_kept_when_unchanged() -> None:
    text = changed(with_table("", ("t",), {"key": math.nan}))
    assert math.isnan(read(text)["t"]["key"])
    assert with_table(text, ("t",), {"key": math.nan}) == text


@pytest.mark.parametrize(("old", "new"), [("1", 1.0), ("1", True), ("1.0", 1)])
def test_a_value_of_another_kind_is_a_change(old: str, new: TomlPlain) -> None:
    text = changed(with_table(f"[t]\nkey = {old}\n", ("t",), {"key": new}))
    assert_same(read(text)["t"]["key"], new)


def test_a_key_that_needs_quotes_is_quoted() -> None:
    text = changed(with_table("", ("a b", "c.d"), {"e f": 1, 'g"h': 2}))
    assert read(text) == {"a b": {"c.d": {"e f": 1, 'g"h': 2}}}


def test_a_string_that_is_not_text_is_refused() -> None:
    failure = refused(with_table("", ("t",), {"key": "\ud800"}))
    assert "not text" in failure.message
    refused(with_entry("", ("t",), 0, {"\udfff": 1}))


def test_a_changed_entry_keeps_the_other_entries_and_its_sub_table() -> None:
    value = {"name": "notes", "path": "~/moved"}
    text = changed(with_entry(TEXT, ("code", "repos"), 0, value))
    assert text == TEXT.replace('path = "~/notes"', 'path = "~/moved"')
    second = {"name": "site", "path": "~/moved"}
    text = changed(with_entry(TEXT, ("code", "repos"), 1, second))
    assert text == TEXT.replace('path = "~/site"', 'path = "~/moved"')


def test_a_new_entry_goes_after_the_last_and_its_comments() -> None:
    value = {"name": "tools", "path": "~/tools"}
    text = changed(with_entry(TEXT, ("code", "repos"), 2, value))
    assert read(text)["code"]["repos"][2] == value
    added = '\n[[code.repos]]\nname = "tools"\npath = "~/tools"\n'
    assert text == TEXT.replace('path = "~/site"\n', 'path = "~/site"\n' + added)


def test_a_first_entry_goes_at_the_end() -> None:
    text = changed(with_entry("[code]\ndir = 1\n", ("code", "repos"), 0, {"n": 1}))
    assert text == "[code]\ndir = 1\n\n[[code.repos]]\nn = 1\n"


def test_an_entry_taken_out_goes_with_its_sub_table() -> None:
    text = changed(without_entry(TEXT, ("code", "repos"), 0))
    gone = '[[code.repos]]\nname = "notes"\npath = "~/notes"\n\n'
    gone += "[code.repos.tests]\nseconds = 900\n"
    assert text == TEXT.replace(gone, "")
    assert read(text)["code"]["repos"] == [{"name": "site", "path": "~/site"}]


def test_the_last_entry_taken_out_leaves_the_table_with_a_header() -> None:
    text = changed(
        without_entry("[code]\n\n[[code.repos]]\nn = 1\n", ("code", "repos"), 0)
    )
    assert text == "[code]\n\n"
    assert read(text) == {"code": {}}


def test_the_last_entry_taken_out_takes_the_tables_only_it_made() -> None:
    text = changed(
        without_entry("a = 1\n\n[[code.repos]]\nn = 1\n", ("code", "repos"), 0)
    )
    assert read(text) == {"a": 1}


def test_a_new_entry_may_hold_a_table_which_is_written_inline() -> None:
    text = with_entry("[[t]]\nn = 1\n", ("t",), 1, {"n": 2, "in": {"a": 1, "b c": "x"}})
    assert text == '[[t]]\nn = 1\n\n[[t]]\nn = 2\nin = { a = 1, "b c" = "x" }\n'
    assert isinstance(text, str)
    # Its own keys change later, and the table stays as it is.
    assert with_entry(text, ("t",), 1, {"n": 3}) == text.replace("n = 2", "n = 3")


@pytest.mark.parametrize("index", [-1, 3])
def test_an_entry_past_the_end_is_refused(index: int) -> None:
    failure = refused(with_entry(TEXT, ("code", "repos"), index, {"n": 1}))
    assert failure.message == f"code.repos has no entry {index}."
    failure = refused(without_entry(TEXT, ("code", "repos"), 2))
    assert failure.message == "code.repos has no entry 2."


@pytest.mark.parametrize(
    "text",
    ["[code]\nrepos = [{ n = 1 }]\n", "[code]\nrepos = 1\n", "code = 1\n"],
    ids=["inline", "not_a_list", "not_a_table"],
)
def test_an_array_not_found_for_sure_is_refused(text: str) -> None:
    refused(with_entry(text, ("code", "repos"), 0, {"n": 2}))
    refused(without_entry(text, ("code", "repos"), 0))


def tables_of(text: str) -> list[tuple[TablePath, bool]]:
    # Each header of the real settings file, in order, as its keys and kind.
    found: list[tuple[TablePath, bool]] = []
    for line in text.splitlines():
        if line.startswith("[["):
            found.append((tuple(line.strip("[]").split(".")), True))
        elif line.startswith("["):
            found.append((tuple(line.strip("[]").split(".")), False))
    return found


def outside(text: str, inside: str) -> tuple[str, str]:
    start = text.index(inside)
    return text[:start], text[start + len(inside) :]


def test_each_table_of_the_settings_file_changes_alone() -> None:
    # The file's own keys are changed one table at a time: the text then
    # reads as the change meant, and every byte outside the table is kept.
    text = SETTINGS.read_text()
    whole = read(text)
    for path, array in tables_of(text):
        # A table under an entry, such as a model's prices, is part of that
        # entry, not a table this writer changes.
        if array or isinstance(walk(whole, path[:-1]), list):
            continue
        own: dict[str, Any] = dict(walk(whole, path))
        plain = own_keys(own)
        new = changed(with_table(text, path, {**plain, "added_by_test": 1}))
        wanted = read(text)
        walk(wanted, path)["added_by_test"] = 1
        assert read(new) == wanted, path
        start = text.index("[" + ".".join(path) + "]\n")
        assert new[:start] == text[:start], path
        line = "added_by_test = 1\n"
        assert new.replace(line, "", 1) == text, path


def test_each_entry_of_the_settings_file_changes_alone() -> None:
    text = SETTINGS.read_text()
    whole = read(text)
    for path in {p for p, array in tables_of(text) if array}:
        for index, entry in enumerate(walk_array(whole, path)):
            plain = own_keys(entry)
            new = changed(with_entry(text, path, index, {**plain, "added_by_test": 1}))
            wanted = read(text)
            walk_array(wanted, path)[index]["added_by_test"] = 1
            assert read(new) == wanted, (path, index)
            assert new.replace("added_by_test = 1\n", "", 1) == text, (path, index)


def own_keys(table: dict[str, Any]) -> TomlTable:
    # The keys with plain values: not a sub-table, and not an array of them.
    def plain(value: object) -> bool:
        items = cast(list[object], value) if isinstance(value, list) else []
        return not isinstance(value, dict) and not any(
            isinstance(i, dict) for i in items
        )

    return {key: value for key, value in table.items() if plain(value)}


def walk(doc: dict[str, Any], path: TablePath) -> dict[str, Any]:
    for key in path:
        doc = doc[key]
    return doc


def walk_array(doc: dict[str, Any], path: TablePath) -> list[dict[str, Any]]:
    return walk(doc, path[:-1])[path[-1]]


# Putting an entry in before another.


def test_an_entry_put_before_another_goes_above_that_entry_s_comments() -> None:
    text = changed(with_entry_inserted(TEXT, ("code", "repos"), 0, {"name": "made-up"}))
    assert read(text)["code"]["repos"][0] == {"name": "made-up"}
    assert [repo["name"] for repo in read(text)["code"]["repos"]] == [
        "made-up",
        "notes",
        "site",
    ]
    # The comment about the first repository stays right above it.
    assert '[[code.repos]]\nname = "made-up"\n\n# The first repository.\n' in text
    assert text.replace('[[code.repos]]\nname = "made-up"\n\n', "") == TEXT


def test_an_entry_put_between_two_keeps_the_sub_table_of_the_first() -> None:
    text = changed(with_entry_inserted(TEXT, ("code", "repos"), 1, {"name": "mid"}))
    repos = read(text)["code"]["repos"]
    assert [repo["name"] for repo in repos] == ["notes", "mid", "site"]
    assert repos[0]["tests"] == {"seconds": 900}


def test_an_entry_put_one_past_the_last_is_added_after_it() -> None:
    text = changed(with_entry_inserted(TEXT, ("code", "repos"), 2, {"name": "last"}))
    assert changed(with_entry(TEXT, ("code", "repos"), 2, {"name": "last"})) == text


def test_an_entry_put_past_the_end_is_refused() -> None:
    assert (
        "no entry 5"
        in refused(
            with_entry_inserted(TEXT, ("code", "repos"), 5, {"name": "x"})
        ).message
    )
