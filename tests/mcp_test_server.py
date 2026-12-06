"""A made-up MCP server for the session tests, told by its flags how to misbehave.

Run as `python3 -I mcp_test_server.py --revision modern|legacy [...]`. It
imports only the standard library. With `--log FILE` it writes every
message it reads to FILE, one line each, so a test can see what was sent.
All its data is made up.
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from typing import Any, TextIO, cast

MODERN = "2026-07-28"
LEGACY = "2025-11-25"
META_VERSION = "io.modelcontextprotocol/protocolVersion"


def _tool(name: str) -> dict[str, Any]:
    return {
        "name": name,
        "description": f"Made-up tool {name}.",
        "inputSchema": {"type": "object"},
    }


TOOLS = [_tool(f"tool_{place}") for place in range(5)]
# Pages of two. The second page's cursor is the empty text, on purpose.
PAGES: dict[str | None, tuple[int, str | None]] = {
    None: (0, ""),
    "": (2, "c2"),
    "c2": (4, None),
}


# A made-up question that asks you to confirm a call, of one choice.
FORM = {
    "method": "elicitation/create",
    "params": {
        "mode": "form",
        "message": "A made-up server asks: may it run this call?",
        "requestedSchema": {
            "type": "object",
            "properties": {
                "made_up_choice": {"type": "string", "enum": ["MADE_UP_ONCE"]}
            },
            "required": ["made_up_choice"],
        },
    },
}


def main() -> None:
    """Serve one client on standard input and output until its input ends."""
    options = _options()
    if options.ignore_term:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    # Open for the whole run and closed by the process's end, so no `with`.
    log = open(options.log, "a", encoding="utf-8") if options.log else None  # noqa: SIM115
    started: dict[str, object] = {"started": os.getpid()}
    if options.grandchild:
        # A child that holds the output pipe, as a server's helper might.
        helper = subprocess.Popen(  # noqa: S603 - this file's own Python, no shell
            [sys.executable, "-I", "-c", "import time; time.sleep(60)"]
        )
        started["grandchild"] = helper.pid
    if log is not None:
        log.write(json.dumps(started) + "\n")
        log.flush()
    _Server(options, log).run()


def _options() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--revision", choices=("modern", "legacy"), required=True)
    parser.add_argument("--log")
    parser.add_argument("--silent-discover", action="store_true")
    parser.add_argument("--unsupported")
    parser.add_argument("--discover-error", type=int)
    parser.add_argument("--offer-version")
    parser.add_argument("--exit-after", type=int)
    parser.add_argument("--garbage-line", action="store_true")
    parser.add_argument("--wrong-id", action="store_true")
    parser.add_argument("--ping-first", action="store_true")
    parser.add_argument("--input-required", type=int, default=0)
    parser.add_argument("--input-with-requests", action="store_true")
    parser.add_argument("--input-without-state", action="store_true")
    parser.add_argument("--unknown-result-type", action="store_true")
    parser.add_argument("--form", action="store_true")
    parser.add_argument("--form-without-state", action="store_true")
    parser.add_argument("--form-again", action="store_true")
    parser.add_argument("--form-as-list", action="store_true")
    parser.add_argument("--form-state-number", action="store_true")
    parser.add_argument("--stop-reading", action="store_true")
    parser.add_argument("--ignore-stdin-close", action="store_true")
    parser.add_argument("--ignore-term", action="store_true")
    parser.add_argument("--grandchild", action="store_true")
    parser.add_argument("--error-words")
    parser.add_argument("--exit-while-stuck", type=float)
    parser.add_argument("--deep-line", action="store_true")
    parser.add_argument("--unsavable-reply", action="store_true")
    parser.add_argument("--pad-reply-to", type=int)
    parser.add_argument("--hang-initialize", action="store_true")
    parser.add_argument("--endless-pages", action="store_true")
    parser.add_argument("--page-size", type=int, default=2)
    return parser.parse_args()


class _Server:
    def __init__(self, options: argparse.Namespace, log: TextIO | None) -> None:
        self.options = options
        self.log = log
        self.initialized = False
        self.calls = 0
        self.asked_input = 0
        self.late: object = None

    def run(self) -> None:
        if self.options.error_words:
            sys.stderr.write(self.options.error_words)
            sys.stderr.flush()
        for line in sys.stdin:
            message = cast(dict[str, Any], json.loads(line))
            if self.log is not None:
                self.log.write(line)
                self.log.flush()
            self.take(message)
            if self.options.stop_reading and self.opened():
                # A server that is stuck: it never reads its input again.
                time.sleep(self.options.exit_while_stuck or 60)
                if self.options.exit_while_stuck:
                    sys.stderr.write("made-up last words")
                    sys.stderr.flush()
                    os._exit(4)
        if self.options.ignore_stdin_close:
            time.sleep(60)

    def opened(self) -> bool:
        return self.initialized or self.options.revision == "modern"

    def take(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        if method is None:
            return
        params = cast(dict[str, Any], message.get("params", {}))
        if method == "notifications/initialized":
            self.initialized = True
            if self.options.ping_first:
                self.send({"jsonrpc": "2.0", "id": "s1", "method": "ping"})
                ask = {"jsonrpc": "2.0", "id": "s2", "method": "sampling/createMessage"}
                self.send({**ask, "params": {}})
            return
        if method.startswith("notifications/"):
            return
        self.answer(message["id"], method, params)

    def answer(self, request_id: object, method: str, params: dict[str, Any]) -> None:
        if method == "server/discover":
            self.discover(request_id)
        elif method == "initialize" and self.options.hang_initialize:
            return
        elif method == "initialize":
            offered = self.options.offer_version or LEGACY
            result: dict[str, Any] = {"protocolVersion": offered, "capabilities": {}}
            self.reply(request_id, {**result, "serverInfo": {"name": "made-up"}})
        elif not self.ready(params):
            self.error(request_id, -32602, "Not ready, or no _meta.")
        elif method == "tools/list":
            self.list_tools(request_id, params)
        elif method == "tools/call":
            self.call(request_id, params)
        else:
            self.error(request_id, -32601, "Method not found")

    def discover(self, request_id: object) -> None:
        if self.options.unsupported:
            data = {"supported": self.options.unsupported.split(","), "requested": "x"}
            error = {"code": -32022, "message": "Unsupported version", "data": data}
            self.send({"jsonrpc": "2.0", "id": request_id, "error": error})
        elif self.options.discover_error is not None:
            self.error(request_id, self.options.discover_error, "A made-up error.")
        elif self.options.revision == "modern":
            versions = {"resultType": "complete", "supportedVersions": [MODERN]}
            self.reply(request_id, {**versions, "capabilities": {"tools": {}}})
        elif not self.options.silent_discover:
            self.error(request_id, -32601, "Method not found")

    def ready(self, params: dict[str, Any]) -> bool:
        if self.options.revision == "legacy":
            return self.initialized
        meta = cast(dict[str, Any], params.get("_meta", {}))
        return meta.get(META_VERSION) == MODERN

    def list_tools(self, request_id: object, params: dict[str, Any]) -> None:
        if self.options.endless_pages:
            # Every page names a next one, and holds tools of new names.
            turn = int(params.get("cursor") or 0)
            size = self.options.page_size
            tools = [_tool(f"tool_{turn}_{place}") for place in range(size)]
            self.reply(request_id, {"tools": tools, "nextCursor": str(turn + 1)})
            return
        start, after = PAGES[params.get("cursor")]
        page: dict[str, Any] = {"tools": TOOLS[start : start + 2]}
        if after is not None:
            page["nextCursor"] = after
        self.reply(request_id, page)

    def call(self, request_id: object, params: dict[str, Any]) -> None:
        self.calls += 1
        if self.asks_input(request_id, params):
            return
        if self.options.unknown_result_type:
            self.reply(request_id, {"resultType": "something_new", "content": []})
            return
        if self.options.garbage_line:
            self.write_line("this line is not JSON")
        if self.options.wrong_id:
            wrong = {"content": [{"type": "text", "text": "wrong"}]}
            self.send({"jsonrpc": "2.0", "id": 9_999, "result": wrong})
        self.tool(request_id, params)
        if (
            self.options.exit_after is not None
            and self.calls >= self.options.exit_after
        ):
            sys.stdout.flush()
            os._exit(3)

    def asks_input(self, request_id: object, params: dict[str, Any]) -> bool:
        if self.options.form:
            return self.asks_form(request_id, params)
        if self.options.input_with_requests:
            asked: dict[str, Any] = {"name": {"method": "elicitation/create"}}
            self.reply(
                request_id, {"resultType": "input_required", "inputRequests": asked}
            )
            return True
        if self.options.input_without_state:
            self.reply(request_id, {"resultType": "input_required"})
            return True
        if self.asked_input >= self.options.input_required:
            return False
        expected = f"state-{self.asked_input}" if self.asked_input else None
        if params.get("requestState") != expected:
            self.error(request_id, -32602, "The request state was not sent back.")
            return True
        self.asked_input += 1
        state = f"state-{self.asked_input}"
        self.reply(request_id, {"resultType": "input_required", "requestState": state})
        return True

    def asks_form(self, request_id: object, params: dict[str, Any]) -> bool:
        # A call with answers runs, unless the server asks again after them.
        if "inputResponses" in params and not self.options.form_again:
            return False
        asked: object = (
            [FORM] if self.options.form_as_list else {"made_up_choice": FORM}
        )
        result: dict[str, Any] = {
            "resultType": "input_required",
            "inputRequests": asked,
        }
        if self.options.form_state_number:
            result["requestState"] = self.calls
        elif not self.options.form_without_state:
            result["requestState"] = f"made-up-state-{self.calls}"
        self.reply(request_id, result)
        return True

    def tool(self, request_id: object, params: dict[str, Any]) -> None:
        name = params.get("name")
        arguments = params.get("arguments")
        if self.late is not None:
            # The reply to a call the client stopped waiting for comes late,
            # just before the next call's.
            late = {"content": [{"type": "text", "text": "late"}]}
            self.reply(self.late, late)
            self.late = None
        if name == "slow":
            return
        if name == "late":
            self.late = request_id
        elif name == "fails":
            text = {"type": "text", "text": "A made-up failure."}
            self.reply(request_id, {"content": [text], "isError": True})
        elif name == "echo":
            text = {"type": "text", "text": json.dumps(arguments, sort_keys=True)}
            self.echo(request_id, {"content": [text]})
        else:
            self.error(request_id, -32602, f"Unknown tool: {name}")

    def echo(self, request_id: object, result: dict[str, Any]) -> None:
        if self.options.deep_line:
            # Valid JSON's start, nested deeper than a parser will go.
            self.write_line("[" * 100_000)
        if self.options.unsavable_reply:
            # A reply to this very call that Python reads but cannot save.
            unsavable = '{"content": [{"type": "text", "text": "x"}], "n": NaN}'
            reply_id = json.dumps(request_id)
            self.write_line(
                f'{{"jsonrpc": "2.0", "id": {reply_id}, "result": {unsavable}}}'
            )
        line = json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result})
        if self.options.pad_reply_to is not None:
            # JSON allows spaces after the value, so the line is still the
            # same message, of exactly this many bytes before its line break.
            line += " " * (self.options.pad_reply_to - len(line.encode()))
        self.write_line(line)

    def reply(self, request_id: object, result: dict[str, Any]) -> None:
        self.send({"jsonrpc": "2.0", "id": request_id, "result": result})

    def error(self, request_id: object, code: int, words: str) -> None:
        error = {"code": code, "message": words}
        self.send({"jsonrpc": "2.0", "id": request_id, "error": error})

    def send(self, message: dict[str, Any]) -> None:
        self.write_line(json.dumps(message))

    def write_line(self, line: str) -> None:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
