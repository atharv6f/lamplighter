"""The owner link's contract: its areas' files join into one, and clashes stop it."""

import json

import pytest

from scripts.owner_contract import CONTRACT, TABLES, WHOLE, joined, read_contract

JOBS = json.dumps({"method": {"job.list": {"kind": "read"}}})
CHATS = json.dumps({"method": {"session.list": {"kind": "read"}}})
SHARED = json.dumps({"protocol": 1, "record": {"Box": {"fields": []}}})


def test_the_areas_join_into_one_schema_in_the_order_given() -> None:
    schema = joined([CHATS, JOBS, SHARED])

    assert list(schema["method"]) == ["session.list", "job.list"]
    assert schema["record"] == {"Box": {"fields": []}}
    assert schema["protocol"] == 1
    # A section no file has is there and empty, so each reader finds it.
    assert schema["event"] == {}


def test_a_name_in_two_files_stops_the_script() -> None:
    with pytest.raises(SystemExit, match=r"job\.list is in the contract twice"):
        joined([JOBS, JOBS])


def test_what_holds_for_the_whole_link_stands_in_one_file() -> None:
    with pytest.raises(SystemExit, match="protocol is in the contract twice"):
        joined([SHARED, json.dumps({"protocol": 2})])


def test_a_name_twice_in_one_file_stops_the_script() -> None:
    # JSON's own reader keeps the last one, which would hide the first.
    with pytest.raises(SystemExit, match="Box is in the contract twice"):
        joined(['{"record": {"Box": {"doc": "One."}, "Box": {"doc": "Two."}}}'])


@pytest.mark.parametrize("text", ['{"records": {}}', '{"record": []}'])
def test_a_section_no_script_reads_stops_the_script(text: str) -> None:
    with pytest.raises(SystemExit, match="is not a section of the contract"):
        joined([text])


def test_the_whole_contract_has_every_section_from_every_file() -> None:
    schema = read_contract()

    assert set(schema) == {*TABLES, *WHOLE}
    assert all(schema[section] for section in TABLES)
    for file in CONTRACT.iterdir():
        for section, body in json.loads(file.read_text(encoding="utf-8")).items():
            whole = schema[section]
            assert whole == body if section in WHOLE else body.items() <= whole.items()
