"""A browser result's text: its lines, its parts, its hidden values and its network."""

import json
import random

import pytest

from lamplighter.adapters.browser.result_text import (
    SIGN_IN_VALUE,
    PageLines,
    cut_into_parts,
    network_line,
    parts_line,
    replace_values,
    result_text,
    typed_json,
)
from lamplighter.ports import JsonValue


def lines(**changes: object) -> PageLines:
    given_lines: dict[str, object] = {
        "first": "",
        "address": "",
        "title": "",
        "notes": (),
        "snapshot": "",
        "part": 1,
        "parts": 1,
        "typed": "",
        "network": "",
        **changes,
    }
    return PageLines(**given_lines)  # type: ignore[arg-type]


def test_every_line_comes_in_its_order() -> None:
    full = lines(
        first="Followed e4 to https://shop.example/specs.html",
        address="https://shop.example/specs.html",
        title="Lamp specs",
        notes=('The page showed a confirm dialog, which was dismissed: "Leave?"',),
        snapshot='- heading "Lamp specs" [level=1] [ref=e2]',
        part=1,
        parts=3,
        typed=typed_json([{"ref": "e9", "field": "Search", "text": "desk lamp"}]),
        network="Network since the last call: 1 connections. Allowed: a.example (1).",
    )
    assert result_text(full).split("\n") == [
        "Followed e4 to https://shop.example/specs.html",
        "Page: https://shop.example/specs.html",
        "Title: Lamp specs",
        'The page showed a confirm dialog, which was dismissed: "Leave?"',
        "Snapshot:",
        '- heading "Lamp specs" [level=1] [ref=e2]',
        "This page has 3 parts. This is part 1. Use browser_look with part 2 for"
        " the next.",
        'Typed on this page: [{"field": "Search", "ref": "e9", "text": "desk lamp"}]',
        "Network since the last call: 1 connections. Allowed: a.example (1).",
    ]


def test_a_line_with_nothing_is_left_out() -> None:
    assert result_text(lines()) == ""
    assert result_text(lines(address="https://a.example/")) == (
        "Page: https://a.example/"
    )
    assert "parts" not in result_text(lines(snapshot="- x", parts=1))


def test_the_last_part_says_it_is_the_last() -> None:
    assert parts_line(3, 3) == "This page has 3 parts. This is part 3, the last."
    assert parts_line(2, 3).endswith("Use browser_look with part 3 for the next.")


@pytest.mark.parametrize("room", [1, 5, 12, 40, 1_000])
def test_the_parts_fit_their_room_and_join_back(room: int) -> None:
    yaml = '- heading "Lamps" [ref=e1]\n- paragraph: "' + "x" * 30 + '"\n- end'
    parts = cut_into_parts(yaml, room)
    assert "".join(parts) == yaml
    assert all(len(part) <= room for part in parts)


def test_a_part_ends_at_a_line_end_where_one_fits() -> None:
    assert cut_into_parts("aaa\nbbb\nccc", 8) == ("aaa\nbbb\n", "ccc")
    assert cut_into_parts("aaa\nbbbbbbbbbb\nc", 4) == (
        "aaa\n",
        "bbbb",
        "bbbb",
        "bb\nc",
    )


def test_a_page_with_no_text_is_one_empty_part() -> None:
    assert cut_into_parts("", 10) == ("",)


def test_a_part_with_no_room_is_a_bug() -> None:
    with pytest.raises(ValueError):
        cut_into_parts("a", 0)


def test_any_page_cut_into_parts_joins_back_and_fits() -> None:
    rng = random.Random(16)
    for _ in range(500):
        yaml = "".join(rng.choice("ab \n") for _ in range(rng.randrange(200)))
        room = rng.randrange(1, 30)
        parts = cut_into_parts(yaml, room)
        assert "".join(parts) == yaml
        assert all(len(part) <= room for part in parts)
        assert all(parts) or parts == ("",)


def test_each_sign_in_value_is_hidden_wherever_it_appears() -> None:
    text = "token=made-up-token-1 and /a?t=made-up-token-1 then other-made-up-value"
    hidden = replace_values(text, {"made-up-token-1", "other-made-up-value"})
    assert hidden == (
        f"token={SIGN_IN_VALUE} and /a?t={SIGN_IN_VALUE} then {SIGN_IN_VALUE}"
    )


def test_a_value_inside_another_or_overlapping_it_leaves_no_piece_shown() -> None:
    assert replace_values("x-abcdefgh12-y", {"abcdefgh", "cdefgh12"}) == (
        f"x-{SIGN_IN_VALUE}-y"
    )
    assert replace_values("long-made-up-value", {"made-up-", "long-made-up-value"}) == (
        SIGN_IN_VALUE
    )
    assert replace_values("aaaaaaaaaa", {"aaaaaaaa"}) == SIGN_IN_VALUE


@pytest.mark.parametrize(
    "written",
    [
        "- /url: /a?t=Ab%2BcD%2FeF%3Dgh12",
        "- /url: /a?t=Ab%2bcD%2feF%3dgh12",
        '- button "Ab+cD/eF=gh12" [ref=e1]',
    ],
)
def test_a_value_is_hidden_as_a_page_encodes_it_too(written: str) -> None:
    assert "Ab" not in replace_values(written, {"Ab+cD/eF=gh12"})
    assert SIGN_IN_VALUE in replace_values(written, {"Ab+cD/eF=gh12"})


def test_a_value_is_hidden_with_the_escapes_a_snapshot_writes_it_with() -> None:
    value = "made\"up\\it's"
    quoted = "- 'button " + json.dumps("a " + value).replace("'", "''") + " [ref=e1]'"
    assert replace_values(quoted, {value}) == (
        f"- 'button \"a {SIGN_IN_VALUE}\" [ref=e1]'"
    )
    assert replace_values(json.dumps(value), {value}) == f'"{SIGN_IN_VALUE}"'


def test_with_no_values_the_text_is_kept() -> None:
    assert replace_values("made-up page", set()) == "made-up page"
    assert replace_values("made-up page", {""}) == "made-up page"


def test_no_value_is_ever_left_in_the_text() -> None:
    rng = random.Random(16)

    def drawn(least: int, most: int) -> str:
        return "".join(rng.choice("abc-") for _ in range(rng.randint(least, most)))

    for _ in range(500):
        text = drawn(0, 60)
        values = {drawn(8, 12) for _ in range(rng.randrange(4))}
        # A value taken from the text itself, so most draws hide something.
        if len(text) >= 8:
            at = rng.randrange(len(text) - 7)
            values.add(text[at : at + 8])
        hidden = replace_values(text, values)
        for value in values:
            assert value not in hidden


def guard(
    event: str, host: str | None = None, **more: JsonValue
) -> dict[str, JsonValue]:
    line: dict[str, JsonValue] = {"event": event, "t": 1.0, **more}
    if host is not None:
        line["host"] = host
    return line


def test_the_network_line_counts_and_names_the_hosts() -> None:
    said = network_line(
        [
            guard("listening", mode="live"),
            *[guard("allowed", "shop.example", port=443)] * 12,
            *[guard("allowed", "cdn.shop.example", port=443)] * 2,
            guard("refused", "tracker.example", why="not_public"),
            guard("refused", "tracker.example", why="lookup"),
            guard("refused", why="request"),
        ]
    )
    assert said == (
        "Network since the last call: 17 connections. Allowed: shop.example (12),"
        " cdn.shop.example (2). Refused: tracker.example (not public), a request"
        " with no host (not a request the guard takes)."
    )


def test_fixture_pages_are_counted_as_let_through_and_missing_ones_named() -> None:
    said = network_line(
        [
            guard("page", "shop.fixture.invalid", path="/", bytes=10),
            guard("missing", "shop.fixture.invalid", path="/x"),
            guard("missing", "ads.fixture.invalid", path="/y"),
            guard("missing", "ads.fixture.invalid", path="/z"),
        ]
    )
    assert said == (
        "Network since the last call: 4 connections. Allowed:"
        " shop.fixture.invalid (1). Not found: ads.fixture.invalid (2),"
        " shop.fixture.invalid (1)."
    )


def test_at_most_ten_hosts_of_a_kind_are_named() -> None:
    said = network_line([guard("allowed", f"h{n:02}.example") for n in range(13)])
    assert said.endswith("h09.example (1), and 3 more.")
    assert "h10.example" not in said


def test_with_no_connection_there_is_no_network_line() -> None:
    assert network_line([]) == ""
    assert network_line([guard("listening", mode="live"), guard("cap", bytes=9)]) == ""
