"""The model's stand-in in a stretch: each request gets the step its tag names.

A run's message holds its tag, such as `[m7]` or `[job-2]`, at the start of
a line, and the turn of that tag is the script. The count of replies made
since that message says which step comes next: each step is a reply of tool
calls, and the turn's text ends it. So the reply is a function of the
request, and a request asked again after a kill gets the same one.

When the service joins several of your messages into one, the last tag
among them picks the turn, and the other tagged ones' turns are not
played. A message of yours with no tag, such as a wrong code typed for a
question or a yes typed after it closed, has no turn of its own: alone,
it gets the text `Done.`, so its run still ends. The stand-in never
compacts: the stretch's texts are far below the model's window.

A job runs on the same brief at each time it is due, so each run's calls
are made its own: their ids and arguments carry the digits of the run's
due time in its zone, and a repair's attempt. A kill does not change
either. Two runs share a local time only at a fall back of the clocks,
which no stretch from its start in March reaches.
"""

import re

from lamplighter.adapters import ScriptedReply
from lamplighter.core.look_ending import END_LOOK, MOST_FINDINGS
from lamplighter.ports import (
    JsonObject,
    JsonValue,
    Message,
    ModelRequest,
    TextPart,
    ToolCallPart,
)
from tests.kill_kit import HARNESS_NOTE
from tests.kill_scenarios import calls, text
from tests.model_by_request import Choose, check_request
from tests.sim.stretch import Call, Stretch, mail_id

_TAG = re.compile(r"^\[([a-z0-9-]+)\] ", re.MULTILINE)
# The answer to a message of yours that has no turn.
UNPLANNED = "Done."
# The job run's first line, and a repair's, as the service writes them.
_DUE = re.compile(r"due (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) ")
_REPAIR = re.compile(r"^\[Repair (\d+) of ", re.MULTILINE)
# A job run's digits: its due time's twelve, then its attempt's one.
RUN_DIGITS = 13


def choose_for(stretch: Stretch) -> Choose:
    """Give the stand-in's choice of reply for each request of the stretch's runs."""
    turns = {turn.tag: turn for turn in stretch.turns}

    def choose(request: ModelRequest) -> ScriptedReply:
        check_request(request)
        said, tag, replies = _run_message(request)
        if any(tool.name == END_LOOK for tool in request.tools):
            return _of_a_look(stretch, said, replies)
        if tag is None:
            return text(UNPLANNED)
        turn = turns[tag]
        if replies >= len(turn.steps):
            return text(turn.text)
        run_digits = _run_digits(said)
        return calls(*(_part(call, run_digits) for call in turn.steps[replies]))

    return choose


def _of_a_look(stretch: Stretch, said: str, replies: int) -> ScriptedReply:
    # It says at once what it found in the messages it was given, and then stops.
    assert stretch.check is not None, said
    if replies > 0:
        return text(UNPLANNED)
    # What it was told already names messages of earlier looks, after this line.
    line = said.partition("Nobody is watching")[0]
    given = [
        (mail_id(number), count)
        for number, count in enumerate(stretch.check.finds)
        if mail_id(number) in line
    ]
    found = [_finding(f"{name}{n}", n) for name, count in given for n in range(count)]
    said_so: JsonObject = {
        "ending": "done" if found else "nothing_new",
        "headline": "A made-up look",
        "findings": list[JsonValue](found[:MOST_FINDINGS]),
    }
    # The digits of its time and of its messages make the call its own.
    call_id = "look-" + "".join(name for name, _ in given) + str(_run_digits(said))
    return calls(ToolCallPart(call_id, END_LOOK, said_so))


def _finding(name: str, place: int) -> JsonObject:
    question: JsonObject = {"text": "Which day?", "answers": ["Mon", "Tue"]}
    return {
        "topic": 0,
        "headline": f"Made-up news {name}",
        "words": "A made-up line of it.",
        "user_must": "",
        "otherwise": "",
        **({"question": question} if place == 1 else {}),
    }


def turn_step(request: ModelRequest) -> tuple[str, int] | None:
    """Give the tag of the turn a request is for and its step, or None with no tag.

    The step counts the replies made since the run's message, so the text
    reply is the step past the turn's last reply of calls.
    """
    _, tag, replies = _run_message(request)
    return None if tag is None else (tag, replies)


def call_id_of(stretch: Stretch, tool: str, arguments: JsonObject) -> str | None:
    """Give the id of the stretch's call that a tool's call is a play of, or None.

    A job's run plays each call with the run's digits joined to its
    arguments, so the call is found by its arguments with those digits.
    """
    for turn in stretch.turns:
        for step in turn.steps:
            for call in step:
                if call.tool == tool and _played_as(call.arguments, arguments):
                    return call.call_id
    return None


def _played_as(arguments: JsonObject, played: JsonObject) -> bool:
    if played == arguments:
        return True
    if not arguments or set(played) != set(arguments):
        return False
    first = next(iter(arguments))
    digits = _digits_of(arguments[first], played[first])
    own = {key: _own_value(value, digits) for key, value in arguments.items()}
    return played == own


def _digits_of(value: JsonValue, played: JsonValue) -> str:
    # The digits a play joined to a value, or no digits when it is no play
    # of the value, which the check of every value then refuses. A number's
    # play is the number and its digits, all of them, so it is told by
    # their count: 1 and 12 both start the play of 12.
    text, own = str(value), str(played)
    joined = text if isinstance(value, int) else f"{text}-"
    digits = own[len(joined) :]
    whole = own.startswith(joined) and digits.isdigit()
    return digits if whole and len(digits) == RUN_DIGITS else ""


def _run_message(request: ModelRequest) -> tuple[str, str | None, int]:
    # The latest message with words of yours, its last tag or None, and the
    # count of replies made since. A message of tool results, or one with
    # only notes of the harness, has none.
    messages = request.messages
    for place in range(len(messages) - 1, -1, -1):
        # A reply's text begins with its tag too, so only your side counts.
        said = _yours(messages[place]) if messages[place].role == "user" else ""
        if said:
            tags = _TAG.findall(said)
            later = messages[place + 1 :]
            replies = sum(1 for message in later if message.role == "assistant")
            return said, tags[-1] if tags else None, replies
    raise AssertionError("a request holds a run's message")


def _yours(message: Message) -> str:
    return "\n".join(
        part.text
        for part in message.parts
        if isinstance(part, TextPart) and not part.text.startswith(HARNESS_NOTE)
    )


def _run_digits(said: str) -> str | None:
    # The digits of a job run's due time and of its attempt, 0 for the
    # job's own run, or None for your message, whose turn is played once.
    due = _DUE.search(said)
    if due is None:
        return None
    repair = _REPAIR.search(said)
    attempt = repair.group(1) if repair else "0"
    return re.sub(r"\D", "", due.group(1)) + attempt


def _part(call: Call, run_digits: str | None) -> ToolCallPart:
    if run_digits is None:
        return ToolCallPart(id=call.call_id, name=call.tool, arguments=call.arguments)
    return ToolCallPart(
        id=f"{call.call_id}-{run_digits}",
        name=call.tool,
        arguments={
            key: _own_value(value, run_digits) for key, value in call.arguments.items()
        },
    )


def _own_value(value: JsonValue, run_digits: str) -> JsonValue:
    # The run's digits joined to each value: an integer stays an integer,
    # since the tool's schema asks for one. The digits are always
    # RUN_DIGITS, so no two joined values meet.
    if isinstance(value, int):
        return int(f"{value}{run_digits}")
    return f"{value}-{run_digits}"
