"""The check drafter: what it is asked, and which of its answers are taken."""

import json
from typing import Any

import pytest

from lamplighter.adapters import ScriptedBreak, ScriptedReply
from lamplighter.core import (
    JobRunTools,
    check_draft_request,
    check_redraft_request,
    fold_reply,
    got_wrong_problem,
    read_check_draft,
)
from lamplighter.core.check_drafter import (
    DRAFT_CHECK,
    MAX_OUTPUT,
    DraftedCase,
    DraftedCheck,
    cases_problem,
    is_inner_path,
)
from lamplighter.ports import (
    MOST_SCRIPT_BYTES,
    CheckOutcome,
    Expected,
    Failure,
    JsonObject,
    PlantedCase,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    read_jobs_file,
)
from tests.check_draft_kit import (
    DRAFTED_CASES,
    USAGE,
    draft_reply,
    drafted_arguments,
    drafted_cases,
    played,
)
from tests.model_samples import PROFILE
from tests.planted_kit import TOTAL
from tests.schedule_kit import RUN_LIMITS

JOBS = (
    b'v = 1\nzone = "UTC"\n[[jobs]]\nid = "sums"\nevery_minutes = 30\n'
    b'brief = "Add up the made-up rows."\nconnector_tools = ["sheets__read"]\n'
)


TOOLS = JobRunTools(
    reading=("read_file", "sheets__read"),
    # Nothing is known of what `mail__send` takes: its account isn't connected.
    changing={"edit_file": ("path", "text"), "mail__send": (), "shell": ("command",)},
)


def job_of() -> Any:
    found = read_jobs_file(JOBS, RUN_LIMITS)
    assert not isinstance(found, Failure), found
    return found.jobs[0]


def read(reply: ScriptedReply | ScriptedBreak) -> DraftedCheck | Failure:
    return read_check_draft(fold_reply(played(reply)), TOOLS)


def with_call(arguments: JsonObject | None, name: str = DRAFT_CHECK) -> ScriptedReply:
    call = ToolCallPart(id="call-1", name=name, arguments=arguments)
    return ScriptedReply((call,), "tool_calls", USAGE)


def refused_with(found: object) -> str:
    assert isinstance(found, Failure), found
    assert (found.kind, found.source) == ("invalid_input", "check_drafter")
    return found.message


def test_the_drafter_is_shown_the_brief_and_tools_and_offered_one_tool() -> None:
    request = check_draft_request(job_of(), TOOLS, PROFILE)
    (message,) = request.messages
    (part,) = message.parts
    assert isinstance(part, TextPart)
    assert json.loads(part.text) == {
        "brief": "Add up the made-up rows.",
        "reading_tools": ["read_file", "sheets__read"],
        "changing_tools": {
            "edit_file": ["path", "text"],
            "mail__send": [],
            "shell": ["command"],
        },
    }
    assert [tool.name for tool in request.tools] == [DRAFT_CHECK]
    assert request.max_output == min(MAX_OUTPUT, PROFILE.max_output)


def test_a_redraft_answers_each_call_of_the_refused_reply_with_why() -> None:
    refused = fold_reply(played(draft_reply()))
    request = check_redraft_request(job_of(), TOOLS, PROFILE, refused, "Too few cases.")
    first = check_draft_request(job_of(), TOOLS, PROFILE)
    assert request.messages[:2] == (*first.messages, refused.message)
    (told,) = request.messages[2].parts
    assert told == ToolResultPart(
        call_id="call-1",
        text=f"Refused: Too few cases. Call {DRAFT_CHECK} again, keeping every rule.",
        is_error=True,
    )
    assert (request.tools, request.system) == (first.tools, first.system)


def test_a_redraft_of_a_reply_with_no_call_is_told_in_text() -> None:
    refused = fold_reply(played(ScriptedReply((TextPart(text="No."),), "end", USAGE)))
    request = check_redraft_request(job_of(), TOOLS, PROFILE, refused, "No call.")
    (told,) = request.messages[2].parts
    assert isinstance(told, TextPart) and told.text.startswith("Refused: No call.")


def test_a_whole_draft_is_read_with_its_cases_as_written() -> None:
    found = read(draft_reply())
    assert isinstance(found, DraftedCheck), found
    assert found.script == TOTAL.decode()
    assert [(case.name, case.expect) for case in found.cases][:2] == [
        ("off-by-one", "wrong"),
        ("wrong-column", "wrong"),
    ]
    assert found.cases[0].files == (("total.txt", "7"),)
    assert found.cases[3].files == ()


def test_a_failed_call_gives_its_own_failure() -> None:
    failure = Failure(kind="unavailable", effect="none", message="down", source="m")
    assert read(ScriptedBreak((), failure)) == failure


@pytest.mark.parametrize(
    ("reply", "words"),
    [
        (ScriptedReply((), "refused"), "The model refused"),
        (ScriptedReply((), "max_output"), "not whole"),
        (ScriptedReply((TextPart(text="Here it is."),), "end"), "it made: none"),
        (with_call({"script": "x"}, name="other"), "it made: other"),
        (with_call(None), "not valid JSON"),
        (with_call({"script": "x"}), "does not fit"),
    ],
)
def test_a_reply_that_is_not_one_whole_call_is_refused(
    reply: ScriptedReply, words: str
) -> None:
    assert words in refused_with(read(reply))


def test_a_script_too_long_or_with_hidden_text_is_refused() -> None:
    long = "\n\n" + "#" * (MOST_SCRIPT_BYTES + 1)
    assert "over" in refused_with(read(with_call(drafted_arguments(long.encode()))))
    hidden = "\n\nprint('ok\u202e')\n".encode()
    assert "would not show" in refused_with(read(with_call(drafted_arguments(hidden))))


def case(name: str, expect: Expected = "wrong", **more: Any) -> DraftedCase:
    fields: dict[str, Any] = {"changes": (), "reads": (), "files": ()} | more
    return DraftedCase(name=name, expect=expect, **fields)


def enough(*extra: DraftedCase) -> list[DraftedCase]:
    wrong = [case(f"wrong-{n}") for n in range(5)]
    right = [case(f"right-{n}", "right") for n in range(4)]
    return [*wrong, *right, *extra]


SHELL_CHANGE: JsonObject = {
    "tool": "shell",
    "arguments": {"command": "make total"},
    "happened": True,
    "is_error": False,
}
EDIT_CHANGE: JsonObject = {
    "tool": "edit_file",
    "arguments": {"path": "total.txt", "text": "6"},
    "happened": True,
    "is_error": False,
}


SHEET_READ: JsonObject = {"tool": "sheets__read", "worked": 1, "failed": 0}


def test_cases_enough_of_each_kind_with_plain_names_pass() -> None:
    assert cases_problem(enough(), TOOLS) is None
    sent = {**EDIT_CHANGE, "tool": "mail__send", "arguments": {"to": "made up"}}
    changes = (SHELL_CHANGE, EDIT_CHANGE, sent)
    # A command is in both lists of a run.
    reads = (SHEET_READ, {**SHEET_READ, "tool": "shell"})
    both = case("x", changes=changes, reads=reads)
    assert cases_problem(enough(both), TOOLS) is None


@pytest.mark.parametrize(
    ("more", "words"),
    [
        (
            {"changes": ({**EDIT_CHANGE, "tool": "sheets__read"},)},
            "x has sheets__read in changes, but it only reads",
        ),
        (
            {"reads": ({**SHEET_READ, "tool": "edit_file"},)},
            "x has edit_file in reads, but it changes things",
        ),
        (
            {"reads": ({**SHEET_READ, "tool": "shell"},)},
            "x has shell in reads and not in changes",
        ),
        (
            {"reads": ({**SHEET_READ, "tool": "sheets_search"},)},
            "x names the tool 'sheets_search', which is in neither list of tools.",
        ),
        (
            {"changes": ({**EDIT_CHANGE, "tool": "save_sheet"},)},
            "x names the tool 'save_sheet', which is in neither list of tools.",
        ),
    ],
)
def test_a_case_that_no_run_of_the_job_could_be_is_refused(
    more: dict[str, Any], words: str
) -> None:
    problem = cases_problem(enough(case("x", **more)), TOOLS)
    assert problem is not None and words in problem, problem


def test_every_case_that_breaks_a_rule_is_named_at_once() -> None:
    bad = [case(name, files=(("a.txt", "a\u200bb"),)) for name in ("x", "y")]
    problem = cases_problem(enough(*bad), TOOLS)
    assert problem is not None
    assert "a.txt of x holds" in problem and "a.txt of y holds" in problem


@pytest.mark.parametrize(
    ("cases", "words"),
    [
        (enough()[1:], "at least 5 wrong cases and 4 right ones; it has 4 and 4"),
        (enough()[:-1], "it has 5 and 3"),
        (enough(case("Bad Name")), "'Bad Name' is not"),
        (enough(case("wrong-0")), "same name"),
        (
            enough(case("x", files=(("a.txt", "1"), ("a.txt", "2")))),
            "names one file twice",
        ),
        (
            enough(case("x", files=(("a", "1"), ("a/b", "2")))),
            "names a as a file and a folder",
        ),
        (enough(case("x", files=(("../a", "1"),))), "not a path inside"),
        (
            enough(case("x", changes=({**SHELL_CHANGE, "arguments": {}},))),
            "A call of shell in x has no command in its arguments.",
        ),
        (
            enough(case("x", changes=({**EDIT_CHANGE, "arguments": {"file": "a"}},))),
            "x calls edit_file with 'file', which it does not take. It takes path,"
            " text.",
        ),
        (enough(case("x", files=(("a", "b\u202ec"),))), "The file a of x holds"),
    ],
)
def test_cases_that_break_a_rule_say_which(
    cases: list[DraftedCase], words: str
) -> None:
    problem = cases_problem(cases, TOOLS)
    assert problem is not None and words in problem, problem


def test_a_case_s_name_is_spelled_as_a_name_is_and_the_draft_kept() -> None:
    cases = drafted_cases({**DRAFTED_CASES, "Wrong_total  of_two": ("wrong", "5")})
    drafted = read(with_call(drafted_arguments(cases=cases)))
    assert isinstance(drafted, DraftedCheck), drafted
    assert drafted.cases[-1].name == "wrong-total-of-two"
    # Two names spelled the same way are still one name used twice.
    cases = drafted_cases(
        {**DRAFTED_CASES, "a_b": ("wrong", "5"), "a-b": ("wrong", "5")}
    )
    refused = refused_with(read(with_call(drafted_arguments(cases=cases))))
    assert "Two cases have the same name." in refused


def test_the_cases_rules_apply_to_a_whole_reply() -> None:
    cases = drafted_cases({**DRAFTED_CASES, "right-again": ("wrong", "5")})
    arguments = drafted_arguments(cases=cases)
    assert "it has 6 and 3" in refused_with(read(with_call(arguments)))


@pytest.mark.parametrize(
    ("path", "inner"),
    [
        ("total.txt", True),
        ("out/total.txt", True),
        ("/etc/passwd", False),
        ("../total.txt", False),
        ("out/../../x", False),
        ("./total.txt", False),
        ("out//x", False),
        ("out/", False),
        ("a\\b", False),
        ("a\nb", False),
        ("a\u202eb", False),
    ],
)
def test_only_a_plain_path_inside_the_folder_is_inner(path: str, inner: bool) -> None:
    assert is_inner_path(path) is inner


def test_a_tried_check_names_each_case_it_got_wrong_with_what_it_said() -> None:
    def case(name: str, expect: Expected, outcome: CheckOutcome) -> PlantedCase:
        return PlantedCase(case=name, expect=expect, outcome=outcome)

    said = {
        "off-by-one": "made-up: 7 is not 6",
        "right-total": "made-up: it holds 6",
        "missing": "made-up: it holds 6",
        # A right case the check could not judge was not passed either.
        "right-again": "The check ended with exit code 2.\nmade-up trace",
    }
    caught = case("off-by-one", "wrong", "fail")
    passed = case("right-total", "right", "pass")
    assert got_wrong_problem([caught, passed], said) is None
    missed = case("missing", "wrong", "pass")
    unjudged = case("right-again", "right", "unknown")
    found = got_wrong_problem([caught, passed, missed, unjudged], said)
    assert found == (
        "Tried on its planted cases, the check got these wrong:\n"
        "- missing is wrong, but the check passed it: made-up: it holds 6\n"
        "- right-again is right, but the check broke: The check ended with exit"
        " code 2.\nmade-up trace\n"
        "Mend what is wrong, keeping each case's expect true to the brief."
    )


def test_a_long_print_of_a_check_is_cut_for_the_model() -> None:
    missed = PlantedCase(case="missing", expect="wrong", outcome="pass")
    found = got_wrong_problem([missed], {"missing": "a" * 501})
    assert found is not None and f": {'a' * 500} (cut)\n" in found


@pytest.mark.parametrize(
    ("written", "verifies", "script"),
    [
        ("print(1)\n", False, "#!/usr/bin/env python3\nprint(1)\n"),
        ("#!/usr/bin/python\nprint(1)\n", False, "#!/usr/bin/env python3\nprint(1)\n"),
        (
            "print(1)\n",
            True,
            "#!/usr/bin/env python3\n# strength: verifies\nprint(1)\n",
        ),
    ],
)
def test_the_lines_that_say_how_a_script_is_run_and_what_it_proves_are_put_first(
    written: str, verifies: bool, script: str
) -> None:
    given = drafted_arguments(script=written, verifies=verifies)
    found = read(with_call(given))
    assert isinstance(found, DraftedCheck) and found.script == script
