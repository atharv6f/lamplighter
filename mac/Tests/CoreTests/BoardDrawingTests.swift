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
    "settings":{"key":"b1","shape":"question","color":"blue","at":{"x":10,"y":-4.5,"w":160,"h":60}},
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
    {"id":"p-00000000000b","kind":"drawing","parent":null,"name":"","settings":{"at":{"x":5,"y":0}},
    "body":{"points":[[1,2],[30,40.5]]}},
    {"id":"p-00000000000a","kind":"song","parent":null,"name":"","settings":{},"body":{}}]
    """#

func shownBoard(_ parts: String = parts, version: Int = 1) throws -> ShownArtifact {
    ShownArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: "a-00000000000a"), type: .whiteboard, title: "An order",
            keptHere: false, outside: false, version: version), version: version, look: boardLook,
        parts: try JSONDecoder().decode([ArtifactPart].self, from: Data(parts.utf8)))
}

@Suite struct BoardDrawingTests {
    @Test func aBoardIsReadFromItsPartsAndWhatDoesNotFitIsLeftOut() throws {
        #expect(
            Board(try shownBoard())
                == Board(
                    title: "An order", way: .right,
                    boxes: [
                        .init(
                            part: "p-000000000003", key: "b1", text: "In stock?",
                            shape: .question, group: "p-000000000002", color: .blue,
                            place: BoardRect(left: 10, top: -4.5, right: 170, bottom: 55.5)),
                        .init(part: "p-000000000004", key: "b2", text: "Pack it"),
                    ], groups: [.init(part: "p-000000000002", name: "Shop")],
                    arrows: [.init(part: "p-000000000005", from: "b1", to: "b2", text: "yes")],
                    drawings: [
                        .init(
                            part: "p-00000000000b",
                            points: [BoardPoint(x: 1, y: 2), BoardPoint(x: 30, y: 40.5)],
                            shift: BoardPoint(x: 5, y: 0))
                    ]))
    }

    @Test(arguments: [
        #"{"x":1,"y":2,"w":90}"#, #"{"x":1e9,"y":2,"w":90,"h":40}"#,
        #"{"x":"1","y":2,"w":90,"h":40}"#, #"{"x":1,"y":2,"w":3,"h":40}"#,
        #"{"x":1,"y":2,"w":90,"h":9000}"#, "7",
    ])
    func aPlaceThatIsNoneIsLeftOut(_ json: String) throws {
        #expect(BoardRect(try JSONDecoder().decode(Json.self, from: Data(json.utf8))) == nil)
    }

    @Test func eachPieceSaysWhichPartItIs() throws {
        let page = BoardDrawing(Board(try shownBoard()), style: BoardStyle(boardLook)).page
        for part in ["2", "3", "4", "5", "b"] {
            #expect(page.contains("data-part=\"p-00000000000\(part)\""))
        }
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

    @Test func onlyABoardThatCanBeChangedHasTools() {
        let style = BoardStyle(boardLook)
        let plain = BoardDrawing(board(["a > b"]), style: style).page
        #expect(!plain.contains("<button") && !plain.contains("id=\"view\""))
        #expect(plain.contains("<h1>") && plain.contains("viewBox=\""))
        let tools = BoardTools(canUndo: true, canRedo: false, picked: [.box("a")])
        let page = BoardDrawing(board(["a > b"]), style: style, tools: tools).page
        #expect(!page.contains("<h1>") && page.contains("data-picked=\"box:a\""))
        #expect(page.contains("data-do=\"undo\" aria-label"))
        #expect(page.contains("data-do=\"redo\" disabled"))
        #expect(page.contains("<p id=\"empty\" hidden"))
        let empty = Board(title: "New", way: .down, boxes: [])
        #expect(
            BoardDrawing(empty, style: style, tools: tools).page.contains("<p id=\"empty\" data-"))
    }

    @Test func whatIsNotSavedYetIsNoPartForAComment() {
        let new = Board(
            title: "New", way: .down,
            boxes: [.init(part: Board.newPart("h1"), key: "h1", text: "Boil an egg", shape: .oval)])
        let svg = BoardDrawing(new, style: BoardStyle(boardLook)).svg
        #expect(svg.contains("data-ref=\"box:h1\"") && !svg.contains("data-part"))
        #expect(svg.contains("<ellipse class=\"form\""))
    }

    @Test func eachFormAndColorIsDrawnAndADarkPageHasDarkOnes() {
        let one = Board(
            title: "", way: .down,
            boxes: [
                .init(part: "p", key: "a", text: "Go?", shape: .diamond, color: .rose),
                .init(part: "q", key: "b", text: "Heading", shape: .text),
            ])
        let page = BoardDrawing(one, style: BoardStyle(boardLook)).page
        #expect(
            page.contains("class=\"box diamond c-rose\"") && page.contains("<path class=\"form\""))
        #expect(page.contains("class=\"box text\""))
        let dark = ArtifactLook(
            name: "Night", pageColor: "#15181a", textColor: "#eeeeee", quietColor: "#aaaaaa",
            accentColor: "#88bbcc", headingFont: "Newsreader", textFont: "Helvetica",
            headingSize: 26, textSize: 14, spacing: .normal, corners: 10)
        for color in Board.Color.allCases {
            let ground = BoardStyle(dark).ground(color)
            #expect(ground.red + ground.green + ground.blue < 382)
        }
    }
}
