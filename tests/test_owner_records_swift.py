"""The Mac app's generated Swift records: current, faithful to the schema, and safe."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from scripts import owner_records_swift as generator

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "contract" / "owner_link.json").read_text(encoding="utf-8"))


def made_up_schema(**changes: Any) -> dict[str, Any]:
    """Give a small made-up schema with one of each form, changed as asked."""
    schema: dict[str, Any] = {
        "protocol": 1,
        "minor": 0,
        "act_params": [["request_id", "RequestId", "The act's id."]],
        "read_result": [["at_pos", "Pos", "Where it was read."]],
        "act_result": [["at_pos", "Pos", "Where it was saved."]],
        "scalar": {
            "BoxId": {"doc": "A box's id.", "base": "string"},
            "Pos": {"doc": "A place.", "base": "int"},
            "Time": {"doc": "A moment.", "base": "string"},
            "RequestId": {"doc": "An act's id.", "base": "string"},
        },
        "enum": {
            "Colour": {
                "doc": "A colour.",
                "values": {"deep_red": "Red.", "default": "The usual one."},
            }
        },
        "record": {
            "Box": {
                "doc": "A box.",
                "fields": [
                    ["id", "BoxId", "Its id."],
                    ["at_pos", "Pos?", "Where."],
                    ["private", "bool", "Whether it is private."],
                    ["tags", "[string]", "Its tags."],
                    ["parts", "{[int]}", "Its parts by name."],
                    ["extra", "Json", "Anything."],
                    ["colour", "Colour", "Its colour."],
                ],
            },
            "Operation": {"doc": "A long job.", "fields": []},
            "RoundShape": {
                "doc": "A round one.",
                "fields": [["kind", "string", "`round`."], ["size", "int", "How big."]],
            },
        },
        "union": {
            "Shape": {
                "doc": "A shape.",
                "tag": "kind",
                "cases": {"round": "RoundShape"},
            }
        },
        "capability": {"boxes": {"doc": "Boxes.", "after": ["link"]}},
        "reason": {
            "box_gone": {"kind": "not_found", "doc": "Gone.", "any_call": False}
        },
        "method": {
            "box.move": {
                "kind": "act",
                "needs": "boxes",
                "doc": "Moves a box.",
                "confirm": "press",
                "safe_mode": "refused",
                "params": [["box", "BoxId", "Which."]],
                "result": [],
                "reasons": ["box_gone"],
            }
        },
        "message": {"watch.moved": {"doc": "A box moved.", "params": []}},
        "event": {},
        "collection": {"boxes": {"doc": "Every box.", "read": "box.list"}},
    }
    schema.update(changes)
    return schema


def written_text(schema: dict[str, Any]) -> str:
    return "\n".join(generator.written(schema).values())


def test_the_checked_in_files_are_what_the_script_writes() -> None:
    for path, text in generator.written(SCHEMA).items():
        assert path.read_text(encoding="utf-8") == text, path


def test_the_check_says_when_a_file_is_not_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    stale = tmp_path / "Records.swift"
    stale.write_text("// stale\n")
    monkeypatch.setattr(generator, "ROOT", tmp_path)

    def current(schema: generator.Schema) -> str:
        return "// current\n"

    monkeypatch.setattr(generator, "FILES", {stale: current})

    assert generator.main(["--check"]) == 1
    assert "Records.swift is not current" in capsys.readouterr().out
    stale.write_text("// current\n")
    assert generator.main(["--check"]) == 0


def test_a_record_is_a_struct_with_each_form_of_field() -> None:
    text = written_text(made_up_schema())

    assert "public struct Box: Codable, Sendable, Equatable {" in text
    assert "    public let id: BoxId\n" in text
    assert "    public let atPos: Pos?\n" in text
    assert "    public let `private`: Bool\n" in text
    assert "    public let tags: [String]\n" in text
    assert "    public let parts: [String: [Int]]\n" in text
    assert "    public let extra: Json\n" in text
    assert "    public let colour: Colour\n" in text
    # An optional field may be left out when the record is made.
    assert "atPos: Pos? = nil," in text
    # Only a key that differs from the Swift name is written out.
    assert '        case atPos = "at_pos"\n' in text
    assert "        case id\n" in text
    assert "        case `private`\n" in text


def test_a_list_of_values_keeps_a_value_it_does_not_know() -> None:
    text = written_text(made_up_schema())

    assert (
        "public struct Colour: RawRepresentable, Codable, Sendable, Hashable {" in text
    )
    assert '    public static let deepRed = Colour(rawValue: "deep_red")' in text
    assert '    public static let `default` = Colour(rawValue: "default")' in text
    assert (
        "public static let known: [Colour] = [Colour.deepRed, Colour.`default`]" in text
    )


def test_a_tagged_record_reads_an_unknown_kind_and_its_case_has_no_tag_field() -> None:
    text = written_text(made_up_schema())

    assert "public enum Shape: Codable, Sendable, Equatable {" in text
    assert "    case round(RoundShape)\n" in text
    assert "    case unknown(kind: String)\n" in text
    assert "        default: self = .unknown(kind: kind)\n" in text
    case = text[text.index("public struct RoundShape") :]
    case = case[: case.index("\n}\n")]
    assert "public let kind" not in case
    assert 'try container.encode("round", forKey: .kind)' in case


def test_ids_plain_values_and_a_name_foundation_has() -> None:
    text = written_text(made_up_schema())

    assert (
        "public struct BoxId: RawRepresentable, Codable, Sendable, Hashable {" in text
    )
    assert "public typealias Pos = Int" in text
    assert "public struct Time: Codable, Sendable, Hashable, Comparable {" in text
    assert "public struct LinkOperation: Codable" in text
    assert "public struct Operation" not in text


def test_a_call_is_typed_and_an_act_leaves_its_request_id_to_the_runner() -> None:
    text = written_text(made_up_schema())

    assert "    public static let boxMove =\n" in text
    assert "        Call<BoxMoveParams, BoxMoveReturns>(\n" in text
    assert '            confirm: "press",' in text
    assert '            reasons: ["box_gone"]))' in text
    params = text[text.index("public struct BoxMoveParams") :]
    params = params[: params.index("\n}\n")]
    assert "requestId" not in params
    returns = text[text.index("public struct BoxMoveReturns") :]
    assert "public let atPos: Pos" in returns[: returns.index("\n}\n")]
    assert "public struct WatchMovedParams" in text


def test_the_tables_of_capabilities_reasons_and_collections() -> None:
    text = written_text(made_up_schema())

    assert 'CapabilityRow(name: "boxes", calls: ["box.move"], after: ["link"]),' in text
    assert (
        'ReasonRow(name: "box_gone", kind: FailureKind.notFound, anyCall: false),'
        in text
    )
    assert 'CollectionRow(name: "boxes", read: "box.list"),' in text


def test_a_sample_is_made_for_every_record_with_every_field() -> None:
    samples = json.loads(generator.samples(made_up_schema()))

    assert set(samples) == {
        "Box",
        "LinkOperation",
        "RoundShape",
        "BoxMoveParams",
        "BoxMoveReturns",
        "WatchMovedParams",
    }
    assert samples["Box"]["private"] is True
    assert samples["Box"]["colour"] == "default"
    assert samples["RoundShape"]["kind"] == "round"
    assert samples["BoxMoveReturns"] == {"at_pos": 7}


HOSTILE = 'Ends here */ "quoted" \\ back\nimport Darwin\r\nexit(0) fatalError()'


def test_texts_from_the_schema_stay_inside_doc_comments() -> None:
    schema = made_up_schema()
    schema["record"]["Box"]["doc"] = HOSTILE
    schema["record"]["Box"]["fields"][0][2] = HOSTILE
    schema["enum"]["Colour"]["values"]["deep_red"] = HOSTILE
    schema["method"]["box.move"]["doc"] = HOSTILE
    text = written_text(schema)

    for line in text.splitlines():
        if any(word in line for word in ("import Darwin", "exit(0)", "fatalError()")):
            assert re.match(r"\s*/// ", line), line


@pytest.mark.parametrize(
    "where",
    [
        ("record", "Box \n"),
        ("enum_value", 'deep"red'),
        ("field", "at pos"),
        ("call", "box.move()"),
        ("reason", "box\\gone"),
    ],
)
def test_a_name_that_is_not_a_plain_identifier_stops_the_script(
    where: tuple[str, str],
) -> None:
    part, name = where
    schema = made_up_schema()
    if part == "record":
        schema["record"][name] = schema["record"].pop("Box")
    elif part == "enum_value":
        schema["enum"]["Colour"]["values"] = {name: "Odd."}
    elif part == "field":
        schema["record"]["Box"]["fields"][1][0] = name
    elif part == "call":
        schema["method"][name] = schema["method"].pop("box.move")
    else:
        schema["reason"][name] = schema["reason"].pop("box_gone")

    with pytest.raises(SystemExit, match="is not a plain name"):
        generator.written(schema)


def test_two_fields_with_one_swift_name_stop_the_script() -> None:
    schema = made_up_schema()
    schema["record"]["Box"]["fields"].append(["atPos", "int", "The same, in Swift."])

    with pytest.raises(SystemExit, match="atPos"):
        generator.written(schema)


def test_a_call_whose_params_would_take_a_records_name_stops_the_script() -> None:
    schema = made_up_schema()
    schema["record"]["BoxMoveParams"] = {"doc": "In the way.", "fields": []}

    with pytest.raises(SystemExit, match="BoxMoveParams"):
        generator.written(schema)
