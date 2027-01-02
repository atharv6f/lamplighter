// What comes of each thing you do on a whiteboard by hand, and how it is
// asked of the service.

import Foundation
import LinkRecords
import Testing

@testable import Core

private let start = board(
    ["a > b: then", "b > c"], groups: ["a": "Home", "b": "Home"], alone: ["d"])

/// Does things to a board one after another, as the page would.
private struct Doing {
    var board: Board
    private(set) var deed = BoardDeed()
    private var made = 0

    init(_ board: Board = start) { self.board = board }

    /// Nil when it changes nothing.
    mutating func does(_ said: BoardSaid) -> BoardDeed? {
        let layout = BoardLayout(board, width: 860)
        var count = made
        let deed = board.deed(for: said, on: layout) {
            count += 1
            return "new\(count)"
        }
        made = count
        guard let deed else { return nil }
        self.deed = deed
        board = board.with(deed)
        return deed
    }

    func box(_ key: String) -> Board.Box? { board.boxes.first { $0.key == key } }
}

private func rect(_ x: Double, _ y: Double, _ width: Double = 100, _ height: Double = 60)
    -> BoardRect
{
    BoardRect(left: x, top: y, right: x + width, bottom: y + height)
}

/// What is asked of the service, as JSON that can be looked into.
private func asked(_ deed: BoardDeed, on board: Board) throws -> [String: Json] {
    let text = try #require(deed.asked(on: board))
    return try JSONDecoder().decode([String: Json].self, from: Data(text.utf8))
}

@Suite struct BoardDeedTests {
    @Test func theFirstThingYouDoGivesEveryBoxItsPlace() {
        var doing = Doing()
        let before = BoardLayout(start, width: 860)
        let deed = doing.does(.placed([.box("c"): rect(500, 500)], drawings: [:]))
        #expect(doing.box("c")?.place == rect(500, 500))
        for key in ["a", "b", "d"] { #expect(doing.box(key)?.place == before.rect(key).saved) }
        #expect(deed?.places.count == 4)
        // After that only what you move is saved.
        let next = doing.does(.placed([.box("a"): rect(0, 900)], drawings: [:]))
        #expect(next?.places == ["a": rect(0, 900)])
    }

    @Test func aNewBoxComesWithItsArrowAndIsMarked() {
        var doing = Doing()
        let new = BoardSaid.NewBox(
            shape: .note, text: "Sam has a van", place: rect(0, 300), from: .box("c"))
        let deed = doing.does(.added(new))
        #expect(doing.box("new1")?.color == .sand && doing.box("new1")?.shape == .note)
        #expect(doing.board.arrows.last?.ref == .arrow("c", "new1"))
        #expect(deed?.picked == [.box("new1")])
        // The box it was to start at may be gone by then.
        let loose = BoardSaid.NewBox(
            shape: .box, text: "x", place: rect(0, 0), from: .box("gone"))
        #expect(doing.does(.added(loose))?.arrows == [])
        #expect(doing.box("new2")?.color == nil)
    }

    @Test func twoBoxesAreJoinedOnce() {
        var doing = Doing()
        #expect(doing.does(.joined(.box("a"), .box("d")))?.arrows.count == 1)
        for ends in [("a", "d"), ("a", "a"), ("a", "gone")] {
            #expect(doing.does(.joined(.box(ends.0), .box(ends.1))) == nil)
        }
        #expect(doing.does(.joined(.box("d"), .box("a")))?.arrows.count == 1)
    }

    @Test func aBoxGoesWithItsArrowsAndAGroupWithItsLastBox() {
        var doing = Doing()
        let deed = doing.does(.removed([.box("b"), .group("group Home"), .box("gone")]))
        #expect(deed?.removed == [.box("b")] && deed?.places["b"] == nil)
        #expect(doing.board.boxes.map(\.key) == ["a", "c", "d"] && doing.board.arrows == [])
        #expect(doing.board.groups.count == 1)
        #expect(doing.does(.removed([.group("group Home")])) == nil)
        _ = doing.does(.removed([.box("a")]))
        #expect(doing.board.groups == [])
        var other = Doing()
        _ = other.does(.removed([.arrow("a", "b")]))
        #expect(other.board.arrows.map(\.ref) == [.arrow("b", "c")])
    }

    @Test func aCopyHasItsArrowsAndWordsButNoGroup() {
        var doing = Doing()
        _ = doing.does(.drew([BoardPoint(x: 1, y: 2), BoardPoint(x: 9, y: 9)]))
        let line = doing.board.drawings[0].part
        let deed = doing.does(.copied([.box("a"), .box("b"), .drawing(line), .arrow("a", "b")]))
        let copy = doing.board.arrows.last
        #expect(copy?.ref == .arrow("new1", "new2") && copy?.text == "then")
        #expect(doing.box("new1")?.text == "a" && doing.box("new1")?.group == nil)
        let step = BoardPoint(x: 24, y: 24)
        #expect(doing.box("new1")?.place == doing.box("a")?.place?.moved(by: step))
        #expect(doing.board.drawings.last?.points.first == BoardPoint(x: 25, y: 26))
        #expect(deed?.picked.count == 3)
        #expect(doing.does(.copied([.arrow("a", "b")])) == nil)
    }

    @Test func boxesAreLinedUpTheWayTheyStand() {
        var doing = Doing(
            board(
                [],
                places: ["a": rect(0, 10), "b": rect(400, 0), "c": rect(150, 30, 80)],
                alone: ["a", "b", "c"]))
        _ = doing.does(.linedUp([.box("a"), .box("b"), .box("c")]))
        #expect(doing.box("a")?.place == rect(0, 0))
        #expect(doing.box("c")?.place == rect(148, 0, 80))
        #expect(doing.box("b")?.place == rect(276, 0))
        #expect(doing.does(.linedUp([.box("a")])) == nil)
        _ = doing.does(
            .placed([.box("b"): rect(20, 500), .box("a"): rect(0, 100)], drawings: [:]))
        _ = doing.does(.linedUp([.box("a"), .box("b")]))
        #expect(doing.box("b")?.place == rect(0, 208))
    }

    @Test func aGroupGetsANameNoOtherHas() {
        var doing = Doing()
        _ = doing.does(.grouped([.box("c"), .box("d")]))
        _ = doing.does(.grouped([.box("d")]))
        #expect(doing.board.groups.map(\.name) == ["Home", "Group", "Group 2"])
        _ = doing.does(.ungrouped([.box("a"), .box("b"), .box("d")]))
        #expect(doing.board.groups.map(\.name) == ["Group"])
        #expect(doing.box("a")?.group == nil && doing.box("c")?.group != nil)
        #expect(doing.does(.grouped([.group("group Home")])) == nil)
    }

    @Test func aColorIsGivenToTheBoxesThatDoNotHaveIt() {
        var doing = Doing()
        #expect(doing.does(.colored([.box("a"), .box("gone")], .rose))?.colors == ["a": .rose])
        #expect(doing.does(.colored([.box("a")], .rose)) == nil)
        #expect(doing.does(.colored([.box("a"), .box("b")], .rose))?.colors == ["b": .rose])
    }

    @Test func tidyingUpTakesThePlacesAway() {
        var doing = Doing()
        _ = doing.does(.placed([.box("c"): rect(500, 500)], drawings: [:]))
        #expect(doing.does(.tidied)?.isTidied == true)
        #expect(!doing.board.isByHand)
        #expect(doing.does(.tidied)?.places == [:])
        var empty = Doing(Board(title: "", way: .down, boxes: []))
        #expect(empty.does(.tidied) == nil)
    }

    /// Code moved a line out of the way of the boxes. The next thing you do
    /// keeps it where you see it.
    @Test func aLineKeepsThePlaceYouSeeItIn() {
        var doing = Doing()
        _ = doing.does(.drew([BoardPoint(x: 1, y: 2), BoardPoint(x: 9, y: 9)]))
        _ = doing.does(.tidied)
        let seen = BoardLayout(doing.board, width: 860).drawings[0].shift
        #expect(seen.y > 50)
        _ = doing.does(.colored([.box("a")], .blue))
        #expect(doing.board.drawings[0].shift == seen)
        let ref = BoardRef.drawing(doing.board.drawings[0].part)
        _ = doing.does(.placed([:], drawings: [ref: BoardPoint(x: 3, y: 4)]))
        #expect(doing.board.drawings[0].shift == BoardPoint(x: 3, y: 4))
        _ = doing.does(.removed([ref]))
        #expect(doing.board.drawings == [])
    }

    @Test func aDeedIsAskedForByThePartsThatAreSaved() throws {
        var doing = Doing()
        _ = doing.does(.placed([.box("c"): rect(500.5, 500)], drawings: [:]))
        let moved = try asked(doing.deed, on: start)
        guard case .object(let boxes)? = moved["boxes"] else { throw Missing() }
        #expect(boxes.count == 4 && moved.count == 1)
        #expect(
            boxes["box c"]
                == .object([
                    "at": .object([
                        "x": .double(500.5), "y": .int(500), "w": .int(100),
                        "h": .int(60),
                    ])
                ]))

        // A new thing is asked for as new, and by its part once it is saved.
        let new = BoardSaid.NewBox(shape: .oval, text: "Go", place: rect(1, 2), from: .box("a"))
        _ = doing.does(.added(new))
        let added = try asked(doing.deed, on: start)
        guard case .object(let parts)? = added["add"], case .array(let made)? = parts["boxes"],
            case .object(let box) = made[0]
        else { throw Missing() }
        #expect(box["id"] == .string("new1") && box["shape"] == .string("oval"))
        #expect(box["text"] == .string("Go") && box["at"] != nil)
        #expect(
            parts["arrows"]
                == .array([
                    .object(["from": .string("a"), "to": .string("new1"), "text": .string("")])
                ]))
        _ = doing.does(.removed([.box("new1"), .arrow("b", "c")]))
        var saved = start
        saved.boxes.append(.init(part: "p-9", key: "new1", text: "Go"))
        #expect(
            try asked(doing.deed, on: saved)["remove"]
                == .array([.string("arrow 1"), .string("p-9")]))
        // Somebody else took it out meanwhile, so nothing is left to ask for.
        #expect(BoardDeed(removed: [.box("new1")]).asked(on: start) == nil)
    }

    @Test func aNewLineIsFoundAgainOnceItIsSaved() throws {
        let points = [BoardPoint(x: 1, y: 2), BoardPoint(x: 9, y: 9.5)]
        var doing = Doing()
        _ = doing.does(.drew(points))
        #expect(
            try asked(doing.deed, on: start)["add"]
                == .object([
                    "drawings": .array([
                        .object([
                            "points": .array([
                                .array([.int(1), .int(2)]), .array([.int(9), .double(9.5)]),
                            ])
                        ])
                    ])
                ]))
        let ref = BoardRef.drawing(doing.board.drawings[0].part)
        _ = doing.does(.placed([:], drawings: [ref: BoardPoint(x: 3, y: 4)]))
        var saved = start
        saved.drawings = [.init(part: "p-7", points: points)]
        #expect(saved.part(of: ref) == "p-7")
        guard case .object(let looks)? = try asked(doing.deed, on: saved)["boxes"] else {
            throw Missing()
        }
        #expect(looks == ["p-7": .object(["at": .object(["x": .int(3), "y": .int(4)])])])
    }

    @Test func groupingAndTidyingAreAskedFor() throws {
        var doing = Doing()
        _ = doing.does(.placed([.box("c"): rect(500, 500)], drawings: [:]))
        _ = doing.does(.grouped([.box("c"), .box("d")]))
        #expect(
            try asked(doing.deed, on: start)["group"]
                == .object([
                    "name": .string("Group"),
                    "boxes": .array([.string("box c"), .string("box d")]),
                ]))
        _ = doing.does(.tidied)
        #expect(try asked(doing.deed, on: start) == ["tidy": .bool(true)])
    }

    @Test func whatWasCopiedIsPastedAsItWasAndFurtherEachTime() throws {
        var doing = Doing()
        let places: [BoardRef: BoardRect] = [.box("a"): rect(0, 0), .box("b"): rect(200, 0)]
        _ = doing.does(.placed(places, drawings: [:]))
        var clip = doing.board.held(
            [.box("a"), .box("b")], on: BoardLayout(doing.board, width: 860))
        // It can be pasted also when what was copied is gone.
        _ = doing.does(.removed([.box("a"), .box("b")]))
        var made = 0
        for step in [24.0, 48] {
            let deed = try #require(
                doing.board.pasted(&clip, on: BoardLayout(doing.board, width: 860)) {
                    made += 1
                    return "copy\(made)"
                })
            doing.board = doing.board.with(deed)
            #expect(deed.boxes.map(\.place) == [rect(step, step), rect(200 + step, step)])
            #expect(deed.boxes.map(\.text) == ["a", "b"] && deed.arrows.map(\.text) == ["then"])
            #expect(deed.picked == deed.boxes.map { .box($0.key) })
        }
        #expect(made == 4 && doing.board.boxes.count == 6)
    }

    @Test func aPasteOnABoardLaidOutByCodeGivesEveryBoxItsPlace() throws {
        let layout = BoardLayout(start, width: 860)
        var clip = start.held([.box("d")], on: layout)
        let deed = try #require(start.pasted(&clip, on: layout) { "copy" })
        #expect(deed.places["a"] == layout.rect("a").saved && deed.places.count == 4)
        var nothing = start.held([.box("gone")], on: layout)
        #expect(start.pasted(&nothing, on: layout) { "copy" } == nil)
    }

    @Test func wordsGoOnWhatIsThere() {
        let words: [BoardRef: String] = [
            .box("a"): "", .box("c"): "See", .group("group Home"): "House",
            .arrow("b", "c"): "last", .box("gone"): "x",
        ]
        let now = start.with(words: words)
        #expect(now.boxes.map(\.text) == ["b", "See", "d"])
        // A box that was drawn without words stays when another is typed on.
        var drawn = start
        drawn.boxes[3].text = ""
        #expect(drawn.with(words: words).boxes.map(\.text) == ["b", "See", ""])
        #expect(now.groups.map(\.name) == ["House"] && now.arrows.map(\.text) == ["last"])
        let typed = TypedWords(ref: .box("a"), was: "a", text: "")
        #expect(typed.asked(on: start)?.kind == .remove)
        #expect(typed.asked(on: now) == nil)
        #expect(start.words(on: .drawing("x")) == nil && start.words(on: .box("a")) == "a")
    }
}

private struct Missing: Error {}

@Suite struct BoardStepsTests {
    @Test func undoAndRedoGoBetweenVersions() {
        var steps = BoardSteps(6)
        #expect(steps.back == nil && steps.forward == nil)
        steps.saved(7)
        steps.came(7)
        steps.saved(8)
        #expect(steps.back == 7)
        steps.wentBack(as: 9)
        #expect(steps.back == 6 && steps.forward == 8)
        // What Undo saved is read later, and is no new step.
        steps.came(9)
        #expect(steps.back == 6 && steps.forward == 8)
        steps.wentBack(as: 10)
        #expect(steps.back == nil && steps.forward == 7)
        steps.wentForward(as: 11)
        #expect(steps.back == 6 && steps.forward == 8)
        // Something new takes the place of what was undone.
        steps.saved(12)
        #expect(steps.back == 7 && steps.forward == nil && steps.newest == 12)
    }

    @Test func aChangeOfAChatIsAStepOfItsOwn() {
        var steps = BoardSteps(6)
        steps.came(7)
        #expect(steps.back == 6)
        // 8 is the chat's too, though only 9 is known to be saved from here.
        steps.saved(9)
        #expect(steps.back == 8)
    }
}
