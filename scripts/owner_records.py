"""Writes the owner link's records in Python from the contract's schema file.

Run it from the repo's root after `contract/owner_link.json` changes:

    uv run python -m scripts.owner_records

It writes `src/lamplighter/ports/owner_records.py`: one frozen record for each
of the contract's records, one `Literal` for each list of values, one union for
each tagged record, a record for the params and one for the result of each call,
and the tables of calls, capabilities and reasons. `--check` writes nothing and
exits 1 when the file in the repo is not what the script would write.

The output goes through `ruff format`, so the file is formatted the way the
repo's own check wants it.
"""

import json
import keyword
import re
import subprocess
import sys
import textwrap
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import cast

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "contract" / "owner_link.json"
OUTPUT = ROOT / "src" / "lamplighter" / "ports" / "owner_records.py"
WIDTH = 88

# A field is [name, type, doc]. A type is written as in the contract: `T?` may
# be null or left out, `[T]` is a list and `{T}` a table from text to T.
type Field = Sequence[str]
type Body = Mapping[str, object]

BUILT_IN = {
    "string": "str",
    "int": "int",
    "bool": "bool",
    "number": "float",
    "Json": "JsonValue",
}

HEADER = '''\
"""The owner link's records, calls, capabilities and reasons, from the contract.

Written by `scripts/owner_records.py` from `contract/owner_link.json`. Do not
edit it by hand: change the schema file and run the script again.

A record is frozen and has only plain values. A field the contract marks as
optional defaults to `None`. A field whose name is a Python word, such as
`from`, has `_` added here and keeps its own name on the wire.
`ports/owner_wire.py` turns these records into JSON and back.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from lamplighter.ports.json_value import JsonValue

# The protocol's major version, and the minor version this file holds.
PROTOCOL = {protocol}
MINOR = {minor}


@dataclass(frozen=True, slots=True)
class Tagged:
    """A union of records, told apart by the value of one field: its tag."""

    tag: str
    cases: Mapping[str, type[object]]


@dataclass(frozen=True, slots=True)
class CallRow:
    """One call of the link: its kind, its capability, and its two records."""

    name: str
    kind: Literal["hello", "read", "act", "watch"]
    capability: str
    params: type[object]
    returns: type[object]
    # For an act: who decides what a yes takes, and what safe mode does.
    confirm: Literal["none", "press", "strong", "service"] | None
    safe_mode: Literal["works", "refused", "kept"] | None
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CapabilityRow:
    """One capability: its calls, and the capabilities it needs listed first."""

    name: str
    calls: tuple[str, ...]
    after: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ReasonRow:
    """One reason a call is refused: its kind, and whether any call may give it."""

    name: str
    kind: FailureKind
    any_call: bool
'''


def _camel(name: str) -> str:
    """Give `session.rename` as `SessionRename`."""
    return "".join(part.capitalize() for part in re.split(r"[._]", name))


def values_name(name: str) -> str:
    """Give the name of the tuple of a list of values: `FAILURE_KIND_VALUES`."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).upper() + "_VALUES"


def _python_type(text: str) -> str:
    """Give the Python form of a contract type, without its `?`."""
    text = text.strip().removesuffix("?")
    if text.startswith("["):
        return f"tuple[{_python_type(text[1:-1])}, ...]"
    if text.startswith("{"):
        return f"Mapping[str, {_python_type(text[1:-1])}]"
    return BUILT_IN.get(text, text)


def _python_name(name: str) -> str:
    # The wire keeps the contract's name. `ports/owner_wire.py` strips the `_`.
    return name + "_" if keyword.iskeyword(name) else name


def _comment(text: str, indent: str) -> list[str]:
    return textwrap.wrap(
        text, WIDTH, initial_indent=f"{indent}# ", subsequent_indent=f"{indent}# "
    )


def _docstring(text: str, indent: str) -> list[str]:
    # A docstring may not hold three quotes in a row or a backslash as code.
    text = text.replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
    # Three characters are kept free on each line for the closing quotes.
    lines = textwrap.wrap(
        text, WIDTH - 3, initial_indent=indent + '"""', subsequent_indent=indent
    )
    lines[-1] += '"""'
    return lines


def _record(
    name: str, doc: str, fields: Sequence[Field], tag: tuple[str, str] | None = None
) -> list[str]:
    """Give one record's class. A case of a union fixes its tag to its own value."""
    lines = [
        "",
        "",
        "@dataclass(frozen=True, slots=True, kw_only=True)",
        f"class {name}:",
    ]
    lines += _docstring(doc, "    ")
    for field_name, type_text, field_doc in fields:
        lines.append("")
        lines += _comment(field_doc, "    ")
        annotation = _python_type(type_text)
        if tag is not None and field_name == tag[0]:
            lines.append(f"    {field_name}: Literal[{tag[1]!r}] = {tag[1]!r}")
        elif type_text.strip().endswith("?"):
            lines.append(f"    {_python_name(field_name)}: {annotation} | None = None")
        else:
            lines.append(f"    {_python_name(field_name)}: {annotation}")
    if not fields:
        lines += [
            "",
            "    # The call takes nothing, or gives nothing, but its common fields.",
        ]
    return lines


def _scalars(schema: Body) -> list[str]:
    lines = ["", "# Plain values."]
    for name, body in cast(Mapping[str, Body], schema["scalar"]).items():
        lines.append("")
        lines += _comment(str(body["doc"]), "")
        lines.append(f"type {name} = {BUILT_IN[str(body['base'])]}")
    return lines


def _enums(schema: Body) -> list[str]:
    lines = [
        "",
        "# Lists of values. A reader of results keeps a value it does not know.",
    ]
    for name, body in cast(Mapping[str, Body], schema["enum"]).items():
        values = list(cast(Mapping[str, str], body["values"]))
        quoted = ", ".join(json.dumps(value) for value in values)
        lines.append("")
        lines += _comment(str(body["doc"]), "")
        lines.append(f"type {name} = Literal[{quoted}]")
        lines.append(f"{values_name(name)}: tuple[{name}, ...] = ({quoted},)")
    return lines


def _records(schema: Body) -> list[str]:
    # A record that is a case of a union has one tag value, so its field is fixed.
    tags: dict[str, tuple[str, str]] = {}
    for body in cast(Mapping[str, Body], schema["union"]).values():
        for case, record in cast(Mapping[str, str], body["cases"]).items():
            if record in tags:
                raise SystemExit(f"{record} is a case of two unions")
            tags[record] = (str(body["tag"]), case)
    lines: list[str] = []
    for name, body in cast(Mapping[str, Body], schema["record"]).items():
        fields = cast(Sequence[Field], body["fields"])
        lines += _record(name, str(body["doc"]), fields, tags.get(name))
    return lines


def _unions(schema: Body) -> list[str]:
    lines = [
        "",
        "",
        "# Tagged records. A reader of results skips a case it does not know.",
    ]
    for name, body in cast(Mapping[str, Body], schema["union"]).items():
        cases = cast(Mapping[str, str], body["cases"])
        lines.append("")
        lines += _comment(str(body["doc"]), "")
        lines.append(f"type {name} = {' | '.join(dict.fromkeys(cases.values()))}")
    lines += [
        "",
        "# Each tagged record's tag and cases, by the union's name.",
        "UNIONS = {",
    ]
    for name, body in cast(Mapping[str, Body], schema["union"]).items():
        cases = cast(Mapping[str, str], body["cases"])
        pairs = ", ".join(f"{json.dumps(case)}: {kind}" for case, kind in cases.items())
        lines.append(
            f"    {json.dumps(name)}: Tagged({json.dumps(body['tag'])}, {{{pairs}}}),"
        )
    return [*lines, "}"]


def _call_fields(schema: Body, body: Body, part: str) -> list[Field]:
    # Every act takes the request id and the confirmation, and every read
    # and act gives the place in the log it was answered at.
    fields = list(cast(Sequence[Field], body.get(part, [])))
    if part == "params" and body.get("kind") == "act":
        fields += cast(Sequence[Field], schema["act_params"])
    if part == "result" and body.get("kind") in ("read", "act"):
        fields += cast(Sequence[Field], schema[f"{body['kind']}_result"])
    return fields


def _call_records(schema: Body) -> list[str]:
    lines = [
        "",
        "",
        "# What each call takes and gives, and what each stream message holds.",
    ]
    known = set(cast(Mapping[str, Body], schema["record"]))
    calls = cast(Mapping[str, Body], schema["method"])
    for name, body in calls.items():
        for part, suffix in (("params", "Params"), ("result", "Returns")):
            kind = _camel(name) + suffix
            if kind in known:
                raise SystemExit(
                    f"{kind}, made for {name}, is the name of a record too"
                )
            lines += _record(kind, str(body["doc"]), _call_fields(schema, body, part))
    for name, body in cast(Mapping[str, Body], schema["message"]).items():
        lines += _record(
            _camel(name) + "Params",
            str(body["doc"]),
            _call_fields(schema, body, "params"),
        )
    return lines


def _names(names: Iterable[object]) -> str:
    """Give names as a tuple literal."""
    return "(" + "".join(f"{name!r}, " for name in names) + ")"


def _call_table(schema: Body) -> list[str]:
    lines = ["", "", "# Every call, by name.", "CALLS = {"]
    for name, body in cast(Mapping[str, Body], schema["method"]).items():
        lines += [
            f"    {name!r}: CallRow(",
            f"        name={name!r},",
            f"        kind={body['kind']!r},",
            f"        capability={body['needs']!r},",
            f"        params={_camel(name)}Params,",
            f"        returns={_camel(name)}Returns,",
            f"        confirm={body.get('confirm')!r},",
            f"        safe_mode={body.get('safe_mode')!r},",
            f"        reasons={_names(cast(Sequence[str], body.get('reasons', [])))},",
            "    ),",
        ]
    return [*lines, "}"]


def _message_table(schema: Body) -> list[str]:
    lines = ["", "# Every stream message's params, by name.", "MESSAGES = {"]
    for name in cast(Mapping[str, Body], schema["message"]):
        lines.append(f"    {name!r}: {_camel(name)}Params,")
    return [*lines, "}"]


def _capability_table(schema: Body) -> list[str]:
    calls = cast(Mapping[str, Body], schema["method"])
    lines = ["", "# Every capability, by name.", "CAPABILITIES = {"]
    for name, body in cast(Mapping[str, Body], schema["capability"]).items():
        mine = _names(call for call, row in calls.items() if row["needs"] == name)
        after = _names(cast(Sequence[str], body.get("after", [])))
        lines.append(f"    {name!r}: CapabilityRow({name!r}, {mine}, {after}),")
    return [*lines, "}"]


def _reason_table(schema: Body) -> list[str]:
    lines = ["", "# Every reason a call is refused, by name.", "REASONS = {"]
    for name, body in cast(Mapping[str, Body], schema["reason"]).items():
        row = f"ReasonRow({name!r}, {body['kind']!r}, {bool(body.get('any_call'))})"
        lines.append(f"    {name!r}: {row},")
    return [*lines, "}"]


def source(schema: Body) -> str:
    """Give the Python file for the schema, before it is formatted."""
    lines = [HEADER.format(protocol=schema["protocol"], minor=schema["minor"])]
    parts = (_scalars, _enums, _records, _unions, _call_records)
    parts += (_call_table, _message_table, _capability_table, _reason_table)
    for part in parts:
        lines += part(schema)
    return "\n".join(lines) + "\n"


def _formatted(text: str) -> str:
    """Give the text as `ruff format` writes it."""
    done = subprocess.run(
        [sys.executable, "-m", "ruff", "format", "--stdin-filename", str(OUTPUT), "-"],
        input=text,
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
    )
    return done.stdout


def written() -> str:
    """Give the file the script writes, from the schema file in the repo."""
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    return _formatted(source(schema))


def main(arguments: list[str]) -> int:
    """Write the file, or with `--check` say whether it is current."""
    if arguments not in ([], ["--check"]):
        print(__doc__)
        return 2
    text = written()
    if arguments == ["--check"]:
        if OUTPUT.read_text(encoding="utf-8") != text:
            print(
                f"{OUTPUT} is not current. Run: uv run python -m scripts.owner_records"
            )
            return 1
        return 0
    OUTPUT.write_text(text, encoding="utf-8")
    print(f"Wrote {OUTPUT}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
