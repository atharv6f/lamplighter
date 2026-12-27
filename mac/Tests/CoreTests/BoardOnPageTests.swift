// A box dragged on a whiteboard's page: it stands there at once, is saved
// after the ones before it, and goes back when it can't be.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let pack = "p-000000000004"

/// A whiteboard a test drags on, with a service the test plays.
@MainActor private final class Dragging {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    private(set) var reads = 0
    private(set) lazy var board = BoardOnPage(
        try! shownBoard(version: 6), acts: rig.runner
    ) { [unowned self] in reads += 1 }

    init() async throws {
        farEnd = await rig.link.connect()
        await board.shows(try shownBoard(version: 6))
    }

    func drag(to x: Int) async {
        await board.hear(#"{"moved":"\#(pack)","x":\#(x),"y":90}"#)
    }

    /// Answers the next act as saved in a version, and gives its params.
    func save(as version: Int) async -> [String: Json] {
        let call = await sentCall(farEnd)
        await farEnd.write(
            resultLine(callNumber(call), ArtifactChangeReturns(version: version, atPos: 1)))
        guard case .object(let params) = call["params"] else { return [:] }
        return params
    }

    /// The transform-free place of the dragged box's left edge in the page.
    var place: String? {
        board.text?.components(separatedBy: "data-part=\"\(pack)\"").last?
            .components(separatedBy: "<rect x=\"").dropFirst().first?
            .components(separatedBy: "\"").first
    }
}

/// The place in the one change of an act.
private func placeAsked(_ params: [String: Json]) throws -> Board.Spot? {
    guard case .array(let changes) = params["changes"], changes.count == 1,
        case .object(let change) = changes[0], change["kind"] == .string("arrange"),
        change["part"] == .string(pack), case .string(let settings) = change["settings"]
    else { return nil }
    let asked = try JSONDecoder().decode([String: Json].self, from: Data(settings.utf8))
    return asked["at"].flatMap(Board.Spot.init)
}

@Suite @MainActor struct BoardOnPageTests {
    @Test(.timeLimit(.minutes(1))) func aDraggedBoxIsSavedAndStaysThere() async throws {
        let dragging = try await Dragging()
        let before = dragging.place
        async let first: Void = dragging.drag(to: 400)
        let sent = await dragging.save(as: 7)
        await first
        #expect(sent["version"] == .int(6))
        #expect(try placeAsked(sent) == spot(400, 90, way: .right, sideBySide: true))
        let there = dragging.place
        #expect(there != before)
        #expect(dragging.reads == 1)
        // A read from before the save has the box in its old place.
        await dragging.board.shows(try shownBoard(version: 6))
        #expect(dragging.place == there)

        // The next is made on the one before, though it isn't shown yet, and
        // is measured from where the box stands now.
        async let second: Void = dragging.drag(to: 20)
        let next = await dragging.save(as: 9)
        await second
        #expect(next["version"] == .int(7))
        #expect(try placeAsked(next) == spot(420, 180, way: .right, sideBySide: true))
        // Version 8 was somebody else's. This box is as it was saved in 9.
        async let third: Void = dragging.drag(to: 20)
        #expect(await dragging.save(as: 10)["version"] == .int(9))
        await third
        #expect(dragging.board.notSaved == nil)
        // From here on, what is read is what is shown.
        await dragging.board.shows(try shownBoard(version: 10))
        #expect(dragging.place == before)
        async let last: Void = dragging.drag(to: 5)
        #expect(await dragging.save(as: 11)["version"] == .int(10))
        await last
    }

    @Test(.timeLimit(.minutes(1))) func aBoxDraggedAgainBeforeItsTurnIsSavedOnce() async throws {
        let dragging = try await Dragging()
        async let first: Void = dragging.drag(to: 10)
        let call = await sentCall(dragging.farEnd)
        async let more: [Void] = withTaskGroup { group in
            for _ in 0..<20 { group.addTask { await dragging.drag(to: 10) } }
            return await group.reduce(into: []) { $0.append($1) }
        }
        while dragging.board.drawings < 3 { await Task.yield() }
        await dragging.farEnd.write(
            resultLine(callNumber(call), ArtifactChangeReturns(version: 7, atPos: 1)))
        let sent = await dragging.save(as: 8)
        #expect(try placeAsked(sent) == spot(210, 21 * 90, way: .right, sideBySide: true))
        await first
        _ = await more
        #expect(dragging.reads == 1)
    }

    @Test(.timeLimit(.minutes(1))) func aBoxThatIsNotSavedGoesBackAndSaysWhy() async throws {
        let dragging = try await Dragging()
        let before = dragging.place
        async let drag: Void = dragging.drag(to: 400)
        let call = await sentCall(dragging.farEnd)
        #expect(dragging.place != before)
        await dragging.farEnd.write(
            refusalLine(callNumber(call), madeUpRefusal("changed_since_shown", kind: .conflict)))
        await drag
        #expect(dragging.place == before)
        #expect(dragging.board.notSaved == "made-up words The box went back.")
        #expect(dragging.reads == 1)
        async let again: Void = dragging.drag(to: 410)
        _ = await dragging.save(as: 7)
        await again
        #expect(dragging.board.notSaved == nil)
    }

    @Test(.timeLimit(.minutes(1))) func onlyABoxOfThisBoardIsMoved() async throws {
        let dragging = try await Dragging()
        let drawings = dragging.board.drawings
        for part in ["p-000000000005", "p-ffffffffffff"] {
            await dragging.board.hear(#"{"moved":"\#(part)","x":1,"y":2}"#)
        }
        // Each of them has the page draw the same again, as Escape does and a
        // box let go too far away or where it stood.
        #expect(dragging.board.drawings == drawings + 2)
        for said in [
            "{}", #"{"moved":"\#(pack)","x":0,"y":0}"#, #"{"moved":"\#(pack)","x":9e6,"y":0}"#,
        ] {
            await dragging.board.hear(said)
        }
        #expect(dragging.board.drawings == drawings + 5)
        await dragging.board.hear("nonsense")
        #expect(dragging.board.drawings == drawings + 5)
    }

    @Test func aBoardThatIsOnlyReadDrawsBoxesThatStay() async throws {
        let board = BoardOnPage(try shownBoard(), acts: nil) {}
        #expect(board.firstText == nil)
        await board.shows(try shownBoard())
        #expect(board.firstText == board.text)
        #expect(board.text?.contains("class=\"movable\"") == false)
    }
}
