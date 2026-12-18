"""Writes the owner link's records in Swift for the Mac app, from the contract's schema.

Run it from the repo's root after `contract/owner_link.json` changes, or run
`make records`, which writes the Python records too:

    uv run python -m scripts.owner_records_swift

It writes the files of `mac/Sources/LinkRecords/`: a struct for each record, a
struct around its text for each list of values and each id, an enum for each
tagged record, a struct for the params and one for the result of each call,
and the tables of calls, capabilities, reasons and collections. It also writes
two files the Swift tests read: one made-up sample of every record, and a file
that names every generated type next to Foundation and Observation, so a name
that clashes with one of theirs does not build. `--check` writes nothing and
exits 1 when a file in the repo is not what the script would write.

Swift's own decoding gives the rules the contract asks of a reader of results:
a field a record does not have is ignored, a value a list does not have is
kept as its text, and a case a tagged record does not have becomes
`unknown(kind:)`.
"""

import json
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import cast

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "contract" / "owner_link.json"
SOURCES = ROOT / "mac" / "Sources" / "LinkRecords"
TESTS = ROOT / "mac" / "Tests" / "LinkRecordsTests"

# A field is [name, type, doc]. A type is written as in the contract: `T?` may
# be null or left out, `[T]` is a list and `{T}` a table from text to T.
type Field = Sequence[str]
type Body = Mapping[str, object]
type Schema = Mapping[str, object]

BUILT_IN = {
    "string": "String",
    "int": "Int",
    "bool": "Bool",
    "number": "Double",
    "Json": "Json",
}

# A contract name that is also a type of Foundation gets `Link` before it, or
# a file that imports Foundation could not tell the two apart.
FOUNDATION_NAMES = {"Operation"}

# Swift's own words. A field or a value with one of these names is written
# between backticks, which Swift allows for any name.
SWIFT_WORDS = {
    "Any", "Protocol", "Self", "Type", "as", "associatedtype", "break", "case",
    "catch", "class", "continue", "default", "defer", "deinit", "do", "else",
    "enum", "extension", "fallthrough", "false", "fileprivate", "for", "func",
    "guard", "if", "import", "in", "init", "inout", "internal", "is", "let",
    "nil", "open", "operator", "private", "protocol", "public", "repeat",
    "rethrows", "return", "self", "static", "struct", "subscript", "super",
    "switch", "throw", "throws", "true", "try", "typealias", "var", "where",
    "while",
}  # fmt: skip

# A name in the schema must be a plain identifier, so it can be written into
# Swift as it is. Anything else stops the script.
PLAIN_NAME = re.compile(r"[A-Za-z][A-Za-z0-9._]*")

HEADER = """\
// swift-format-ignore-file
// Written by scripts/owner_records_swift.py from contract/owner_link.json.
// Do not edit it by hand: change the schema file and run `make records`.
"""


def checked(name: str) -> str:
    """Give the name back, or stop when it is not a plain identifier."""
    if not PLAIN_NAME.fullmatch(name):
        raise SystemExit(f"{name!r} in the schema is not a plain name")
    return name


def type_name(name: str) -> str:
    """Give the Swift name of a contract type: `Operation` is `LinkOperation`."""
    checked(name)
    return "Link" + name if name in FOUNDATION_NAMES else name


def camel(name: str) -> str:
    """Give `at_pos` as `atPos`, and `session.rename` as `sessionRename`."""
    first, *rest = re.split(r"[._]", checked(name))
    return first + "".join(part[:1].upper() + part[1:] for part in rest)


def upper_camel(name: str) -> str:
    """Give `session.rename` as `SessionRename`."""
    word = camel(name)
    return word[:1].upper() + word[1:]


def member(name: str) -> str:
    """Give the Swift name of a field or a value, in backticks if it is a Swift word."""
    word = camel(name)
    return f"`{word}`" if word in SWIFT_WORDS else word


def swift_type(text: str) -> str:
    """Give the Swift form of a contract type, with `?` kept as an optional."""
    text = text.strip()
    if text.endswith("?"):
        return swift_type(text[:-1]) + "?"
    if text.startswith("["):
        return f"[{swift_type(text[1:-1])}]"
    if text.startswith("{"):
        return f"[String: {swift_type(text[1:-1])}]"
    return BUILT_IN.get(text) or type_name(text)


def doc(text: str, indent: str) -> list[str]:
    """Give the text as doc comment lines.

    Every line of the text starts with `///`, so a line break in it cannot end
    the comment and become code.
    """
    lines: list[str] = []
    for line in text.splitlines() or [""]:
        lines += _wrapped(line, 96 - len(indent))
    return [f"{indent}/// {line}".rstrip() for line in lines]


def _wrapped(line: str, width: int) -> list[str]:
    words = line.split(" ")
    lines = [""]
    for word in words:
        if lines[-1] and len(lines[-1]) + 1 + len(word) > width:
            lines.append(word)
        else:
            lines[-1] = f"{lines[-1]} {word}" if lines[-1] else word
    return lines


def _fields(body: Body, part: str = "fields") -> list[Field]:
    fields = list(cast(Sequence[Field], body.get(part, [])))
    seen: set[str] = set()
    for name, _, _ in fields:
        if camel(name) in seen:
            raise SystemExit(f"two fields are both {camel(name)!r} in Swift")
        seen.add(camel(name))
    return fields


def _unions(schema: Schema) -> Mapping[str, Body]:
    return cast(Mapping[str, Body], schema["union"])


def _tags(schema: Schema) -> dict[str, tuple[str, str]]:
    """Give, for each record that is a case of a tagged record, its tag and value."""
    tags: dict[str, tuple[str, str]] = {}
    for body in _unions(schema).values():
        for case, record in cast(Mapping[str, str], body["cases"]).items():
            if record in tags:
                raise SystemExit(f"{record} is a case of two tagged records")
            tags[record] = (checked(str(body["tag"])), checked(case))
    return tags


# The struct of one record.


def record(
    name: str, text: str, fields: Sequence[Field], tag: tuple[str, str] | None
) -> list[str]:
    """Give one record's struct.

    A case of a tagged record has no field for its tag: the tag is fixed, so
    it is written on the way out and left unread on the way in, where the
    tagged record has already read it.
    """
    stored = [field for field in fields if tag is None or field[0] != tag[0]]
    lines = ["", *doc(text, "")]
    lines.append(f"public struct {name}: Codable, Sendable, Equatable {{")
    for field_name, field_type, field_doc in stored:
        lines += doc(field_doc, "    ")
        lines.append(f"    public let {member(field_name)}: {swift_type(field_type)}")
        lines.append("")
    lines += _initializer(stored)
    if fields:
        lines += ["", "    private enum CodingKeys: String, CodingKey {"]
        for field_name, _, _ in fields:
            # A key is written out only where the Swift name differs from the wire's.
            key = (
                ""
                if camel(field_name) == field_name
                else f" = {json.dumps(field_name)}"
            )
            lines.append(f"        case {member(field_name)}{key}")
        lines.append("    }")
    if tag is not None:
        lines += _tagged_coding(stored, tag)
    lines.append("}")
    return lines


def _initializer(fields: Sequence[Field]) -> list[str]:
    arguments = ", ".join(
        f"{member(name)}: {swift_type(kind)}" + (" = nil" if kind.endswith("?") else "")
        for name, kind, _ in fields
    )
    lines = [
        "    /// Makes the record from its fields.",
        f"    public init({arguments}) {{",
    ]
    for name, _, _ in fields:
        lines.append(f"        self.{member(name)} = {member(name)}")
    return [*lines, "    }"]


def _tagged_coding(fields: Sequence[Field], tag: tuple[str, str]) -> list[str]:
    lines = [
        "",
        "    /// Reads the record. The tagged record that holds it read its tag.",
        "    public init(from decoder: any Decoder) throws {",
    ]
    if fields:
        lines.append(
            "        let container = try decoder.container(keyedBy: CodingKeys.self)"
        )
    for name, kind, _ in fields:
        read = "decodeIfPresent" if kind.endswith("?") else "decode"
        bare = swift_type(kind.removesuffix("?"))
        lines.append(
            f"        self.{member(name)} = try container.{read}({bare}.self, "
            f"forKey: .{member(name)})"
        )
    lines += [
        "    }",
        "",
        "    /// Writes the record with its fixed tag.",
        "    public func encode(to encoder: any Encoder) throws {",
        "        var container = encoder.container(keyedBy: CodingKeys.self)",
        f"        try container.encode({json.dumps(tag[1])}, "
        f"forKey: .{member(tag[0])})",
    ]
    for name, kind, _ in fields:
        write = "encodeIfPresent" if kind.endswith("?") else "encode"
        lines.append(
            f"        try container.{write}({member(name)}, forKey: .{member(name)})"
        )
    return [*lines, "    }"]


def records(schema: Schema) -> list[str]:
    """Give every record of the contract."""
    tags = _tags(schema)
    lines: list[str] = ["", "import Foundation"]
    for name, body in cast(Mapping[str, Body], schema["record"]).items():
        lines += record(
            type_name(name), str(body["doc"]), _fields(body), tags.get(name)
        )
    return lines


# What each call takes and gives.


def call_fields(schema: Schema, body: Body, part: str) -> list[Field]:
    """Give the fields of a call's params or result.

    Every read and act gives the place in the log it was answered at, so that
    field is added to its result. An act's request id and confirmation are not
    added to its params: the act runner adds them on the way out, and no
    caller makes them.
    """
    fields = _fields(body, part)
    if part == "result" and body.get("kind") in ("read", "act"):
        fields += cast(Sequence[Field], schema[f"{body['kind']}_result"])
    return fields


def call_records(schema: Schema) -> list[str]:
    """Give the params and result of every call, and each stream message's params."""
    known = {type_name(name) for name in cast(Mapping[str, Body], schema["record"])}
    lines: list[str] = ["", "import Foundation"]
    for name, body in cast(Mapping[str, Body], schema["method"]).items():
        for part, suffix in (("params", "Params"), ("result", "Returns")):
            kind = upper_camel(name) + suffix
            if kind in known:
                raise SystemExit(
                    f"{kind}, made for {name}, is the name of a record too"
                )
            fields = call_fields(schema, body, part)
            lines += record(kind, str(body["doc"]), fields, None)
    for name, body in cast(Mapping[str, Body], schema["message"]).items():
        lines += record(
            upper_camel(name) + "Params",
            str(body["doc"]),
            _fields(body, "params"),
            None,
        )
    return lines


# Lists of values, ids and the plain values.


def values(schema: Schema) -> list[str]:
    """Give each list of values as a struct around its text.

    A value this app does not know is kept as its text, so a newer service's
    value can be shown as it is and is never lost.
    """
    lines: list[str] = []
    for name, body in cast(Mapping[str, Body], schema["enum"]).items():
        swift = type_name(name)
        known = cast(Mapping[str, str], body["values"])
        lines += ["", *doc(str(body["doc"]), "")]
        lines += [
            f"public struct {swift}: RawRepresentable, Codable, Sendable, Hashable {{",
            "    /// The value's text, as the contract writes it.",
            "    public let rawValue: String",
            "",
            "    /// Makes the value from its text, which this app may not know.",
            "    public init(rawValue: String) {",
            "        self.rawValue = rawValue",
            "    }",
        ]
        for value, value_doc in known.items():
            lines += ["", *doc(value_doc, "    ")]
            text = json.dumps(checked(value))
            lines.append(
                f"    public static let {member(value)} = {swift}(rawValue: {text})"
            )
        listed = ", ".join(f"{swift}.{member(value)}" for value in known)
        lines += [
            "",
            "    /// Every value this app knows, in the contract's order.",
            f"    public static let known: [{swift}] = [{listed}]",
            "}",
        ]
    return lines


# The plain values every record is made of. They are fixed, so the script
# writes them as they are.
PLAIN_VALUES = """
import Foundation

/// Any JSON value: what the contract calls `Json`.
public enum Json: Codable, Sendable, Equatable {
    case null
    case bool(Bool)
    case int(Int)
    case double(Double)
    case string(String)
    case array([Json])
    case object([String: Json])

    /// Reads any JSON value. A whole number stays whole.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.singleValueContainer()
        if container.decodeNil() {
            self = .null
        } else if let value = try? container.decode(Bool.self) {
            self = .bool(value)
        } else if let value = try? container.decode(Int.self) {
            self = .int(value)
        } else if let value = try? container.decode(Double.self) {
            self = .double(value)
        } else if let value = try? container.decode(String.self) {
            self = .string(value)
        } else if let value = try? container.decode([Json].self) {
            self = .array(value)
        } else {
            self = .object(try container.decode([String: Json].self))
        }
    }

    /// Writes the value as it was read.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .null: try container.encodeNil()
        case .bool(let value): try container.encode(value)
        case .int(let value): try container.encode(value)
        case .double(let value): try container.encode(value)
        case .string(let value): try container.encode(value)
        case .array(let value): try container.encode(value)
        case .object(let value): try container.encode(value)
        }
    }
}

/// A moment, in UTC, written as ISO 8601 with a Z: `2026-12-09T22:15:04Z`. The
/// service may add a fraction of a second, and always writes its own times
/// with milliseconds: `2026-12-09T22:15:04.000Z`.
///
/// The text is kept as the service wrote it, because some calls take a time
/// back "as shown" and the service compares it as text.
public struct Time: Codable, Sendable, Hashable, Comparable {
    /// The text, as the service wrote it or as `init(_:)` made it.
    public let text: String
    /// The moment it names.
    public let date: Date

    /// Makes the time of a moment, to the whole second, in the service's own
    /// form with milliseconds. A call that takes a time refuses one without
    /// them.
    public init(_ date: Date) {
        let seconds = date.timeIntervalSince1970.rounded(.down)
        let whole = Date(timeIntervalSince1970: seconds)
        let parts = Time.calendar.dateComponents(
            [.year, .month, .day, .hour, .minute, .second], from: whole)
        let numbers = [
            parts.year, parts.month, parts.day, parts.hour, parts.minute, parts.second,
        ]
        let digits = zip(numbers, [4, 2, 2, 2, 2, 2]).map { number, width in
            let text = String(number ?? 0)
            return String(repeating: "0", count: max(0, width - text.count)) + text
        }
        let day = digits[0...2].joined(separator: "-")
        let clock = digits[3...5].joined(separator: ":")
        self.text = "\\(day)T\\(clock).000Z"
        self.date = whole
    }

    /// Reads a time's text, or gives nil when it is not of that form.
    public init?(text: String) {
        guard let date = Time.date(of: text) else { return nil }
        self.text = text
        self.date = date
    }

    /// Reads the time, and fails on a text that is not of its form.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.singleValueContainer()
        let text = try container.decode(String.self)
        guard let time = Time(text: text) else {
            throw DecodingError.dataCorruptedError(
                in: container, debugDescription: "Not a time: \\(text)")
        }
        self = time
    }

    /// Writes the text as it was read.
    public func encode(to encoder: any Encoder) throws {
        var container = encoder.singleValueContainer()
        try container.encode(text)
    }

    /// Orders two times by the moments they name.
    public static func < (left: Time, right: Time) -> Bool {
        left.date < right.date
    }

    /// Says whether two times name the same moment, whatever their text.
    public static func == (left: Time, right: Time) -> Bool {
        left.date == right.date
    }

    /// Hashes the moment, as `==` compares it.
    public func hash(into hasher: inout Hasher) {
        hasher.combine(date)
    }

    private static let calendar: Calendar = {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        return calendar
    }()

    /// The moment a text names: `YYYY-MM-DDTHH:MM:SS`, perhaps a dot and digits,
    /// then `Z`. A day or an hour that does not exist is refused.
    private static func date(of text: String) -> Date? {
        let characters = Array(text.utf8)
        guard characters.count >= 20, characters.last == UInt8(ascii: "Z") else {
            return nil
        }
        let shape = Array("dddd-dd-ddTdd:dd:dd".utf8)
        for (place, expected) in shape.enumerated() {
            let found = characters[place]
            let isDigit = found >= UInt8(ascii: "0") && found <= UInt8(ascii: "9")
            let fits = expected == UInt8(ascii: "d") ? isDigit : found == expected
            guard fits else { return nil }
        }
        func number(_ start: Int, _ count: Int) -> Int {
            characters[start..<start + count].reduce(0) {
                $0 * 10 + Int($1 - UInt8(ascii: "0"))
            }
        }
        var fraction = 0.0
        let rest = characters[19..<characters.count - 1]
        if !rest.isEmpty {
            let digits = rest.dropFirst()
            let allDigits = digits.allSatisfy {
                $0 >= UInt8(ascii: "0") && $0 <= UInt8(ascii: "9")
            }
            let isFraction = rest.first == UInt8(ascii: ".") && !digits.isEmpty
            guard isFraction, allDigits else { return nil }
            fraction = Double("0." + String(decoding: digits, as: UTF8.self)) ?? 0
        }
        let parts = DateComponents(
            year: number(0, 4), month: number(5, 2), day: number(8, 2),
            hour: number(11, 2), minute: number(14, 2), second: number(17, 2))
        guard let date = calendar.date(from: parts) else { return nil }
        // The calendar moves 30 February to 2 March. Reading the parts back
        // shows whether that happened.
        let back = calendar.dateComponents(
            [.year, .month, .day, .hour, .minute, .second], from: date)
        guard back == parts else { return nil }
        return date.addingTimeInterval(fraction)
    }
}
"""


def ids(schema: Schema) -> list[str]:
    """Give the plain values: `Json`, `Time`, `Pos`, and each id around its text."""
    lines = list[str](PLAIN_VALUES.splitlines())
    for name, body in cast(Mapping[str, Body], schema["scalar"]).items():
        # `Time` is one of the plain values above.
        if name == "Time":
            continue
        swift = type_name(name)
        base = BUILT_IN[str(body["base"])]
        lines += ["", *doc(str(body["doc"]), "")]
        if base == "Int" and name in ("Pos", "Money"):
            lines.append(f"public typealias {swift} = Int")
            continue
        lines += [
            f"public struct {swift}: RawRepresentable, Codable, Sendable, Hashable {{",
            "    /// The value, as the service wrote it.",
            f"    public let rawValue: {base}",
            "",
            "    /// Makes the value.",
            f"    public init(rawValue: {base}) {{",
            "        self.rawValue = rawValue",
            "    }",
            "}",
        ]
    return lines


# Tagged records.


def tagged(schema: Schema) -> list[str]:
    """Give each tagged record as an enum with a case for each kind and `unknown`."""
    lines: list[str] = ["", "import Foundation"]
    for name, body in _unions(schema).items():
        tag = checked(str(body["tag"]))
        cases = cast(Mapping[str, str], body["cases"])
        lines += ["", *doc(str(body["doc"]), "")]
        lines.append(f"public enum {type_name(name)}: Codable, Sendable, Equatable {{")
        for case, kind in cases.items():
            lines.append(f"    case {member(case)}({type_name(kind)})")
        lines += [
            "    /// A kind this app does not know. Every reader skips it.",
            "    case unknown(kind: String)",
            "",
            "    private enum TagKey: String, CodingKey {",
            f"        case tag = {json.dumps(tag)}",
            "    }",
            "",
            "    /// Reads the tag, then the case it names.",
            "    public init(from decoder: any Decoder) throws {",
            "        let container = try decoder.container(keyedBy: TagKey.self)",
            "        let kind = try container.decode(String.self, forKey: .tag)",
            "        switch kind {",
        ]
        for case, kind in cases.items():
            read = f"try {type_name(kind)}(from: decoder)"
            lines.append(
                f"        case {json.dumps(case)}: self = .{member(case)}({read})"
            )
        lines += [
            "        default: self = .unknown(kind: kind)",
            "        }",
            "    }",
            "",
            "    /// Writes the case. A kind this app does not know is never sent.",
            "    public func encode(to encoder: any Encoder) throws {",
            "        switch self {",
        ]
        for case in cases:
            write = "try value.encode(to: encoder)"
            lines.append(f"        case .{member(case)}(let value): {write}")
        lines += [
            "        case .unknown(let kind):",
            "            throw EncodingError.invalidValue(",
            "                kind,",
            "                EncodingError.Context(",
            "                    codingPath: encoder.codingPath,",
            f'                    debugDescription: "An unknown {name} is not sent."))',
            "        }",
            "    }",
            "}",
        ]
    return lines


# The tables.


def _quoted_or_nil(name: object) -> str:
    return json.dumps(checked(str(name))) if name else "nil"


def _quoted(names: Iterable[str]) -> str:
    return "[" + ", ".join(json.dumps(checked(name)) for name in names) + "]"


CALL_TYPES = """
import Foundation

/// What kind of call a call is.
public enum CallKind: String, Sendable {
    /// The first call on every connection.
    case hello
    /// A call that changes nothing.
    case read
    /// A call that changes something. It carries a request id.
    case act
    /// The call that opens or closes the stream.
    case watch
}

/// One call of the link, as the contract lists it.
public struct CallRow: Sendable, Equatable {
    /// The call's name, as sent: `session.rename`.
    public let name: String
    /// What kind of call it is.
    public let kind: CallKind
    /// The capability the service lists when it offers the call.
    public let capability: String
    /// For an act: what a yes takes, `none`, `press` or `strong`, or `service` when
    /// the service decides each time. Nil for a call that is not an act.
    public let confirm: String?
    /// For an act: what safe mode does with it, `works`, `refused` or `kept`.
    public let safeMode: String?
    /// The reasons the call may be refused with, besides those any call may give.
    public let reasons: [String]
}

/// A call, with the types of its params and its result, so a caller cannot
/// send one call's params or read another call's result.
public struct Call<Params: Codable & Sendable, Returns: Codable & Sendable>: Sendable {
    /// The call's row of the table.
    public let row: CallRow
}
"""


def calls(schema: Schema) -> list[str]:
    """Give every call, typed by its params and result, and the table of them all."""
    lines = list[str](CALL_TYPES.splitlines())
    lines += ["", "/// Every call of the link.", "public enum Calls {"]
    names: list[str] = []
    for name, body in cast(Mapping[str, Body], schema["method"]).items():
        kind = upper_camel(name)
        confirm = body.get("confirm")
        safe_mode = body.get("safe_mode")
        reasons = cast(Sequence[str], body.get("reasons", []))
        lines += doc(str(body["doc"]), "    ")
        lines += [
            f"    public static let {member(name)} =",
            f"        Call<{kind}Params, {kind}Returns>(",
            "        row: CallRow(",
            f"            name: {json.dumps(checked(name))},",
            f"            kind: CallKind.{checked(str(body['kind']))},",
            f"            capability: {json.dumps(checked(str(body['needs'])))},",
            f"            confirm: {_quoted_or_nil(confirm)},",
            f"            safeMode: {_quoted_or_nil(safe_mode)},",
            f"            reasons: {_quoted(reasons)}))",
            "",
        ]
        names.append(member(name))
    lines.append("    /// Every call's row, in the contract's order.")
    lines.append("    public static let all: [CallRow] = [")
    lines += [f"        {name}.row," for name in names]
    return [*lines, "    ]", "}"]


def capabilities(schema: Schema) -> list[str]:
    """Give the table of capabilities: their calls, and what each needs listed first."""
    rows = cast(Mapping[str, Body], schema["capability"])
    owned = cast(Mapping[str, Body], schema["method"])
    lines = [
        "",
        "import Foundation",
        "",
        "/// One capability: a named group of calls a service says it offers.",
        "public struct CapabilityRow: Sendable, Equatable {",
        "    /// Its name, as `link.hello` lists it.",
        "    public let name: String",
        "    /// Its calls.",
        "    public let calls: [String]",
        "    /// The capabilities a service lists before this one.",
        "    public let after: [String]",
        "}",
        "",
        "/// Every capability, in the contract's order.",
        "public let capabilityRows: [CapabilityRow] = [",
    ]
    for name, body in rows.items():
        mine = [call for call, row in owned.items() if row["needs"] == name]
        after = cast(Sequence[str], body.get("after", []))
        lines.append(
            f"    CapabilityRow(name: {json.dumps(checked(name))}, "
            f"calls: {_quoted(mine)}, after: {_quoted(after)}),"
        )
    return [*lines, "]"]


def reasons(schema: Schema) -> list[str]:
    """Give the table of reasons a call may be refused with."""
    lines = [
        "",
        "import Foundation",
        "",
        "/// One reason a call may be refused.",
        "public struct ReasonRow: Sendable, Equatable {",
        "    /// Its name, as a refusal's `reason` gives it.",
        "    public let name: String",
        "    /// What kind of failure it is.",
        "    public let kind: FailureKind",
        "    /// Whether any call may give it, whether or not the call lists it.",
        "    public let anyCall: Bool",
        "}",
        "",
        "/// Every reason, in the contract's order.",
        "public let reasonRows: [ReasonRow] = [",
    ]
    for name, body in cast(Mapping[str, Body], schema["reason"]).items():
        any_call = "true" if body.get("any_call") else "false"
        kind = f"FailureKind.{member(str(body['kind']))}"
        lines.append(
            f"    ReasonRow(name: {json.dumps(checked(name))}, kind: {kind}, "
            f"anyCall: {any_call}),"
        )
    return [*lines, "]"]


def collections(schema: Schema) -> list[str]:
    """Give the table of collections: the lists a client keeps, and their reads."""
    lines = [
        "",
        "import Foundation",
        "",
        "/// One collection: a list the client keeps, with a mark that moves with it.",
        "public struct CollectionRow: Sendable, Equatable {",
        "    /// Its name, as a `collection` signal gives it.",
        "    public let name: String",
        "    /// The read that gives the whole list.",
        "    public let read: String",
        "}",
        "",
        "/// Every collection, in the contract's order.",
        "public let collectionRows: [CollectionRow] = [",
    ]
    for name, body in cast(Mapping[str, Body], schema["collection"]).items():
        read = json.dumps(checked(str(body["read"])))
        lines.append(
            f"    CollectionRow(name: {json.dumps(checked(name))}, read: {read}),"
        )
    return [*lines, "]"]


# What the Swift tests read.


def every_type(schema: Schema) -> list[str]:
    """Give a test file that names every generated type beside Foundation's.

    It also gives, for each record by name, a function that reads a sample and
    writes it again, for the round trip test.
    """
    record_names = [
        type_name(name) for name in cast(Mapping[str, Body], schema["record"])
    ]
    for name in cast(Mapping[str, Body], schema["method"]):
        record_names += [upper_camel(name) + "Params", upper_camel(name) + "Returns"]
    record_names += [
        upper_camel(name) + "Params"
        for name in cast(Mapping[str, Body], schema["message"])
    ]
    others = [type_name(name) for name in cast(Mapping[str, Body], schema["enum"])]
    others += [type_name(name) for name in cast(Mapping[str, Body], schema["scalar"])]
    others += [type_name(name) for name in _unions(schema)]
    lines = [
        "",
        "// Foundation and Observation are imported beside the records, so a record",
        "// whose name is also one of their types does not build.",
        "import Foundation",
        "import LinkRecords",
        "import Observation",
        "",
        "/// For each record, by its Swift name: read a sample, then write it again.",
        "let roundTrips: [String: @Sendable (Data) throws -> Data] = [",
    ]
    for name in record_names:
        read = f"try JSONDecoder().decode({name}.self, from: $0)"
        lines.append(f"    {json.dumps(name)}: {{ try JSONEncoder().encode({read}) }},")
    lines += [
        "]",
        "",
        "/// Every other generated type, named once.",
        "let otherTypes: [Any.Type] = [",
    ]
    lines += [f"    {name}.self," for name in others]
    return [*lines, "]"]


# Each made-up sample is filled down to this depth, so it stays small.
DEPTH = 3


def _sample(schema: Schema, text: str, depth: int) -> object:
    """Give a made-up value of a contract type."""
    text = text.strip().removesuffix("?")
    if text.startswith("["):
        return [] if depth > DEPTH else [_sample(schema, text[1:-1], depth + 1)]
    if text.startswith("{"):
        return (
            {}
            if depth > DEPTH
            else {"made_up_key": _sample(schema, text[1:-1], depth + 1)}
        )
    plain: dict[str, object] = {
        "string": "made-up text",
        "int": 7,
        "bool": True,
        "number": 2.5,
        "Json": {"made_up": [1, "two", None]},
    }
    if text in plain:
        return plain[text]
    scalars = cast(Mapping[str, Body], schema["scalar"])
    if text in scalars:
        made_up: dict[str, object] = {
            "Time": "2026-12-09T22:15:04Z",
            "Day": "2026-12-09",
        }
        return made_up.get(
            text, 7 if scalars[text]["base"] == "int" else f"made-up {text}"
        )
    enums = cast(Mapping[str, Body], schema["enum"])
    if text in enums:
        return list(cast(Mapping[str, str], enums[text]["values"]))[-1]
    unions = _unions(schema)
    if text in unions:
        first = list(cast(Mapping[str, str], unions[text]["cases"]).values())[0]
        return _sample(schema, first, depth)
    body = cast(Mapping[str, Body], schema["record"])[text]
    return _sample_fields(schema, _fields(body), depth, _tags(schema).get(text))


def _sample_fields(
    schema: Schema, fields: Sequence[Field], depth: int, tag: tuple[str, str] | None
) -> dict[str, object]:
    sample: dict[str, object] = {}
    for name, kind, _ in fields:
        if tag is not None and name == tag[0]:
            sample[name] = tag[1]
        elif not kind.endswith("?") or depth <= DEPTH:
            sample[name] = _sample(schema, kind, depth + 1)
    return sample


def samples(schema: Schema) -> str:
    """Give one made-up sample of every record, by its Swift name, as JSON."""
    found: dict[str, object] = {}
    for name in cast(Mapping[str, Body], schema["record"]):
        found[type_name(name)] = _sample(schema, name, 0)
    for name, body in cast(Mapping[str, Body], schema["method"]).items():
        for part, suffix in (("params", "Params"), ("result", "Returns")):
            fields = call_fields(schema, body, part)
            found[upper_camel(name) + suffix] = _sample_fields(schema, fields, 0, None)
    for name, body in cast(Mapping[str, Body], schema["message"]).items():
        found[upper_camel(name) + "Params"] = _sample_fields(
            schema, _fields(body, "params"), 0, None
        )
    return json.dumps(found, indent=1, sort_keys=True) + "\n"


def _swift(part: Callable[[Schema], list[str]]) -> Callable[[Schema], str]:
    return lambda schema: HEADER + "\n".join(part(schema)) + "\n"


# Each file the script writes, and what writes it.
FILES: dict[Path, Callable[[Schema], str]] = {
    SOURCES / "Ids.swift": _swift(ids),
    SOURCES / "Values.swift": _swift(
        lambda schema: ["", "import Foundation", *values(schema)]
    ),
    SOURCES / "Records.swift": _swift(records),
    SOURCES / "CallRecords.swift": _swift(call_records),
    SOURCES / "Tagged.swift": _swift(tagged),
    SOURCES / "Calls.swift": _swift(calls),
    SOURCES / "Capabilities.swift": _swift(capabilities),
    SOURCES / "Reasons.swift": _swift(reasons),
    SOURCES / "Collections.swift": _swift(collections),
    TESTS / "EveryType.swift": _swift(every_type),
    TESTS / "samples.json": samples,
}


def written(schema: Schema) -> dict[Path, str]:
    """Give each file the script writes, with its text."""
    return {path: write(schema) for path, write in FILES.items()}


def main(arguments: list[str]) -> int:
    """Write the files, or with `--check` say whether they are current."""
    if arguments not in ([], ["--check"]):
        print(__doc__)
        return 2
    files = written(json.loads(SCHEMA.read_text(encoding="utf-8")))
    if arguments == ["--check"]:
        stale = [
            path
            for path, text in files.items()
            if not path.exists() or path.read_text(encoding="utf-8") != text
        ]
        for path in stale:
            print(f"{path.relative_to(ROOT)} is not current. Run: make records")
        return 1 if stale else 0
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(f"Wrote {len(files)} files.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
