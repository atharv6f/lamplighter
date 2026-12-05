"""The replay's child on a made-up model, so the default run tests its kills offline.

Run as `python -m tests.replay_scripted_child FOLDER REPORT KILL`, as the
real child is run. It keeps the real child's settings and spec, from
`trial.toml`, with a made-up model in the place of each of its models.
The model answers each request by how far its run is, so a process
started after a kill gets the same replies the killed one would have:
each request's tools in turn, one call a reply, then "Done.".
"""

import asyncio
import sys
from pathlib import Path

from lamplighter.adapters import ScriptedBreak, ScriptedReply, SystemClock
from lamplighter.app.config import load_config
from lamplighter.ports import JsonObject, ModelRequest, TextPart, ToolCallPart
from tests.crash.child import Reporter
from tests.kill_scenarios import calls, text
from tests.live.replay_child import REQUESTS, SETTINGS, Brain, carry_on, kill_of
from tests.live.replay_world import OFFERED
from tests.model_by_request import ModelByRequest

# Each request's calls, in order, as the tool and its arguments.
CALLS: tuple[tuple[tuple[str, JsonObject], ...], ...] = (
    (
        ("note", {"n": 7}),
        ("put", {"name": "shopping", "text": "mint tea"}),
    ),
    (
        ("put", {"name": "meeting", "text": "Tuesday at 10"}),
        ("post", {"to": "team", "text": "The meeting is Tuesday at 10."}),
    ),
    (
        ("note", {"n": 3}),
        ("launch", {"what": "kite"}),
        ("post", {"to": "family", "text": "The kite is up."}),
    ),
    (
        ("put", {"name": "plants", "text": "water the fern"}),
        ("note", {"n": 12}),
    ),
    (
        ("launch", {"what": "balloon"}),
        ("post", {"to": "team", "text": "The balloon is up."}),
    ),
    (
        ("note", {"n": 5}),
        ("put", {"name": "books", "text": "return two"}),
        ("post", {"to": "family", "text": "Two books go back."}),
    ),
    (
        ("put", {"name": "bakery", "text": "rye loaf"}),
        ("launch", {"what": "glider"}),
    ),
    (
        ("note", {"n": 21}),
        ("post", {"to": "team", "text": "Twenty one noted."}),
    ),
    (
        ("launch", {"what": "boat"}),
        ("note", {"n": 8}),
        ("put", {"name": "harbour", "text": "boat out"}),
        ("post", {"to": "family", "text": "The boat is out."}),
    ),
    (
        ("put", {"name": "garden", "text": "rake leaves"}),
        ("post", {"to": "team", "text": "Leaves today."}),
    ),
    (
        ("note", {"n": 44}),
        ("launch", {"what": "drone"}),
    ),
    (
        ("put", {"name": "dinner", "text": "lentil soup"}),
        ("note", {"n": 2}),
        ("post", {"to": "family", "text": "Soup tonight."}),
    ),
    (
        ("launch", {"what": "lantern"}),
        ("put", {"name": "evening", "text": "lantern lit"}),
    ),
    (
        ("note", {"n": 9}),
        ("post", {"to": "team", "text": "Nine noted."}),
    ),
    (
        ("put", {"name": "trip", "text": "pack the tent"}),
        ("launch", {"what": "canoe"}),
        ("post", {"to": "family", "text": "The canoe is out."}),
    ),
)


def reply(request: ModelRequest) -> ScriptedReply | ScriptedBreak:
    """Give the next call of the request the run is on, or "Done." after the last.

    Raises AssertionError for a request that offers more than the world's
    four tools, so the child fails when the spec offers others.
    """
    offered = sorted(tool.name for tool in request.tools)
    assert offered == list(OFFERED), f"the request offers {offered}"
    asked, turns = _where(request)
    script = CALLS[asked]
    if turns >= len(script):
        return text("Done.")
    tool, arguments = script[turns]
    return calls(ToolCallPart(id=f"r{asked}-{turns}", name=tool, arguments=arguments))


def _where(request: ModelRequest) -> tuple[int, int]:
    # The last request named in a message of yours, and how many replies
    # came after it.
    asked, turns = 0, 0
    for message in request.messages:
        said = [p.text for p in message.parts if isinstance(p, TextPart)]
        found = [n for n, (_, ask) in enumerate(REQUESTS) for t in said if ask in t]
        if message.role == "user" and found:
            asked, turns = found[-1], 0
        elif message.role == "assistant":
            turns += 1
    return asked, turns


def main() -> None:
    """Carry the session on with the made-up model, until killed or idle."""
    folder, report_path, kill_text = sys.argv[1:4]
    kill = kill_of(kill_text)
    config = load_config(SETTINGS)
    models = {
        entry.name: ModelByRequest(reply, profile=entry.profile)
        for entry in config.models
    }
    report = Reporter(Path(report_path))
    clock = SystemClock()
    asyncio.run(carry_on(Path(folder), kill, report, Brain(config, models), clock))


if __name__ == "__main__":
    main()
