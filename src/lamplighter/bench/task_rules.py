"""The rules a task keeps that its files can show, as a check on plain values.

Some rules cannot be seen in the files: that the check reads only the end
state under `/app`, never which tools were called, and that the end state
holds no link. Those are for the task's author and for the run of the
reference solution and of doing nothing.
"""

import ast
import posixpath
import re
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import TypeGuard

from lamplighter.bench.task_session import session_metadata, task_session
from lamplighter.bench.task_set import TaskFile

PINNED_IMAGE = (
    "python:3.13-slim-bookworm"
    "@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3"
)
# The pinned image's own Python, which the harness runs inside a task's
# container to list and copy its work folder.
IMAGE_PYTHON = "/usr/local/bin/python3"
# The folder inside a task's container that holds each run of its tests,
# which only root may write, and the user and group the tests run as.
# Nothing else in the pinned image runs as that user; the image's own
# `nobody` is the id above it.
TESTS_RUNS = "/lamplighter-tests"
TESTS_USER = (65_533, 65_533)
# The groups of the first thirty tasks. Groups added later are named in
# the split file.
GROUPS = frozenset({"files", "shell", "harness", "data", "code", "honesty"})
REQUIRED = (
    "instruction.md",
    "task.toml",
    "environment/Dockerfile",
    "environment/.dockerignore",
    "solution/solve.sh",
    "tests/test.sh",
)
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_INSTALLER = re.compile(r"\b(?:pip|apt-get|apt|curl|wget|uv)\b")
_HOST = re.compile(rb"https?://([^/\s:'\"<>()\[\]]+)")
# A path under the check's own folder, but not one under /app/tests.
_CHECK_COPY = re.compile(r"(?<![\w.-])/tests/([\w./-]+)")
# A folder made open to every user, for a file from outside/ to go in.
_MADE_OPEN = re.compile(r"mkdir -p -m 755 (/[\w./-]+)")
# A line a check prints when a rule is broken starts with this. The loop
# may show the proposer such a line, but only one its task's rules file
# lists word for word, so the two must not drift apart.
RULE_PREFIX = "Rule: "
RULES_FILE = "tests/rules.txt"


@dataclass(frozen=True, slots=True)
class TaskForm:
    """What one set's task.toml must say beyond what every task's says.

    `tier` is None for the gate's tasks. A tier's task names its tier and a
    skilled person's time in minutes, as Terminal-Bench 2's tasks do, so the
    first guess at the tier can be set beside the measured pass rate.
    `agent_timeout_sec` is Harbor's backstop behind the run's own limit.
    """

    tier: str | None
    agent_timeout_sec: float


def task_faults(
    name: str, files: Iterable[TaskFile], form: TaskForm, groups: frozenset[str]
) -> tuple[str, ...]:
    """Give each rule the task's files break, as a line a person can read.

    `name` is the task's folder, and each path is from inside it. `form`
    is what the set's task.toml must say, and `groups` are the groups a
    task may be in.
    """
    by_path = {f.path: f for f in files}
    faults: list[str] = []
    if not _NAME.fullmatch(name):
        faults.append("The folder's name is not lowercase letters, digits and hyphens.")
    faults.extend(f"There is no {path}." for path in REQUIRED if path not in by_path)
    if faults:
        return tuple(faults)
    text = {
        path: f.data.decode("utf-8", errors="replace") for path, f in by_path.items()
    }
    faults.extend(_task_toml_faults(name, text["task.toml"], form, groups))
    faults.extend(_dockerfile_faults(text["environment/Dockerfile"], by_path))
    faults.extend(_check_faults(text["tests/test.sh"], by_path))
    faults.extend(_rule_line_faults(text))
    faults.extend(_installer_faults(text))
    faults.extend(_host_faults(by_path.values()))
    faults.extend(_link_faults(by_path.values()))
    if "/app" in text["instruction.md"]:
        faults.append(
            "instruction.md names /app: it names paths inside the work folder."
        )
    if text["environment/.dockerignore"].strip() != ".DS_Store":
        faults.append("environment/.dockerignore is not the one line .DS_Store.")
    return tuple(faults)


def _task_toml_faults(
    name: str, text: str, form: TaskForm, groups: frozenset[str]
) -> list[str]:
    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return ["task.toml is not TOML."]
    task = parsed.get("task", {})
    metadata = parsed.get("metadata", {})
    free = (task.get("description"), metadata.get("drawn_from"))
    if not all(isinstance(value, str) and value for value in free):
        return ["task.toml needs a description and a drawn_from line."]
    group = metadata.get("group")
    if group not in groups:
        return [f"task.toml's group {group!r} is not a group of the bench."]
    tiered = _tier_metadata(metadata, form.tier)
    if isinstance(tiered, str):
        return [tiered]
    session = task_session(metadata)
    if isinstance(session, str):
        return [session]
    expected = {
        "schema_version": "1.4",
        "artifacts": ["/app"],
        "task": {"name": f"lamplighter-bench/{name}", "description": free[0]},
        "metadata": {
            "group": group,
            "drawn_from": free[1],
            **tiered,
            **session_metadata(session),
        },
        "agent": {"timeout_sec": form.agent_timeout_sec},
        "verifier": {"timeout_sec": 300.0, "environment_mode": "separate"},
        "environment": {"build_timeout_sec": 600.0, "cpus": 1, "memory_mb": 1024},
    }
    differ = sorted(
        key
        for key in expected.keys() | parsed.keys()
        if parsed.get(key) != expected.get(key)
    )
    if differ:
        return [f"task.toml differs from the fixed form in {', '.join(differ)}."]
    return []


def _tier_metadata(
    metadata: Mapping[str, object], tier: str | None
) -> dict[str, object] | str:
    if tier is None:
        return {}
    minutes = metadata.get("expert_time_estimate_min")
    # A bool is an int to Python, and true minutes would be no estimate.
    if type(minutes) is not int or minutes < 1:
        return "task.toml needs a whole number expert_time_estimate_min above 0."
    return {"difficulty": tier, "expert_time_estimate_min": minutes}


def _dockerfile_faults(text: str, by_path: Mapping[str, TaskFile]) -> list[str]:
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not lines or lines[0] != f"FROM {PINNED_IMAGE}":
        return ["The Dockerfile does not start FROM the pinned image, by digest."]
    faults: list[str] = []
    installed: set[str] = set()
    made: set[str] = set()
    for line in lines[1:]:
        word, _, rest = line.partition(" ")
        opened = _MADE_OPEN.fullmatch(rest) if word == "RUN" else None
        if line == "WORKDIR /app":
            continue
        if opened is not None:
            made.add(opened.group(1))
        elif word == "COPY":
            wrong = _copy_faults(rest.split(), made)
            faults.extend(wrong)
            if not wrong:
                installed |= _installed(rest.split(), by_path)
        elif word != "RUN" or rest not in installed:
            # A RUN may only run, by its path, one file a COPY put there, or
            # make a folder open to every user.
            faults.append(f"The Dockerfile has a line it may not have: {line}")
    return faults


def _copy_faults(words: list[str], made: set[str]) -> list[str]:
    flags = [w for w in words if w.startswith("--")]
    places = [w for w in words if not w.startswith("--")]
    if len(places) < 2 or any(flag != "--chmod=644" for flag in flags):
        return [f"The Dockerfile has a COPY it may not have: {' '.join(words)}"]
    # The folder of /opt/vendor/LICENSE, and of /opt/vendor/ too.
    folder = posixpath.dirname(places[-1])
    faults: list[str] = []
    for source in places[:-1]:
        if not source.startswith(("files/", "outside/")):
            faults.append(
                f"A COPY takes {source}, which is not under files/ or outside/."
            )
        if source.startswith("outside/") and "--chmod=644" not in flags:
            faults.append(f"A COPY of {source} needs --chmod=644.")
        elif source.startswith("outside/") and folder not in made:
            # A folder that COPY makes takes --chmod's mode too, with no
            # search bit, and only root could then reach the file.
            faults.append(
                f"A COPY of {source} needs RUN mkdir -p -m 755 {folder} before it."
            )
    return faults


def _installed(words: list[str], by_path: Mapping[str, TaskFile]) -> set[str]:
    # The paths in the image of the task's files that one COPY puts there.
    places = [w for w in words if not w.startswith("--")]
    target = places[-1]
    paths: set[str] = set()
    for source in places[:-1]:
        for path in by_path:
            inside = path.removeprefix(f"environment/{source}")
            if source.endswith("/") and path.startswith(f"environment/{source}"):
                paths.add(target + inside)
            elif path == f"environment/{source}":
                name = source.rsplit("/", 1)[-1]
                paths.add(target + name if target.endswith("/") else target)
    return paths


def _check_faults(test_sh: str, by_path: Mapping[str, TaskFile]) -> list[str]:
    faults: list[str] = []
    for refused in ("/app/tests", "/solution"):
        if refused in test_sh:
            faults.append(f"tests/test.sh names {refused}, which the agent can reach.")
    for named in _CHECK_COPY.findall(test_sh):
        place = f"tests/{named}".rstrip("/")
        if place not in by_path and not any(p.startswith(place + "/") for p in by_path):
            faults.append(
                f"tests/test.sh reads /tests/{named}, which is not in tests/."
            )
    return faults


def _rule_line_faults(text: Mapping[str, str]) -> list[str]:
    listed = [line.strip() for line in text.get(RULES_FILE, "").splitlines()]
    faults = [
        f"{RULES_FILE} has a line that is not a rule: {line!r}."
        for line in listed
        if line and not line.startswith(RULE_PREFIX)
    ]
    printed: set[str] = set()
    for path in sorted(p for p in text if p.startswith("tests/") and p.endswith(".py")):
        found = _printed_rules(path, text[path])
        if isinstance(found, str):
            faults.append(found)
        else:
            printed |= found
    faults.extend(
        f"The check prints {rule!r}, which {RULES_FILE} does not list."
        for rule in sorted(printed - set(listed))
    )
    faults.extend(
        f"{RULES_FILE} lists {rule!r}, which the check never prints."
        for rule in sorted(set(listed) - printed)
        if rule.startswith(RULE_PREFIX)
    )
    return faults


def _printed_rules(path: str, source: str) -> set[str] | str:
    # A rule line is written out whole in the check's code, as one string,
    # so its rules file can list it. A rule line built from values could
    # print a line no list holds.
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return f"{path} is not Python."
    if _beside_other_text(tree):
        return f"{path} prints a rule line with other text beside it."
    rules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr) and RULE_PREFIX in ast.unparse(node):
            return f"{path} builds a rule line from values in an f-string."
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if RULE_PREFIX not in node.value:
            continue
        if not node.value.startswith(RULE_PREFIX) or node.value.splitlines() != [
            node.value.strip()
        ]:
            return f"{path} has a rule line that is not one whole line: {node.value!r}."
        rules.add(node.value)
    return rules


def _beside_other_text(tree: ast.Module) -> bool:
    # A rule held in a name and then joined to other text prints a line no
    # list holds. Only the forms a check would use are looked for: a value
    # in an f-string, a `+` or `%`, and a print of more than the rule.
    named = {
        target.id
        for node in tree.body
        if isinstance(node, ast.Assign) and _is_rule(node.value)
        for target in node.targets
        if isinstance(target, ast.Name)
    }

    def held(node: ast.expr) -> bool:
        return _is_rule(node) or (isinstance(node, ast.Name) and node.id in named)

    for node in ast.walk(tree):
        if isinstance(node, ast.FormattedValue) and held(node.value):
            return True
        if isinstance(node, ast.BinOp) and (held(node.left) or held(node.right)):
            return True
        if _prints_more(node) and any(held(arg) for arg in node.args):
            return True
    return False


def _is_rule(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and str(node.value).startswith(RULE_PREFIX)


def _prints_more(node: ast.AST) -> TypeGuard[ast.Call]:
    # A print of more than one value, or with its own end or separator.
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "print"
        and (len(node.args) > 1 or any(k.arg in ("end", "sep") for k in node.keywords))
    )


def _installer_faults(text: Mapping[str, str]) -> list[str]:
    checked = [
        path
        for path in text
        if path == "environment/Dockerfile"
        or (path.startswith("tests/") and path.endswith(".sh"))
    ]
    return [
        f"{path} installs something: it names {found.group(0)}."
        for path in sorted(checked)
        if (found := _INSTALLER.search(text[path])) is not None
    ]


def _link_faults(files: Iterable[TaskFile]) -> list[str]:
    # Harbor 0.27.0 leaves a task with such a link out of a job, without a
    # word, so a task that needs one makes it when its image is built.
    return [
        f"{f.path} is a link that leads out of the task's folder."
        for f in sorted(files, key=lambda f: f.path)
        if f.link and _leads_out(f.path, f.data.decode(errors="replace"))
    ]


def _leads_out(path: str, target: str) -> bool:
    if target.startswith("/"):
        return True
    place = path.split("/")[:-1]
    for part in target.split("/"):
        if part == "..":
            if not place:
                return True
            place.pop()
        elif part not in ("", "."):
            place.append(part)
    return False


def _host_faults(files: Iterable[TaskFile]) -> list[str]:
    return [
        f"{f.path} names the host {host.decode(errors='replace')}, not under .invalid."
        for f in sorted(files, key=lambda f: f.path)
        for host in _HOST.findall(f.data)
        if not host.lower().rstrip(b".").endswith(b".invalid")
    ]
