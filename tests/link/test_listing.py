"""Which capabilities are built, and which of the built ones are listed."""

from lamplighter.core.link import built, listed

CALLS = {"a": ["a.one", "a.two"], "b": ["b.one"], "c": ["c.one"], "d": ["d.one"]}
NEEDS = {"a": [], "b": ["a"], "c": ["b"], "d": ["c"]}


def test_a_capability_with_one_call_unanswered_is_not_built() -> None:
    assert built(CALLS, {"a.one", "b.one"}) == {"b"}


def test_a_capability_is_built_when_every_call_is_answered() -> None:
    assert built(CALLS, {"a.one", "a.two", "b.one", "c.one"}) == {"a", "b", "c"}


def test_a_built_capability_whose_need_is_not_built_is_not_listed() -> None:
    assert listed(NEEDS, {"b", "c"}) == ()


def test_a_chain_of_three_needs_is_followed_to_its_end() -> None:
    assert listed(NEEDS, {"a", "b", "c", "d"}) == ("a", "b", "c", "d")
    assert listed(NEEDS, {"a", "c", "d"}) == ("a",)


def test_a_need_listed_later_in_the_table_still_counts() -> None:
    needs = {"late": ["early"], "early": []}

    assert listed(needs, {"late", "early"}) == ("late", "early")


def test_the_order_is_the_tables_whatever_order_they_were_built_in() -> None:
    assert listed(NEEDS, ["b", "a"]) == ("a", "b")
