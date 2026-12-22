"""A made-up `llama-server`: a script that answers its health check on a socket.

What it does depends on the name of the model file it is given: `slow`
says it is loading for its first two answers, `never` always does, and
`broken` writes why and stops. Each start adds a line of what the server
was given to `starts` beside the model.
"""

import json
import sys
from pathlib import Path
from typing import Any

_SCRIPT = """\
#!{python} -I
import http.server, json, os, socketserver, sys
given = dict(zip(sys.argv[1::2], sys.argv[2::2]))
model = given["--model"]
with open(os.path.join(os.path.dirname(model), "starts"), "a") as starts:
    line = {{"pid": os.getpid(), "args": sys.argv[1:], "env": sorted(os.environ)}}
    starts.write(json.dumps(line) + "\\n")
print("made-up words", flush=True)
if "broken" in model:
    sys.exit("made-up weights are broken")
loading = {{"slow": 2, "never": 10**9}}.get(os.path.basename(model)[:-5], 0)
class Answers(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        global loading
        loading -= 1
        self.send_response(200 if loading < 0 and self.path == "/health" else 503)
        self.send_header("Content-Length", "0")
        self.end_headers()
    def address_string(self):
        return "socket"
socketserver.UnixStreamServer(given["--host"], Answers).serve_forever()
"""


def write_server(path: Path) -> Path:
    """Write the script as a program at the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_SCRIPT.format(python=sys.executable))
    path.chmod(0o700)
    return path


def starts(folder: Path) -> list[dict[str, Any]]:
    """Give what each start of a server on a model in this folder was given."""
    file = folder / "starts"
    if not file.exists():
        return []
    return [json.loads(line) for line in file.read_text().splitlines()]
