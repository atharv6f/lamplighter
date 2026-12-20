"""Replay the app's recorded requests on the whole service, and name the wrong ones.

The trial app's `--record` writes every line it sends and gets, in the
format of `conversations/README.md`. This replays each line the app sent,
in order, on a fresh whole service (`serve_real.py`), with a new connection
at each `link.hello`, as the app opens one, and each request id made its
own to its connection. An answer that says the app
built a request the service cannot take is wrong: a refusal for a reason in
`WRONG`, no answer in time, or a connection the service ended. Any other
refusal, such as `no_such` for a record the fresh service lacks, is the
service's rules at work, not a malformed request.

    uv run python -m tests.owner_link.request_book recording.jsonl ...
    uv run python -m tests.owner_link.request_book a-folder-of-recordings

It prints each wrong answer with the call, where the request is in its
recording and the service's words, then how many answers of each kind
came, then each call the contract lists that no recording holds. It exits
1 when any answer was wrong, and 2 when the recordings hold no request.
"""

import argparse
import asyncio
import json
import shutil
import signal
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from lamplighter.adapters.owner_rpc import line_of
from lamplighter.adapters.stream_lines import read_line
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import FRAME_BYTES
from tests.owner_link.serve_real import READY
from tests.short_folder import short_folder

CONTRACT = Path(__file__).resolve().parents[2] / "contract" / "owner_link.json"
# The reasons that say the request itself was wrong: its shape or values,
# a call the service does not offer, or a request id used again for other
# params. `service_fault` is the service's own bug, which a test must see.
WRONG = frozenset(
    {"bad_request", "not_offered", "same_request_differs", "service_fault"}
)
ANSWERED = "answered"
NO_ANSWER = "no_answer"
ENDED = "connection_ended"
# Far longer than any answer takes, so only a hang reaches it.
WAIT_S = 10.0


@dataclass(frozen=True, slots=True)
class Request:
    """One line the app sent, and where it is in its recording."""

    place: str
    method: str
    line: JsonObject


@dataclass(frozen=True, slots=True)
class Answer:
    """What the service did with one request: `ANSWERED`, a reason, or neither."""

    request: Request
    outcome: str
    words: str = ""

    @property
    def wrong(self) -> bool:
        """Say whether the answer shows the app built a request it should not have."""
        return self.outcome in WRONG or self.outcome in (NO_ANSWER, ENDED)


def connections_of(path: Path) -> list[list[Request]]:
    """Give the requests the app sent in a recording, cut at each `link.hello`."""
    connections: list[list[Request]] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, text in enumerate(lines, start=1):
        recorded = json.loads(text)
        if recorded.get("from") != "client":
            continue
        line = recorded["line"]
        method = str(line.get("method"))
        if method == "link.hello" or not connections:
            connections.append([])
        connections[-1].append(Request(f"{path.name}:{number}", method, line))
    return connections


def outcome_of(answer: JsonObject) -> tuple[str, str]:
    """Give how the service answered a request, and its words if it refused."""
    error = answer.get("error")
    if not isinstance(error, dict):
        return ANSWERED, ""
    data = error.get("data")
    reason = data.get("reason") if isinstance(data, dict) else None
    return str(reason), str(error.get("message", ""))


async def _answer_to(
    request: Request, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> Answer:
    writer.write(line_of(request.line))
    await writer.drain()
    while True:
        line = await read_line(reader)
        if not line:
            return Answer(request, ENDED)
        message = json.loads(line)
        # A watch's own messages come between answers, with no id.
        if message.get("id") == request.line.get("id"):
            return Answer(request, *outcome_of(message))


async def replayed(socket: Path, connection: list[Request]) -> list[Answer]:
    """Send one connection's requests in order, each after the last is answered.

    Once a request goes unanswered or the connection ends, the rest of the
    connection is not sent, and is not counted.
    """
    try:
        reader, writer = await asyncio.open_unix_connection(socket, limit=FRAME_BYTES)
    except OSError:
        return [Answer(connection[0], ENDED, "The service took no connection.")]
    answers: list[Answer] = []
    try:
        for request in connection:
            try:
                answer = await asyncio.wait_for(
                    _answer_to(request, reader, writer), WAIT_S
                )
            except TimeoutError:
                answer = Answer(request, NO_ANSWER)
            except ConnectionError:
                answer = Answer(request, ENDED)
            answers.append(answer)
            if answer.outcome in (NO_ANSWER, ENDED):
                break
    finally:
        writer.close()
    return answers


def own_request_ids(connection: list[Request], number: int) -> list[Request]:
    """Give the connection's requests with each request id made its own.

    The trial app counts its request ids from one each time it draws a
    fixture, so two drawings send the same id for different acts, which the
    one service would refuse as `same_request_differs`. The connection's
    number is added to each id, so a request id sent twice within one
    connection is still the same id, as the app sent it.
    """
    owned: list[Request] = []
    for request in connection:
        params = request.line.get("params")
        if isinstance(params, dict) and isinstance(params.get("request_id"), str):
            params = {**params, "request_id": f"{params['request_id']}-{number}"}
            request = replace(request, line={**request.line, "params": params})
        owned.append(request)
    return owned


async def replayed_all(socket: Path, connections: list[list[Request]]) -> list[Answer]:
    """Replay every connection, one after another, on the one service."""
    answers: list[Answer] = []
    for number, connection in enumerate(connections, start=1):
        answers += await replayed(socket, own_request_ids(connection, number))
    return answers


def unrecorded(answers: Iterable[Answer]) -> list[str]:
    """Give each call the contract lists that no replayed request made."""
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    made = {answer.request.method for answer in answers}
    return sorted(set(contract["method"]) - made)


def report(answers: list[Answer]) -> list[str]:
    """Give the lines that say what the replay found."""
    lines = [
        f"WRONG {answer.request.method} at {answer.request.place}: "
        f"{answer.outcome}. {answer.words}".rstrip()
        for answer in answers
        if answer.wrong
    ]
    counts = Counter(answer.outcome for answer in answers)
    lines += [f"{count} {outcome}" for outcome, count in sorted(counts.items())]
    lines += [f"never sent: {method}" for method in unrecorded(answers)]
    return lines


def replayed_on_a_new_service(connections: list[list[Request]]) -> list[Answer]:
    """Serve a fresh whole service, replay the connections on it, then stop it.

    A service that does not stop cleanly is wrong too: its last answer is
    marked as the one before it ended.
    """
    folder = short_folder()
    process = subprocess.Popen(
        [sys.executable, "-m", "tests.owner_link.serve_real", str(folder)],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout is not None
        socket = folder / "store" / "service.sock"
        ready = process.stdout.readline().strip()
        if ready != READY.format(path=socket):
            raise RuntimeError(f"The service did not start. It printed: {ready}")
        answers = asyncio.run(replayed_all(socket, connections))
    finally:
        process.send_signal(signal.SIGTERM)
        code = process.wait(timeout=WAIT_S * 2)
        shutil.rmtree(folder, ignore_errors=True)
    if code != 0 and answers:
        answers[-1] = Answer(
            answers[-1].request, ENDED, f"The service ended with {code}."
        )
    return answers


def recordings_in(paths: list[Path]) -> list[Path]:
    """Give each file named, and each `.jsonl` file in each folder named, in order."""
    found: list[Path] = []
    for path in paths:
        found += sorted(path.glob("*.jsonl")) if path.is_dir() else [path]
    return found


def main(argv: list[str]) -> int:
    """Replay every recording named, print the report, and fail on a wrong answer."""
    parser = argparse.ArgumentParser(prog="request_book", description=__doc__)
    parser.add_argument("recordings", type=Path, nargs="+", help="files or folders")
    args = parser.parse_args(argv)
    connections = [
        connection
        for recording in recordings_in(args.recordings)
        for connection in connections_of(recording)
    ]
    # A book with nothing in it means the recording never happened, which
    # must not read as a pass.
    if not connections:
        print("The book holds no request.")
        return 2
    answers = replayed_on_a_new_service(connections)
    for line in report(answers):
        print(line)
    return 1 if any(answer.wrong for answer in answers) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
