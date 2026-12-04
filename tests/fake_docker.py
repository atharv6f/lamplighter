"""A made-up `docker` program for tests: it notes each call and answers by rules.

The runner gives a Docker command only `HOME`, so the program finds its
rules and its notes in that folder.
"""

import json
import sys
from pathlib import Path

from lamplighter.adapters.browser.docker_runner import DockerRunner
from lamplighter.adapters.system_clock import SystemClock

# Each rule is [the first words, the exit code, the output]. The first rule
# whose words start the call answers it, and a call no rule answers exits 0.
_PROGRAM = """#!{python}
import json, os, sys
home = os.environ["HOME"]
words = sys.argv[1:]
with open(os.path.join(home, "calls.jsonl"), "a") as notes:
    notes.write(json.dumps({{"words": words, "env": dict(os.environ)}}) + "\\n")
with open(os.path.join(home, "rules.json")) as rules:
    for start, code, output in json.load(rules):
        if words[: len(start)] == start:
            sys.stdout.write(output)
            sys.stderr.write("made-up error" if code else "")
            sys.exit(code)
"""


def fake_docker(home: Path, rules: list[tuple[list[str], int, str]]) -> DockerRunner:
    """Write the program and its rules into `home`, and give a runner of it."""
    program = home / "docker"
    program.write_text(_PROGRAM.format(python=sys.executable))
    program.chmod(0o755)
    (home / "rules.json").write_text(json.dumps(rules))
    return DockerRunner(str(program), str(home), SystemClock(), 20)


def calls(home: Path) -> list[list[str]]:
    """Give the words of each call the program has had, in order."""
    notes = home / "calls.jsonl"
    if not notes.exists():
        return []
    return [json.loads(line)["words"] for line in notes.read_text().splitlines()]


def environments(home: Path) -> list[dict[str, str]]:
    """Give the environment each call had."""
    notes = (home / "calls.jsonl").read_text().splitlines()
    return [json.loads(line)["env"] for line in notes]
