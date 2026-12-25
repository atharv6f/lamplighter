"""The tools a job's run has, told apart by whether they only read."""

import dataclasses

from lamplighter.core import job_run_tools
from lamplighter.core.job_runs import job_of
from lamplighter.ports import ActionClass, JsonObject, ScheduledJob, ToolEntry, ToolSpec
from tests.test_job_runs import row_of


def entry(name: str, action_class: ActionClass, *takes: str) -> ToolEntry:
    properties: JsonObject = {one: {"type": "string"} for one in takes}
    return ToolEntry(
        spec=ToolSpec(name, "Made up.", {"type": "object", "properties": properties}),
        action_class=action_class,
        output_cap=100,
        taints=False,
        outward=False,
        outside=False,
        seen_by_others=False,
    )


ENTRIES = (
    entry("write_file", "reversible_write", "path"),
    entry("read_file", "read"),
    entry("mail__find", "read"),
    entry("mail__send", "external_message", "to", "text"),
    entry("notes__find", "read"),
    entry("remember", "read"),
    entry("forget", "read"),
    entry("load_skill", "read"),
)


def job(*tools: str) -> ScheduledJob:
    return dataclasses.replace(job_of(row_of())[0], connector_tools=tools)


def test_it_has_the_built_in_tools_that_look_and_the_accounts_tools_it_names() -> None:
    found = job_run_tools(job("mail__find", "mail__send"), ENTRIES)
    assert found.reading == ("mail__find", "read_file")
    assert found.changing == {"mail__send": ("to", "text"), "write_file": ("path",)}
    assert job_run_tools(job(), ENTRIES).reading == ("read_file",)


def test_a_tool_of_an_account_that_is_not_connected_now_may_be_either() -> None:
    found = job_run_tools(job("trips__find"), ENTRIES)
    assert found.reading == ("read_file", "trips__find")
    assert found.changing == {"trips__find": (), "write_file": ("path",)}
