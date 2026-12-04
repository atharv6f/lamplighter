"""A press or a typing runs only on the page, part, row and fields that were named."""

import json
from typing import Any

import pytest

from lamplighter.adapters.browser.change_checks import (
    Typed,
    address_mismatch,
    page_values,
    press_mismatch,
    still_on_page,
    type_mismatch,
)
from lamplighter.adapters.browser.snapshot import Snapshot, read_lines

PAGE = "https://shop.example/order.html"
# A made-up order form: two rows that each hold a Buy button, a field
# with text typed into it, and a button that is the only one of its kind.
YAML = """- generic [ref=e1]:
  - list [ref=e2]:
    - listitem [ref=e3]:
      - text: Desk lamp
      - button "Buy" [ref=e4]
    - listitem [ref=e5]:
      - text: Floor lamp
      - button "Buy" [ref=e6]
  - textbox "Name" [ref=e7]: Made Up
  - textbox "Note" [ref=e8]
  - searchbox "Find" [ref=e9]
  - button "Send" [ref=e10]
  - button "Send" [ref=e11]
  - button "Order" [ref=e12]
  - button [ref=e13]
  - link "Help" [ref=e14]:
    - /url: /help"""
TYPED = {"e7": Typed("Name", "Made Up")}


def page(yaml: str = YAML, address: str = PAGE) -> Snapshot:
    return Snapshot(address, "Order", yaml, read_lines(yaml))


def press(**changes: Any) -> dict[str, Any]:
    return {
        "ref": "e12",
        "element": "Order",
        "within": "",
        "page": PAGE,
        "fields": [{"field": "Name", "ref": "e7", "text": "Made Up"}],
        **changes,
    }


def test_a_press_that_names_the_page_as_it_is_may_go_on() -> None:
    assert press_mismatch(page(), TYPED, press()) is None
    row = press(ref="e6", element="Buy", within="Floor lamp")
    assert press_mismatch(page(), TYPED, row) is None


@pytest.mark.parametrize(
    ("changes", "failed"),
    [
        (
            {"page": "https://shop.example/other.html"},
            "the page is https://shop.example/order.html, not"
            " https://shop.example/other.html",
        ),
        ({"ref": "e99"}, "there is no e99 on the page"),
        ({"element": "Buy"}, 'e12 is a button named "Order", not "Buy"'),
        ({"ref": "e13", "element": ""}, 'e13 is a button named "", not ""'),
        (
            {"ref": "e7", "element": "Name"},
            "e7 is a field, which is typed into and not pressed",
        ),
        (
            {"ref": "e9", "element": "Find"},
            "e9 is a field, which is typed into and not pressed",
        ),
        (
            {"ref": "e6", "element": "Buy", "within": "Desk lamp"},
            'e6 is within "Floor lamp", not "Desk lamp"',
        ),
        ({"within": "Desk lamp"}, 'e12 is within "", not "Desk lamp"'),
        (
            {"ref": "e10", "element": "Send"},
            'the page holds more than one button "Send" within "", so the question'
            " could not say which one is pressed",
        ),
        ({"fields": []}, "fields does not hold exactly the fields typed on this page"),
        (
            {"fields": [{"field": "Name", "ref": "e7", "text": "Other"}]},
            "fields does not hold exactly the fields typed on this page",
        ),
        (
            {"fields": [{"field": "Name", "ref": "e7", "text": "Made Up", "x": 1}]},
            "fields does not hold exactly the fields typed on this page",
        ),
        (
            {"fields": [{"field": "Name", "ref": "e7", "text": "Made Up"}] * 2},
            "fields does not hold exactly the fields typed on this page",
        ),
        (
            {"fields": "e7"},
            "fields does not hold exactly the fields typed on this page",
        ),
        (
            {"fields": ["e7"]},
            "fields does not hold exactly the fields typed on this page",
        ),
        (
            {"fields": [{"field": "Name", "text": "Made Up"}, {"ref": "e7"}]},
            "fields does not hold exactly the fields typed on this page",
        ),
    ],
)
def test_a_press_stops_at_the_first_check_it_fails(
    changes: dict[str, Any], failed: str
) -> None:
    assert press_mismatch(page(), TYPED, press(**changes)) == failed


def test_the_checks_go_in_their_order() -> None:
    # Wrong on every count, it is told only that the page is another.
    wrong = press(page="https://a.example/", ref="e10", element="X", fields=[])
    found = press_mismatch(page(), TYPED, wrong)
    assert found is not None and found.startswith("the page is ")
    # Wrong in its row and its fields, it is told of its row first.
    row_first = press(ref="e6", element="Buy", within="", fields=[])
    assert press_mismatch(page(), TYPED, row_first) == (
        'e6 is within "Floor lamp", not ""'
    )


def test_a_typed_field_whose_text_the_page_changed_stops_the_press() -> None:
    changed = YAML.replace("Made Up", "Made Other")
    assert press_mismatch(page(changed), TYPED, press()) == (
        'the field "Name" at e7 no longer holds what was typed'
    )
    renamed = YAML.replace('textbox "Name"', 'textbox "Full name"')
    assert press_mismatch(page(renamed), TYPED, press()) == (
        'the field "Name" at e7 is gone from the page'
    )
    gone = YAML.replace('  - textbox "Name" [ref=e7]: Made Up\n', "")
    assert press_mismatch(page(gone), TYPED, press()) == (
        'the field "Name" at e7 is gone from the page'
    )


def test_an_empty_text_matches_a_field_that_shows_no_value() -> None:
    typed = {"e8": Typed("Note", "")}
    fields = [{"field": "Note", "ref": "e8", "text": ""}]
    assert press_mismatch(page(), typed, press(fields=fields)) is None
    shown = YAML.replace('textbox "Note" [ref=e8]', 'textbox "Note" [ref=e8]: x')
    assert press_mismatch(page(shown), typed, press(fields=fields)) == (
        'the field "Note" at e8 no longer holds what was typed'
    )


def test_a_field_typed_into_under_its_placeholder_lets_the_press_go_on() -> None:
    # Playwright's shape for a field with a placeholder once text is in it.
    yaml = YAML.replace(
        '  - textbox "Name" [ref=e7]: Made Up\n',
        '  - textbox "Name" [ref=e7]:\n    - /placeholder: e.g. Ada\n'
        "    - text: Made Up\n",
    )
    assert press_mismatch(page(yaml), TYPED, press()) is None
    other = yaml.replace("- text: Made Up", "- text: Made Other")
    assert press_mismatch(page(other), TYPED, press()) == (
        'the field "Name" at e7 no longer holds what was typed'
    )


def test_a_part_of_another_role_with_the_same_name_is_no_look_alike() -> None:
    yaml = """- listitem [ref=e1]:
  - text: Desk lamp
  - link "Buy" [ref=e2]:
    - /url: /buy
  - button "Buy" [ref=e3]"""
    for ref in ("e2", "e3"):
        named = press(ref=ref, element="Buy", within="Desk lamp", fields=[])
        assert press_mismatch(page(yaml), {}, named) is None


def test_a_press_with_nothing_typed_names_no_fields() -> None:
    assert press_mismatch(page(), {}, press(fields=[])) is None
    assert press_mismatch(page(), {}, press()) == (
        "fields does not hold exactly the fields typed on this page"
    )


@pytest.mark.parametrize(
    ("ref", "field", "refused"),
    [
        ("e7", "Name", False),
        ("e9", "Find", False),
        ("e7", "Note", True),
        ("e7", "", True),
        ("e12", "Order", True),
        ("e99", "Name", True),
    ],
)
def test_text_is_typed_only_into_a_field_named_as_it_is(
    ref: str, field: str, refused: bool
) -> None:
    found = type_mismatch(page(), ref, field)
    if refused:
        assert found == f'{ref} is not a field named "{field}" that you can type into.'
    else:
        assert found is None


def test_a_field_with_no_name_is_never_typed_into() -> None:
    yaml = "- textbox [ref=e1]"
    assert type_mismatch(page(yaml), "e1", "") is not None


def test_a_change_names_the_page_it_is_for() -> None:
    assert address_mismatch(page(), PAGE) is None
    assert address_mismatch(page(), PAGE + "?step=2") == (
        f"the page is {PAGE}, not {PAGE}?step=2"
    )


def test_the_page_values_say_what_the_page_holds_now() -> None:
    held = json.loads(page_values(page(), TYPED, "e6"))
    assert held == {
        "element": "Buy",
        "fields": [{"field": "Name", "ref": "e7", "text": "Made Up"}],
        "page": PAGE,
        "ref": "e6",
        "within": "Floor lamp",
    }
    gone = json.loads(page_values(page(), {}, "e99"))
    assert gone == {
        "element": None,
        "fields": [],
        "page": PAGE,
        "ref": "e99",
        "within": None,
    }
    assert list(json.loads(page_values(page(), TYPED, "e6"))) == sorted(held)


def test_the_page_values_show_the_fields_as_the_page_holds_them() -> None:
    typed = {"e7": Typed("Name", "Typed Before"), "e50": Typed("Old", "gone")}
    held = json.loads(page_values(page(), typed, "e12"))
    assert held["fields"] == [
        {"field": None, "ref": "e50", "text": None},
        {"field": "Name", "ref": "e7", "text": "Made Up"},
    ]


def test_a_typed_field_stays_while_its_ref_is_on_the_page() -> None:
    typed = {"e7": Typed("Name", "Made Up"), "e50": Typed("Old", "gone")}
    assert still_on_page(page(), typed) == {"e7": Typed("Name", "Made Up")}
    # A new document gives new refs, so nothing typed before is kept.
    renumbered = YAML.replace("[ref=e", "[ref=f2e")
    assert still_on_page(page(renumbered), typed) == {}
