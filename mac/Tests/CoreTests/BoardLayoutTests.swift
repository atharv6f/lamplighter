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

/// Whether a piece of one way lies along a piece of the other.
private func shareALine(_ one: [BoardPoint], _ other: [BoardPoint]) -> Bool {
    func overlap(_ a: Double, _ b: Double, _ c: Double, _ d: Double) -> Bool {
        min(max(a, b), max(c, d)) > max(min(a, b), min(c, d)) + 1
    }
    return zip(one, one.dropFirst()).contains { a, b in
        zip(other, other.dropFirst()).contains { c, d in
            let down = a.x == b.x && c.x == d.x && a.x == c.x
            let across = a.y == b.y && c.y == d.y && a.y == c.y
            return (down && overlap(a.y, b.y, c.y, d.y)) || (across && overlap(a.x, b.x, c.x, d.x))
        }
    }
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

    /// Two arrows on one line look like one. The "no" would then seem to come
    /// from the box before the question.
    @Test(
        arguments: [
            ["In > Paid?", "Paid? > Refund: yes", "Paid? > Ask: no", "Refund > Post"],
            [
                "Parcel comes in > Is it damaged?",
                "Is it damaged? > Send a photo to the carrier: yes",
                "Is it damaged? > Put it on the shelf: no",
                "Send a photo to the carrier > Pay the money back",
                "Put it on the shelf > Pay the money back",
            ],
        ], [Board.Way.down, .right])
    func anArrowKeepsOffTheLineOfAnother(_ arrows: [String], _ way: Board.Way) {
        let boxes = Set(
            arrows.flatMap { $0.split(separator: ":")[0].components(separatedBy: " > ") })
        let desk = arrows[0].components(separatedBy: " > ")
        let groups = boxes.map { ($0, desk.contains($0) ? "Front desk" : "Office") }
        let layout = laid(
            board(
                arrows, way: way, shapes: [desk[1]: .question],
                groups: Dictionary(uniqueKeysWithValues: groups)), width: 600)
        for (at, one) in layout.arrows.enumerated() {
            for other in layout.arrows[(at + 1)...] {
                #expect(!shareALine(one.points, other.points), "\(one.arrow), \(other.arrow)")
            }
        }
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

    @Test func stepsBeforeABranchStandStraight() {
        let layout = laid(
            board(["a > b", "b > c", "c > d", "d > wait: no", "wait > d", "d > e: yes", "e > f"]))
        for key in ["a", "b", "c"] {
            #expect(abs(layout.rect(key).middle.x - layout.rect("d").middle.x) < 2)
        }
        #expect(abs(layout.rect("e").middle.x - layout.rect("f").middle.x) < 2)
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

    @Test func aDraggedBoxKeepsItsPlaceBesideWhereItWouldStand() {
        let plain = laid(board(order))
        let moved = spot(300, 40)
        let layout = laid(board(order, spots: ["Pack": moved]))
        let step = BoardPoint(x: 300, y: 40)
        #expect(layout.rect("Pack") == plain.rect("Pack").moved(by: step))
        #expect(layout.clashes == [])
        // The others stand where they stood.
        #expect(layout.rect("Maker") == plain.rect("Maker"))
        // The first box may go, and the rest keep their form.
        let fewer = laid(board(Array(order.dropFirst()), spots: ["Pack": moved]))
        let fewerPlain = laid(board(Array(order.dropFirst())))
        #expect(fewer.rect("Pack") == fewerPlain.rect("Pack").moved(by: step))
        let first = laid(board(order, spots: ["In": moved]))
        #expect(first.rect("In") == plain.rect("In").moved(by: step))
        #expect(first.rect("Post") == plain.rect("Post"))
    }

    @Test func aBoardThatWasTurnedIsLaidOutAnew() {
        let turned = board(order, way: .right, spots: ["Pack": spot(300, 40)])
        #expect(laid(turned).rect("Pack") == laid(board(order, way: .right)).rect("Pack"))
        #expect(laid(turned).arrangement.way == .right)
        // A board too wide for the page was turned by the app, not by a chat.
        let place = Board.Spot(
            x: 300, y: 40, arrangement: .init(way: .down, sideBySide: false), boardWay: .right)
        #expect(laid(board(order, way: .right, spots: ["Pack": place])).arrangement.way == .down)
    }

    @Test func aBoxUnderADraggedOneGoesAside() {
        let plain = laid(board(order))
        let step = plain.rect("Maker").middle - plain.rect("Post").middle
        let layout = laid(board(order, spots: ["Post": spot(step.x, step.y)]))
        #expect(layout.rect("Post").middle == plain.rect("Maker").middle)
        #expect(!layout.rect("Maker").overlaps(layout.rect("Post")))
    }

    /// Boxes dropped anywhere. Two you dropped on each other stay so, and
    /// nothing else may lie on a box.
    @Test(arguments: 1...12) func whereverBoxesAreDroppedTheOthersFindRoom(_ seed: Int) {
        var numbers = Numbers(state: UInt64(seed))
        let steps = (0..<20).map { "box \($0 / 2) > box \($0 + 1)" }
        var spots: [String: Board.Spot] = [:]
        for _ in 0..<6 {
            spots["box \(Int.random(in: 0...20, using: &numbers))"] = spot(
                Double(Int.random(in: -300...300, using: &numbers)),
                Double(Int.random(in: -300...300, using: &numbers)))
        }
        let layout = laid(board(steps, spots: spots))
        for (at, one) in layout.boxes.enumerated() {
            for other in layout.boxes[(at + 1)...] where one.rect.overlaps(other.rect) {
                #expect(one.box.spot != nil && other.box.spot != nil)
            }
        }
    }

    @Test func aLongNameOfAGroupHasRoomBesideTheNext() {
        let layout = laid(
            board(
                ["a > b", "c > d"],
                groups: [
                    "a": "Everything we do before the van comes",
                    "b": "Everything we do before the van comes",
                    "c": "And after", "d": "And after",
                ]))
        #expect(layout.arrangement.sideBySide)
        #expect(layout.clashes == [])
    }

    /// Long arrows past every row, on a board taller than is allowed, so that
    /// comparing all of them with each other would take a minute here.
    @Test func manyLongArrowsAreOrderedInTime() {
        let steps = (0..<89).map { (from: $0, to: $0 + 1) }
        let far = (0..<61).map { (from: $0 % 9, to: 89 - $0 / 9) }
        let sizes = Array(repeating: BoardSize(width: 100, height: 40), count: 90)
        let start = ContinuousClock.now
        let rows = BoardRows(
            sizes: sizes, arrows: steps + far, way: .down, between: 60, beside: 30)
        #expect(rows.chains.count == 150)
        #expect(ContinuousClock.now - start < .seconds(30))
    }

    @Test func aBoxShutInStillHasItsArrow() {
        // Two boxes in one place: no line between them is outside both.
        let plain = laid(board(["a > b: so"]))
        let step = plain.rect("b").middle - plain.rect("a").middle
        let layout = laid(
            board(["a > b: so"], spots: ["a": spot(step.x + 5, step.y), "b": spot(5, 0)]))
        #expect(layout.arrows.count == 1)
        #expect(layout.faults > 0)
        // Its words have no line to stand on.
        #expect(layout.arrows[0].words == nil)
    }

    @Test func aBoardWithNothingOnItIsNoFault() {
        let layout = laid(board([]))
        #expect(layout.boxes.isEmpty)
        #expect(layout.faults == 0)
        #expect(laid(board([], alone: ["a"])).boxes.count == 1)
    }

    @Test func wordsBreakIntoLinesThatFit() {
        let text = BoardText(size: 14)
        #expect(text.lines("Pack the kitchen", most: 70) == ["Pack the", "kitchen"])
        #expect(text.lines("  one  \n two ", most: 200) == ["one two"])
        #expect(text.lines("", most: 70) == [])
        #expect(text.width("\u{FDFD}") > 100)
        let long = text.lines(String(repeating: "x", count: 100), most: 70)
        #expect(long.joined().count == 100)
        #expect(long.allSatisfy { text.width($0) <= 70 })
    }
}
