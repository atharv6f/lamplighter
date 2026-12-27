// Where everything on a whiteboard stands: nothing lies on anything else,
// the arrows go the way the board goes, and a dragged box stays put.

import Foundation
import Testing

@testable import Core

private let order = [
    "In > Stock?", "Stock? > Pack: yes", "Stock? > Maker: no", "Maker > Pack", "Pack > Post",
]

private func laid(_ board: Board, width: Double = 860) -> BoardLayout {
    BoardLayout(board, width: width)
}

/// Numbers that look random and are the same on every run.
private struct Numbers: RandomNumberGenerator {
    var state: UInt64
    mutating func next() -> UInt64 {
        state = state &* 6_364_136_223_846_793_005 &+ 1_442_695_040_888_963_407
        return state ^ (state >> 31)
    }
}

@Suite struct BoardLayoutTests {
    @Test(arguments: [
        board(order), board(order, way: .right),
        // Round in a circle, both ways between two, and past what is between.
        board(["a > b", "b > c", "c > a: again", "a > d", "d > a: back"]),
        board(["a > b", "b > c", "c > d", "a > d: straight on", "a > c"]),
        board([], alone: ["a", "b", "c"]),
        board(
            ["a > b", "b > c: approved", "c > d", "d > b: change", "c > e"],
            groups: ["a": "Design", "b": "Design", "c": "Workshop", "d": "Workshop"]),
        board(["a > b", "note > b"], shapes: ["note": .note, "free": .note], alone: ["free"]),
    ])
    func nothingLiesOnAnythingElse(_ board: Board) {
        let layout = laid(board)
        #expect(layout.clashes == [])
        #expect(layout.faults == 0)
        #expect(layout.boxes.count == board.boxes.count)
        #expect(layout.arrows.count == board.arrows.count)
        for box in layout.boxes { #expect(layout.frame.joined(with: box.rect) == layout.frame) }
    }

    /// Boards with no plan to them, up to half of what one may hold.
    @Test(arguments: 1...12) func aTangleHasNoClashesEither(_ seed: Int) {
        var numbers = Numbers(state: UInt64(seed))
        let count = Int.random(in: 4...30, using: &numbers)
        var lines: Set<String> = []
        for _ in 0..<(count * 3 / 2) {
            let from = Int.random(in: 0..<count, using: &numbers)
            let to = Int.random(in: 0..<count, using: &numbers)
            if from != to { lines.insert("box \(from) > box \(to): \(from % 3 == 0 ? "so" : "")") }
        }
        let groups = Dictionary(
            uniqueKeysWithValues: (0..<count).filter { seed % 2 == 0 && $0 % 4 < 2 }.map {
                ("box \($0)", "Team \($0 % 4)")
            })
        #expect(laid(board(lines.sorted(), groups: groups)).clashes == [])
    }

    @Test func theArrowsGoTheWayTheBoardGoes() {
        let down = laid(board(["a > b", "b > c"]))
        #expect(down.rect("a").bottom < down.rect("b").top)
        #expect(down.rect("b").bottom < down.rect("c").top)
        let right = laid(board(["a > b", "b > c"], way: .right))
        #expect(right.rect("a").right < right.rect("b").left)
        #expect(right.rect("b").right < right.rect("c").left)
    }

    @Test func aRowTooLongForThePageTurnsDown() {
        let steps = (0..<12).map { "step \($0) > step \($0 + 1)" }
        let long = laid(board(steps, way: .right))
        #expect(long.arrangement.way == .down)
        #expect(long.frame.width <= 860)
        #expect(laid(board(Array(steps.prefix(3)), way: .right)).arrangement.way == .right)
    }

    @Test func anArrowMeetsTheEdgesOfItsBoxes() {
        let layout = laid(board(["a > b: yes"], shapes: ["a": .question]))
        let arrow = layout.arrows[0]
        #expect(abs(arrow.points[0].y - layout.rect("a").bottom) < 0.01)
        #expect(abs(arrow.points[1].y - layout.rect("b").top) < 0.01)
        #expect(arrow.lines == ["yes"])
    }

    @Test func aGroupHoldsItsBoxesAndNoOther() {
        let layout = laid(
            board(["a > b", "b > c"], groups: ["a": "Before", "b": "Before", "c": "After"]))
        #expect(layout.groups.map(\.group.name) == ["Before", "After"])
        for group in layout.groups {
            for box in layout.boxes {
                #expect(group.rect.overlaps(box.rect) == (box.box.group == group.group.part))
            }
        }
        #expect(!layout.groups[0].rect.overlaps(layout.groups[1].rect))
    }

    @Test func aNoteThatIsAboutABoxMovesNoStep() {
        let steps = laid(board(["a > b", "b > c"]))
        let noted = laid(board(["a > b", "b > c", "note > c"], shapes: ["note": .note]))
        for key in ["a", "b", "c"] {
            #expect(noted.rect(key).middle.y == steps.rect(key).middle.y)
        }
    }

    @Test func aDraggedBoxStaysWhereItWasPutWhateverComesAndGoes() {
        let spot = Board.Spot(x: 300, y: 40, arrangement: .init(way: .down, sideBySide: false))
        let layout = laid(board(order, spots: ["Pack": spot]))
        #expect(layout.rect("Pack").middle == BoardPoint(x: 300, y: 40))
        #expect(layout.clashes == [])
        // The others stand where they stood.
        #expect(layout.rect("Maker") == laid(board(order)).rect("Maker"))
        let more = laid(board(order + ["Post > Done", "In > Bill"], spots: ["Pack": spot]))
        #expect(more.rect("Pack").middle == BoardPoint(x: 300, y: 40))
        // The first box is what the others are measured from, also when it is
        // the one that was dragged.
        let first = laid(board(order, spots: ["In": spot]))
        #expect(first.rect("In").middle == BoardPoint(x: 300, y: 40))
        #expect(first.rect("Post") == laid(board(order)).rect("Post"))
    }

    @Test func aBoxUnderADraggedOneGoesAside() {
        let plain = laid(board(order))
        let under = plain.rect("Maker").middle
        let spot = Board.Spot(x: under.x, y: under.y, arrangement: plain.arrangement)
        let layout = laid(board(order, spots: ["Post": spot]))
        #expect(layout.rect("Post").middle == under)
        #expect(!layout.rect("Maker").overlaps(layout.rect("Post")))
    }

    @Test func aBoxShutInStillHasItsArrow() {
        let arrangement = Board.Arrangement(way: .down, sideBySide: false)
        // Two boxes in one place: no line between them is outside both.
        let spot = Board.Spot(x: 0, y: 200, arrangement: arrangement)
        let layout = laid(board(["a > b"], spots: ["a": spot, "b": spot]))
        #expect(layout.arrows.count == 1)
        #expect(layout.faults > 0)
    }

    @Test func aBoardWithNothingOnItIsNoFault() {
        let layout = laid(board([]))
        #expect(layout.boxes.isEmpty)
        #expect(layout.faults == 0)
        #expect(laid(board([], alone: ["a"])).rect("a").middle == BoardPoint(x: 0, y: 0))
    }

    @Test func wordsBreakIntoLinesThatFit() {
        let text = BoardText(size: 14)
        #expect(text.lines("Pack the kitchen", most: 70) == ["Pack the", "kitchen"])
        #expect(text.lines("  one  \n two ", most: 200) == ["one two"])
        #expect(text.lines("", most: 70) == [])
        let long = text.lines(String(repeating: "x", count: 100), most: 70)
        #expect(long.joined().count == 100)
        #expect(long.allSatisfy { text.width($0) <= 70 })
    }
}
