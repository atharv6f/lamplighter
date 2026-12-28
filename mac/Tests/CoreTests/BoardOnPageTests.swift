// What you drag and type on a whiteboard's page: it stands there at once, is
// saved after what you did before, and goes back when it can't be.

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
    /// What a read gives. Nil when the whiteboard can't be read.
    var now: ShownArtifact?
    private(set) lazy var board = BoardOnPage(
        try! shownBoard(version: 6), acts: rig.runner
    ) { [unowned self] in
        reads += 1
        return now
    }

    init() async throws {
        farEnd = await rig.link.connect()
        await board.shows(try shownBoard(version: 6))
    }

    func drag(to x: Int) async {
        await board.hear(#"{"moved":"\#(pack)","x":\#(x),"y":90}"#)
    }

    func type(_ text: String, over was: String, on part: String = pack) async {
        await board.hear(#"{"typed":"\#(part)","was":"\#(was)","text":"\#(text)"}"#)
    }

    /// Answers the next act with a refusal, and gives its params.
    func refuse(_ reason: String) async -> [String: Json] {
        let call = await sentCall(farEnd)
        await farEnd.write(
            refusalLine(callNumber(call), madeUpRefusal(reason, kind: .conflict)))
        guard case .object(let params) = call["params"] else { return [:] }
        return params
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

/// The one change of an act: its kind, its part, and the words typed there.
private func changeAsked(_ params: [String: Json]) throws -> [String?] {
    guard case .array(let changes) = params["changes"], changes.count == 1,
        case .object(let change) = changes[0]
    else { return [] }
    func text(_ json: Json?) -> String? {
        if case .string(let text)? = json { text } else { nil }
    }
    let settings = try text(change["settings"]).map {
        try JSONDecoder().decode([String: Json].self, from: Data($0.utf8))
    }
    return [text(change["kind"]), text(change["part"]), text(settings?["text"])]
}

/// The board of the tests with other words on its second box, or without it.
private func boardNow(_ words: String?, version: Int) throws -> ShownArtifact {
    let shown = try shownBoard(version: version)
    return ShownArtifact(
        artifact: shown.artifact, version: version, look: shown.look,
        parts: shown.parts.compactMap { part in
            guard part.id == pack else { return part }
            return words.map {
                ArtifactPart(
                    id: part.id, kind: part.kind, parent: part.parent, name: part.name,
                    settings: part.settings, body: ["text": .string($0)])
            }
        })
}

private let group = "p-000000000002"
private let arrow = "p-000000000005"
private let bothChanged =
    "This changed while you were typing. What you typed is what stands here now."

@Suite @MainActor struct BoardWordsTests {
    @Test(.timeLimit(.minutes(1))) func typedWordsAreShownAtOnceAndSaved() async throws {
        let dragging = try await Dragging()
        async let first: Void = dragging.type("Wrap it", over: "Pack it")
        let sent = await dragging.save(as: 7)
        #expect(sent["version"] == .int(6))
        #expect(try changeAsked(sent) == ["arrange", pack, "Wrap it"])
        await first
        #expect(dragging.board.text?.contains(">Wrap it<") == true)
        // A read from before the save still has the old words.
        await dragging.board.shows(try shownBoard(version: 6))
        #expect(dragging.board.text?.contains(">Wrap it<") == true)
        // Typed again before the new words are read, on the version they are in.
        async let second: Void = dragging.type("Wrap it well", over: "Wrap it")
        #expect(await dragging.save(as: 8)["version"] == .int(7))
        await second
        #expect(dragging.board.note == nil)
        await dragging.board.shows(try boardNow("Wrap it well", version: 8))
        #expect(dragging.board.text?.contains(">Wrap it well<") == true)
    }

    @Test(.timeLimit(.minutes(1))) func anArrowAndAGroupAreTypedOnToo() async throws {
        let dragging = try await Dragging()
        async let first: Void = dragging.type("The shop", over: "Shop", on: group)
        #expect(
            try changeAsked(await dragging.save(as: 7)) == ["arrange", group, "The shop"])
        await first
        async let second: Void = dragging.type("", over: "yes", on: arrow)
        #expect(try changeAsked(await dragging.save(as: 8)) == ["arrange", arrow, ""])
        await second
        let page = try #require(dragging.board.text)
        #expect(page.contains(">The shop<") && !page.contains(">yes<"))
        #expect(page.contains("data-part=\"\(arrow)\""))
    }

    @Test(.timeLimit(.minutes(1))) func aBoxWithNoWordsLeftIsTakenOut() async throws {
        let dragging = try await Dragging()
        async let typing: Void = dragging.type("", over: "Pack it")
        let sent = await dragging.save(as: 7)
        #expect(try changeAsked(sent) == ["remove", pack, nil])
        await typing
        let page = try #require(dragging.board.text)
        #expect(!page.contains(pack) && !page.contains(arrow))
    }

    @Test(.timeLimit(.minutes(1))) func nothingIsSavedWhenNothingChanged() async throws {
        let dragging = try await Dragging()
        let drawings = dragging.board.drawings
        await dragging.type("Pack it", over: "Pack it")
        await dragging.type("", over: "Shop", on: group)
        await dragging.type("Up", over: "", on: "p-000000000001")
        await dragging.type("Up", over: "", on: "p-ffffffffffff")
        #expect(dragging.board.drawings == drawings + 4)
        // The next act is this one, so none was sent before it.
        async let last: Void = dragging.type("Wrap it", over: "Pack it")
        #expect(try changeAsked(await dragging.save(as: 7)) == ["arrange", pack, "Wrap it"])
        await last
    }

    @Test(.timeLimit(.minutes(1))) func wordsGoOverSomebodyElsesAndItIsSaid() async throws {
        // The app didn't know yet that the box was changed.
        let dragging = try await Dragging()
        dragging.now = try boardNow("Box it up", version: 8)
        async let first: Void = dragging.type("Wrap it", over: "Pack it")
        _ = await dragging.refuse("changed_since_shown")
        let again = await dragging.save(as: 9)
        await first
        #expect(again["version"] == .int(8))
        #expect(try changeAsked(again) == ["arrange", pack, "Wrap it"])
        #expect(dragging.board.note == bothChanged)

        // It knew, and the page kept what you were typing on.
        let other = try await Dragging()
        await other.board.shows(try boardNow("Box it up", version: 8))
        async let second: Void = other.type("Wrap it", over: "Pack it")
        #expect(await other.save(as: 9)["version"] == .int(8))
        await second
        #expect(other.board.note == bothChanged)
    }

    @Test(.timeLimit(.minutes(1))) func aBoxSomebodyElseChangedIsNotTakenOut() async throws {
        let stays = "This changed while you were typing, so it's still here."
        let dragging = try await Dragging()
        async let first: Void = dragging.type("", over: "Pack it")
        #expect(
            try changeAsked(await dragging.refuse("changed_since_shown")) == ["remove", pack, nil])
        await first
        #expect(dragging.board.note == stays)
        #expect(dragging.board.text?.contains(pack) == true)

        await dragging.board.shows(try boardNow("Box it up", version: 8))
        await dragging.type("", over: "Pack it")
        #expect(dragging.board.note == stays)
        #expect(dragging.board.text?.contains(">Box it up<") == true)
    }

    @Test(.timeLimit(.minutes(1))) func wordsThatAreNotSavedAreShownWithTheReason() async throws {
        let dragging = try await Dragging()
        async let first: Void = dragging.type("Wrap it", over: "Pack it")
        _ = await dragging.refuse("bad_change")
        await first
        #expect(dragging.board.note == "made-up words You typed: “Wrap it”")
        #expect(dragging.board.text?.contains(">Pack it<") == true)

        // The box was taken out by somebody else.
        dragging.now = try boardNow(nil, version: 8)
        async let second: Void = dragging.type("Wrap it", over: "Pack it")
        _ = await dragging.refuse("changed_since_shown")
        await second
        #expect(
            dragging.board.note
                == "This was taken out while you were typing. You typed: “Wrap it”")
    }

    @Test(.timeLimit(.minutes(1))) func whatIsStillTypedIsSavedWhenThePageCloses() async throws {
        let dragging = try await Dragging()
        await dragging.board.hear(#"{"draft":"\#(pack)","was":"Pack it","text":"Wrap"}"#)
        #expect(dragging.board.text?.contains(">Pack it<") == true)
        async let leaving: Void = dragging.board.leaves()
        #expect(try changeAsked(await dragging.save(as: 7)) == ["arrange", pack, "Wrap"])
        await leaving
        // Escape ends a draft, and then nothing is left to save.
        await dragging.board.hear(#"{"draft":"\#(pack)","was":"Wrap","text":"Wrap it"}"#)
        await dragging.board.hear("{}")
        let drawings = dragging.board.drawings
        await dragging.board.leaves()
        #expect(dragging.board.drawings == drawings)
        // A box whose words were just cleared isn't taken out.
        await dragging.board.hear(#"{"draft":"\#(pack)","was":"Wrap","text":""}"#)
        await dragging.board.leaves()
        #expect(dragging.board.drawings == drawings)
    }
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
        #expect(dragging.board.note == nil)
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
        #expect(dragging.board.note == "made-up words The box went back.")
        #expect(dragging.reads == 1)
        async let again: Void = dragging.drag(to: 410)
        _ = await dragging.save(as: 7)
        await again
        #expect(dragging.board.note == nil)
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
        let board = BoardOnPage(try shownBoard(), acts: nil) { nil }
        #expect(board.firstText == nil)
        await board.shows(try shownBoard())
        #expect(board.firstText == board.text)
        #expect(board.text?.contains("class=\"movable\"") == false)
    }
}
