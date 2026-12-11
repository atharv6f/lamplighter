"""The owner link's generated records: current, and faithful to the schema."""

import dataclasses
import json
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.ports import owner_records
from scripts import owner_records as generator

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "contract" / "owner_link.json").read_text(encoding="utf-8"))


def field_names(record: object) -> set[str]:
    return {f.name for f in dataclasses.fields(cast(Any, record))}


def test_the_checked_in_file_is_what_the_script_writes() -> None:
    written = generator.written()

    assert generator.OUTPUT.read_text(encoding="utf-8") == written


def test_the_check_says_when_the_file_is_not_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stale = tmp_path / "owner_records.py"
    stale.write_text("# an older file\n", encoding="utf-8")
    monkeypatch.setattr(generator, "OUTPUT", stale)

    assert generator.main(["--check"]) == 1
    generator.main([])
    assert generator.main(["--check"]) == 0


def test_every_call_of_the_schema_has_a_row_with_its_kind_and_capability() -> None:
    calls = SCHEMA["method"]

    assert set(owner_records.CALLS) == set(calls)
    for name, row in owner_records.CALLS.items():
        assert (row.name, row.kind, row.capability) == (
            name,
            calls[name]["kind"],
            calls[name]["needs"],
        )
        assert row.confirm == calls[name].get("confirm")
        assert row.safe_mode == calls[name].get("safe_mode")
        assert row.reasons == tuple(calls[name].get("reasons", []))


def test_every_act_takes_a_request_id_and_every_read_and_act_gives_its_place() -> None:
    for row in owner_records.CALLS.values():
        takes = field_names(row.params)
        gives = field_names(row.returns)
        assert ("request_id" in takes) == (row.kind == "act"), row.name
        assert ("confirm" in takes) == (row.kind == "act"), row.name
        assert ("at_pos" in gives) == (row.kind in ("read", "act")), row.name


def test_each_capability_lists_its_calls_and_what_it_needs_first() -> None:
    assert set(owner_records.CAPABILITIES) == set(SCHEMA["capability"])
    for name, row in owner_records.CAPABILITIES.items():
        assert row.after == tuple(SCHEMA["capability"][name].get("after", []))
        assert set(row.calls) == {
            call for call, body in SCHEMA["method"].items() if body["needs"] == name
        }


def test_each_reason_keeps_its_kind_and_whether_any_call_may_give_it() -> None:
    assert set(owner_records.REASONS) == set(SCHEMA["reason"])
    for name, row in owner_records.REASONS.items():
        assert row.kind == SCHEMA["reason"][name]["kind"]
        assert row.any_call == SCHEMA["reason"][name].get("any_call", False)


def test_each_record_has_the_schemas_fields_with_python_words_renamed() -> None:
    for name, body in SCHEMA["record"].items():
        record = getattr(owner_records, name)
        fields = [f.name for f in dataclasses.fields(record)]
        assert fields == [
            f[0] + "_" if f[0] == "from" else f[0] for f in body["fields"]
        ]


def test_each_list_of_values_has_its_values_in_order() -> None:
    for name, body in SCHEMA["enum"].items():
        values = getattr(owner_records, generator.values_name(name))
        assert values == tuple(body["values"])


def test_each_union_is_told_apart_by_its_tag() -> None:
    assert set(owner_records.UNIONS) == set(SCHEMA["union"])
    for name, body in SCHEMA["union"].items():
        tagged = owner_records.UNIONS[name]
        assert tagged.tag == body["tag"]
        assert {case: kind.__name__ for case, kind in tagged.cases.items()} == body[
            "cases"
        ]


def test_the_script_refuses_an_argument_it_does_not_know_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = tmp_path / "owner_records.py"
    kept.write_text("# kept\n", encoding="utf-8")
    monkeypatch.setattr(generator, "OUTPUT", kept)

    assert generator.main(["--chek"]) == 2
    assert kept.read_text(encoding="utf-8") == "# kept\n"


def test_a_case_of_a_union_carries_its_own_tag_without_being_told() -> None:
    for tagged in owner_records.UNIONS.values():
        for case, record in tagged.cases.items():
            field = next(
                f for f in dataclasses.fields(cast(Any, record)) if f.name == tagged.tag
            )
            assert field.default == case, record.__name__
