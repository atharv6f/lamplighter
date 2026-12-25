"""The parts in which two versions differ, and the models each runs on this Mac."""

from pathlib import Path
from typing import Any, cast

from lamplighter.app.config_parts import (
    models_on_this_mac,
    part_line,
    parts_between,
    skill_text,
)
from lamplighter.core.link.levels_draft import INSTRUCTIONS, POLICY, SKILL
from tests.config_kit import SKILL as SKILL_TEXT
from tests.config_kit import changed, made_up_record, with_skill
from tests.settings_text import GOOD, with_local


def test_the_same_version_has_no_part_that_differs(tmp_path: Path) -> None:
    record = made_up_record(tmp_path)
    assert parts_between(record, record) == ()


def test_each_part_that_differs_is_given_with_its_value_and_its_text(
    tmp_path: Path,
) -> None:
    old = made_up_record(tmp_path)
    rules = [{"id": "no_mail", "decision": "deny", "tool": "send_mail"}]
    new = changed(old, "settings", "policy", "rules", to=rules)
    new = changed(new, "instructions", to="Made-up instructions.\n")
    new = with_skill(new, "read-first", SKILL_TEXT)
    parts = parts_between(old, new)
    assert [(part.surface, part.target, part.field) for part in parts] == [
        ("instructions", "AGENTS.md", INSTRUCTIONS),
        ("settings", "policy", POLICY),
        ("skill", "read-first", SKILL),
    ]
    instructions, policy, skill = parts
    assert (instructions.before, instructions.after) == (
        old["instructions"],
        "Made-up instructions.\n",
    )
    assert policy.after == {"approval_minutes": 30, "rules": rules}
    assert policy.after_text is not None and '"no_mail"' in policy.after_text
    assert (skill.before, skill.before_text, skill.after_text) == (
        None,
        None,
        SKILL_TEXT,
    )
    assert policy.difference().field == POLICY


def test_each_part_is_said_in_your_words(tmp_path: Path) -> None:
    old = made_up_record(tmp_path)
    old = changed(old, "instructions", to="Made-up instructions.\n")
    new = changed(old, "settings", "policy", "rules", to=[])
    new = changed(new, "settings", "made_up_table", to={"made_up": 1})
    new = changed(new, "instructions", to=None)
    new = with_skill(new, "read-first", SKILL_TEXT)
    assert [part_line(part) for part in parts_between(old, new)] == [
        "Your instructions are removed.",
        "The settings table made_up_table is new.",
        "Your rules change.",
        "The skill read-first is new.",
    ]


def test_a_new_wait_for_a_question_is_said_with_its_time(tmp_path: Path) -> None:
    old = made_up_record(tmp_path)
    new = changed(old, "settings", "policy", "approval_minutes", to=4320)
    waits = "A question waits 3 days for your answer, instead of 30 minutes."
    assert [part_line(part) for part in parts_between(old, new)] == [waits]
    assert [part_line(part) for part in parts_between(new, old)] == [
        "A question waits 30 minutes for your answer, instead of 3 days."
    ]
    both = changed(new, "settings", "policy", "rules", to=[])
    assert [part_line(part) for part in parts_between(old, both)] == [
        f"Your rules change. {waits}"
    ]
    hour = changed(old, "settings", "policy", "approval_minutes", to=60)
    (part,) = parts_between(hour, new)
    assert part_line(part).endswith("instead of 1 hour.")


def test_before_any_version_every_part_of_the_new_one_is_new(tmp_path: Path) -> None:
    record = made_up_record(tmp_path)
    parts = parts_between(None, record)
    assert parts and all(part.before is None for part in parts)
    assert {part.target for part in parts} >= {"policy", "routes", "run"}


def test_a_skill_s_references_follow_its_text_by_name() -> None:
    files = {"SKILL.md": "Body.", "references/b.md": "Bee.", "references/a.md": "Ay."}
    assert skill_text(files) == (
        "Body.\n\n== references/a.md ==\nAy.\n\n== references/b.md ==\nBee."
    )


def test_a_model_on_this_mac_in_each_version_that_has_it_counts(tmp_path: Path) -> None:
    paid_only = made_up_record(tmp_path / "paid")
    both = made_up_record(tmp_path / "both", with_local(GOOD))
    assert models_on_this_mac(both, None) == ["local"]
    assert models_on_this_mac(paid_only) == []
    # The other version does not have it at all.
    assert models_on_this_mac(both, paid_only) == ["local"]
    [paid] = cast(Any, paid_only)["settings"]["models"]
    renamed = changed(both, "settings", "models", to=[{**paid, "name": "local"}])
    assert models_on_this_mac(both, renamed) == []
    assert models_on_this_mac(renamed, both) == []
    unreadable = changed(both, "settings", "models", to="none")
    assert models_on_this_mac(both, unreadable) == []
