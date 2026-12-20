"""The table of the service's value rules agrees with the service's own checks."""

import json

import pytest

from tests.owner_link.value_rules_table import RULES, TABLE, Rule, fits, text_of_table

CONTRACT_SCALARS = json.loads(
    (TABLE.parents[2] / "contract" / "owner_link.json").read_text(encoding="utf-8")
)["scalar"]

# The values an owner can type, at their edges, and the near misses of
# each rule's own form.
EDGES = [
    "",
    "a",
    "A",
    "7",
    "a" * 40,
    "a" * 41,
    "a" * 64,
    "a" * 65,
    " a",
    "a ",
    "-a",
    "a-b",
    "a_b",
    "a.b",
    "a/b",
    "Ünïcode",
    "名前",
    "🙂",
    "a\nb",
    "a" * 65_536,
    "0" * 64,
    "f" * 64,
    "F" * 64,
    "0" * 63,
    "2026-12-09",
    "2026-02-29",
    "2028-02-29",
    "2026-13-01",
    "20261209",
    "2026-12-09T22:15:04Z",
    "2026-12-09T22:15:04.000Z",
    "2026-12-09T00:00:00.000Z",
    "2026-12-09T23:59:59.999Z",
    "2026-12-09T22:15:04.0Z",
    "2026-12-09T22:15:04.000+00:00",
    "2026-02-30T22:15:04.000Z",
    "2026-12-09T24:00:00.000Z",
    "٢٠٢٦-١٢-٠٩",
    "٢٠٢٦-١٢-٠٩T22:15:04.000Z",
]


@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.name)
def test_each_pattern_agrees_with_the_services_check(rule: Rule) -> None:
    for text in EDGES:
        # A pattern cannot see that a day does not exist, so for those
        # rules it may take more than the service, never less.
        if rule.real_date and fits(rule, text):
            continue
        assert fits(rule, text) == rule.check(text), (rule.name, text[:80])
    taken = [text for text in EDGES if rule.check(text)]
    assert taken, f"no edge value fits {rule.name}, so nothing above was compared"
    assert all(fits(rule, text) for text in taken)


def test_each_type_named_is_a_scalar_of_the_contract_and_named_once() -> None:
    named = [name for rule in RULES for name in rule.types]
    assert len(named) == len(set(named))
    assert set(named) <= set(CONTRACT_SCALARS)
    assert all(CONTRACT_SCALARS[name]["base"] == "string" for name in named)


def test_the_file_is_the_table_now() -> None:
    assert TABLE.read_text(encoding="utf-8") == text_of_table()
