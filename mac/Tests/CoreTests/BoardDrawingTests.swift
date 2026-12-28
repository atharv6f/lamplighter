// A whiteboard's page: drawn from the saved parts, with nothing in it that
// could be read as code, and each piece named by its part.

import Foundation
import LinkRecords
import Testing

@testable import Core

/// The parts of a small board, as the service gives them.
private let parts = #"""
    [{"id":"p-000000000001","kind":"board","parent":null,"name":"","settings":{"way":"right"},"body":{}},
    {"id":"p-000000000002","kind":"group","parent":null,"name":"Shop","settings":{},"body":{}},
    {"id":"p-000000000003","kind":"box","parent":"p-000000000002","name":"",
    "settings":{"key":"b1","shape":"question","at":{"x":10,"y":-4.5,"way":"right","side_by_side":true,"board_way":"right"}},
    "body":{"text":"In stock?"}},
    {"id":"p-000000000004","kind":"box","parent":null,"name":"","settings":{"key":"b2"},
    "body":{"text":"Pack it"}},
    {"id":"p-000000000005","kind":"arrow","parent":null,"name":"",
    "settings":{"from":"b1","to":"b2"},"body":{"text":"yes"}},
    {"id":"p-000000000006","kind":"arrow","parent":null,"name":"",
    "settings":{"from":"b1","to":"b9"},"body":{}},
    {"id":"p-000000000007","kind":"box","parent":null,"name":"","settings":{"key":"b1"},
    "body":{"text":"The key is taken"}},
    {"id":"p-000000000008","kind":"box","parent":null,"name":"","settings":{"key":"b3"},"body":{}},
    {"id":"p-000000000009","kind":"box","parent":null,"name":"","settings":{"key":"b4","shape":"star"},
    "body":{"text":"No such shape"}},
    {"id":"p-00000000000a","kind":"song","parent":null,"name":"","settings":{},"body":{}}]
    """#

func shownBoard(_ parts: String = parts, version: Int = 1) throws -> ShownArtifact {
    ShownArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: "a-00000000000a"), type: .whiteboard, title: "An order",
            private: false, outside: false, version: version), version: version, look: boardLook,
        parts: try JSONDecoder().decode([ArtifactPart].self, from: Data(parts.utf8)))
}

@Suite struct BoardDrawingTests {
    @Test func aBoardIsReadFromItsPartsAndWhatDoesNotFitIsLeftOut() throws {
        let place = spot(10, -4.5, way: .right, sideBySide: true)
        #expect(
            Board(try shownBoard())
                == Board(
                    title: "An order", way: .right,
                    boxes: [
                        .init(
                            part: "p-000000000003", key: "b1", text: "In stock?",
                            shape: .question, group: "p-000000000002", spot: place),
                        .init(part: "p-000000000004", key: "b2", text: "Pack it"),
                    ], groups: [.init(part: "p-000000000002", name: "Shop")],
                    arrows: [.init(part: "p-000000000005", from: "b1", to: "b2", text: "yes")]))
    }

    @Test(arguments: [
        #"{"x":1,"y":2,"way":"up","side_by_side":true,"board_way":"down"}"#,
        #"{"x":1,"y":2,"way":"down","board_way":"down"}"#,
        #"{"x":1,"y":2,"way":"down","side_by_side":true}"#,
        #"{"x":1e9,"y":2,"way":"down","side_by_side":true,"board_way":"down"}"#,
        #"{"x":"1","y":2,"way":"down","side_by_side":true,"board_way":"down"}"#, "7",
    ])
    func aPlaceThatIsNoneIsLeftOut(_ json: String) throws {
        #expect(Board.Spot(try JSONDecoder().decode(Json.self, from: Data(json.utf8))) == nil)
    }

    @Test func aPlaceIsSavedAsItIsRead() throws {
        let spot = Board.Spot(
            x: 12, y: -7, arrangement: .init(way: .down, sideBySide: false), boardWay: .right)
        let saved = try JSONDecoder().decode([String: Json].self, from: Data(spot.settings!.utf8))
        #expect(saved.count == 1)
        #expect(saved["at"].flatMap(Board.Spot.init) == spot)
    }

    @Test func eachPieceSaysWhichPartItIs() throws {
        let page = BoardDrawing(Board(try shownBoard()), style: BoardStyle(boardLook)).page
        for part in 2...5 { #expect(page.contains("data-part=\"p-00000000000\(part)\"")) }
        #expect(page.contains(">In stock?</text>"))
        #expect(page.contains(">yes</text>"))
        #expect(page.contains("<h1>An order</h1>"))
        // And its words in one piece, for the field they are typed in.
        #expect(page.contains("data-words=\"Shop\""))
        #expect(page.contains("data-words=\"In stock?\""))
        #expect(page.contains("data-words=\"yes\""))
    }

    @Test func noTextOfABoardIsReadAsCode() {
        let bad = #"</text><script>"x"</script>&'"#
        let nasty = Board(
            title: bad, way: .down,
            boxes: [
                .init(part: bad, key: bad, text: bad, group: bad),
                .init(part: "two", key: "two", text: "two", shape: .note),
            ], groups: [.init(part: bad, name: bad)],
            arrows: [.init(part: bad, from: bad, to: "two", text: bad)])
        let page = BoardDrawing(nasty, style: BoardStyle(boardLook)).page
        #expect(!page.contains("<script"))
        // A quote would end the attribute it stands in.
        #expect(!page.contains(#""x""#))
        #expect(!page.contains("'\""))
        #expect(page.contains("&lt;"))
    }

    @Test func aLookThatIsNoLookWritesNothingIntoThePage() {
        let nasty = "red}</style><script>"
        let look = ArtifactLook(
            name: nasty, pageColor: nasty, textColor: "#12345", quietColor: "#gggggg",
            accentColor: "", headingFont: nasty, textFont: "\"; x", headingSize: 9_999,
            textSize: -4, spacing: .normal, corners: -1)
        let page = BoardDrawing(board(["a > b"]), style: BoardStyle(look)).page
        #expect(!page.contains("<script"))
        #expect(page.components(separatedBy: "</style>").count == 2)
        #expect(!page.contains("; x"))
        #expect(page.contains("400 60px"))
        #expect(page.contains("font: 13px"))
    }

    @Test func onlyABoardThatCanBeChangedOffersToMoveItsBoxes() {
        let style = BoardStyle(boardLook)
        #expect(BoardDrawing(board(["a > b"]), style: style, canMove: true).svg.contains("movable"))
        #expect(!BoardDrawing(board(["a > b"]), style: style).svg.contains("movable"))
    }

    @Test(arguments: [
        (#"{"moved":"p-1","x":1.4,"y":-2.6}"#, BoardSaid.moved(part: "p-1", x: 1, y: -3)),
        ("{}", .calledOff), (#"{"moved":"p-1","x":1}"#, .calledOff),
        (#"{"moved":"p-1","x":1e30,"y":0}"#, .calledOff), (#"{"moved":7,"x":1,"y":0}"#, nil),
        ("x", nil),
        (
            #"{"typed":"p-1","was":"One","text":"Two"}"#,
            .typed(TypedWords(part: "p-1", was: "One", text: "Two"))
        ),
        (
            #"{"draft":"p-1","was":"One","text":""}"#,
            .draft(TypedWords(part: "p-1", was: "One", text: ""))
        ),
        (#"{"typed":"p-1","text":"Two"}"#, .calledOff), (#"{"typed":7,"was":"","text":""}"#, nil),
    ])
    func whatThePageSaysIsReadWithCare(_ text: String, _ said: BoardSaid?) {
        #expect(BoardSaid(text) == said)
    }
}
