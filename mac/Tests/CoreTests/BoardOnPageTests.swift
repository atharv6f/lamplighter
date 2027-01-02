// What you do on a whiteboard's page: it stands there at once, is saved after
// what you did before, and goes back when it can't be.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let root = "p-000000000001"
private let pack = "p-000000000004"

/// A whiteboard a test works on, with a service the test plays.
@MainActor private final class Working {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    private(set) var reads = 0
    /// What a read gives. Nil when the whiteboard can't be read.
    var now: ShownArtifact?
    private var keys = 0
    private(set) lazy var board = BoardOnPage(
        try! shownBoard(version: 6), acts: rig.runner,
        newKey: { [unowned self] in
            keys += 1
            return "new\(keys)"
        }
    ) { [unowned self] in
        reads += 1
        return now
    }

    init() async throws {
        farEnd = await rig.link.connect()
        await board.shows(try shownBoard(version: 6))
    }

    func move(to x: Int) async {
        await board.hear(#"{"do":"place","at":{"box:b2":[\#(x),90,146,60]}}"#)
    }

    func does(_ name: String, _ refs: String...) async {
        let list = refs.map { "\"\($0)\"" }.joined(separator: ",")
        await board.hear(#"{"do":"\#(name)","refs":[\#(list)]}"#)
    }

    func type(_ text: String, over was: String, on ref: String = "box:b2") async {
        await board.hear(typedText(text, over: was, on: ref))
    }

    func draft(_ text: String, over was: String) async {
        await board.hear(#"{"do":"draft","draft":\#(typedText(text, over: was, on: "box:b2"))}"#)
    }

    private func typedText(_ text: String, over was: String, on ref: String) -> String {
        #"{"do":"typed","refs":["\#(ref)"],"was":"\#(was)","text":"\#(text)"}"#
    }

    /// Answers the next act with a refusal, and gives its params.
    func refuse(_ reason: String) async -> [String: Json] {
        let call = await sentCall(farEnd)
        await farEnd.write(
            refusalLine(callNumber(call), madeUpRefusal(reason, kind: .conflict)))
        return params(call)
    }

    /// Answers the next act as saved in a version, and gives its params. The
    /// whiteboard is read as `then` afterwards.
    func save(as version: Int, _ then: ShownArtifact? = nil) async -> [String: Json] {
        let call = await sentCall(farEnd)
        if let then { now = then }
        await farEnd.write(
            resultLine(callNumber(call), ArtifactChangeReturns(version: version, atPos: 1)))
        return params(call)
    }

    private func params(_ call: [String: Json]) -> [String: Json] {
        if case .object(let params) = call["params"] { params } else { [:] }
    }

    /// The left edge of the second box in the page.
    var left: Double? {
        board.text?.components(separatedBy: "data-ref=\"box:b2\"").last?
            .components(separatedBy: "data-place=\"").dropFirst().first?
            .components(separatedBy: " ").first.flatMap(Double.init)
    }

    func shows(_ text: String) -> Bool { board.text?.contains(text) == true }
    /// Whether "Undo" or "Redo" can be pressed.
    func offers(_ step: String) -> Bool { !shows("data-do=\"\(step)\" disabled") }
}

/// The settings of the one change of an act, asked of this part.
private func settingsAsked(_ params: [String: Json], of part: String = root) throws -> [String:
    Json]
{
    guard case .array(let changes) = params["changes"], changes.count == 1,
        case .object(let change) = changes[0], change["kind"] == .string("arrange"),
        change["part"] == .string(part), case .string(let settings) = change["settings"]
    else { return [:] }
    return try JSONDecoder().decode([String: Json].self, from: Data(settings.utf8))
}

/// Where the second box is asked to stand.
private func leftAsked(_ params: [String: Json]) throws -> Double? {
    guard case .object(let boxes)? = try settingsAsked(params)["boxes"],
        case .object(let look)? = boxes[pack], case .object(let place)? = look["at"]
    else { return nil }
    return place["x"]?.number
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
private let arrowRef = "arrow:b1>b2"
private let bothChanged =
    "This changed while you were typing. What you typed is what stands here now."

@Suite @MainActor struct BoardWordsTests {
    @Test(.timeLimit(.minutes(1))) func typedWordsAreShownAtOnceAndSaved() async throws {
        let working = try await Working()
        async let first: Void = working.type("Wrap it", over: "Pack it")
        let sent = await working.save(as: 7, try boardNow("Wrap it", version: 7))
        #expect(sent["version"] == .int(6))
        #expect(try changeAsked(sent) == ["arrange", pack, "Wrap it"])
        await first
        #expect(working.board.text?.contains(">Wrap it<") == true)
        // A read from before the save still has the old words.
        await working.board.shows(try shownBoard(version: 6))
        #expect(working.board.text?.contains(">Wrap it<") == true)
        // Typed again before the new words are read, on the version they are in.
        async let second: Void = working.type("Wrap it well", over: "Wrap it")
        #expect(await working.save(as: 8)["version"] == .int(7))
        await second
        #expect(working.board.note == nil)
        await working.board.shows(try boardNow("Wrap it well", version: 8))
        #expect(working.board.text?.contains(">Wrap it well<") == true)
        // Once they are read as saved, somebody else's words show over them.
        await working.board.shows(try boardNow("Box it up", version: 9))
        #expect(working.board.text?.contains(">Box it up<") == true)
    }

    @Test(.timeLimit(.minutes(1))) func anArrowAndAGroupAreTypedOnToo() async throws {
        let working = try await Working()
        async let first: Void = working.type("The shop", over: "Shop", on: "group:" + group)
        #expect(
            try changeAsked(await working.save(as: 7)) == ["arrange", group, "The shop"])
        await first
        async let second: Void = working.type("", over: "yes", on: arrowRef)
        #expect(try changeAsked(await working.save(as: 8)) == ["arrange", arrow, ""])
        await second
        let page = try #require(working.board.text)
        #expect(page.contains(">The shop<") && !page.contains(">yes<"))
        #expect(page.contains("data-part=\"\(arrow)\""))
    }

    @Test(.timeLimit(.minutes(1))) func aBoxWithNoWordsLeftIsTakenOut() async throws {
        let working = try await Working()
        async let typing: Void = working.type("", over: "Pack it")
        let sent = await working.save(as: 7)
        #expect(try changeAsked(sent) == ["remove", pack, nil])
        await typing
        let page = try #require(working.board.text)
        #expect(!page.contains(pack) && !page.contains(arrow))
    }

    @Test(.timeLimit(.minutes(1))) func nothingIsSavedWhenNothingChanged() async throws {
        let working = try await Working()
        let drawings = working.board.drawings
        await working.type("Pack it", over: "Pack it")
        await working.type("", over: "Shop", on: "group:" + group)
        await working.type("Up", over: "", on: "group:p-ffffffffffff")
        await working.type("Up", over: "", on: "box:b9")
        #expect(working.board.drawings == drawings + 4)
        // The next act is this one, so none was sent before it.
        async let last: Void = working.type("Wrap it", over: "Pack it")
        #expect(try changeAsked(await working.save(as: 7)) == ["arrange", pack, "Wrap it"])
        await last
    }

    @Test(.timeLimit(.minutes(1))) func wordsGoOverSomebodyElsesAndItIsSaid() async throws {
        // The app didn't know yet that the box was changed.
        let working = try await Working()
        working.now = try boardNow("Box it up", version: 8)
        async let first: Void = working.type("Wrap it", over: "Pack it")
        _ = await working.refuse("changed_since_shown")
        let again = await working.save(as: 9)
        await first
        #expect(again["version"] == .int(8))
        #expect(try changeAsked(again) == ["arrange", pack, "Wrap it"])
        #expect(working.board.note == bothChanged)

        // It knew, and the page kept what you were typing on.
        let other = try await Working()
        await other.board.shows(try boardNow("Box it up", version: 8))
        async let second: Void = other.type("Wrap it", over: "Pack it")
        #expect(await other.save(as: 9)["version"] == .int(8))
        await second
        #expect(other.board.note == bothChanged)
    }

    @Test(.timeLimit(.minutes(1))) func aBoxSomebodyElseChangedIsNotTakenOut() async throws {
        let stays = "This changed while you were typing, so it's still here."
        let working = try await Working()
        async let first: Void = working.type("", over: "Pack it")
        #expect(
            try changeAsked(await working.refuse("changed_since_shown")) == ["remove", pack, nil])
        await first
        #expect(working.board.note == stays)
        #expect(working.board.text?.contains(pack) == true)

        await working.board.shows(try boardNow("Box it up", version: 8))
        await working.type("", over: "Pack it")
        #expect(working.board.note == stays)
        #expect(working.board.text?.contains(">Box it up<") == true)
    }

    @Test(.timeLimit(.minutes(1))) func wordsThatAreNotSavedAreShownWithTheReason() async throws {
        let working = try await Working()
        async let first: Void = working.type("Wrap it", over: "Pack it")
        _ = await working.refuse("bad_change")
        await first
        #expect(working.board.note == "made-up words You typed: “Wrap it”")
        #expect(working.board.text?.contains(">Pack it<") == true)

        // The box was taken out by somebody else.
        working.now = try boardNow(nil, version: 8)
        async let second: Void = working.type("Wrap it", over: "Pack it")
        _ = await working.refuse("changed_since_shown")
        await second
        #expect(
            working.board.note
                == "This was taken out while you were typing. You typed: “Wrap it”")
    }

    @Test(.timeLimit(.minutes(1))) func whatIsStillTypedIsSavedWhenThePageCloses() async throws {
        let working = try await Working()
        await working.draft("Wrap", over: "Pack it")
        #expect(working.board.text?.contains(">Pack it<") == true)
        async let leaving: Void = working.board.leaves()
        #expect(try changeAsked(await working.save(as: 7)) == ["arrange", pack, "Wrap"])
        await leaving
        // Escape ends a draft, and then nothing is left to save.
        await working.draft("Wrap it", over: "Wrap")
        await working.board.hear("{}")
        let drawings = working.board.drawings
        await working.board.leaves()
        #expect(working.board.drawings == drawings)
        // A box whose words were just cleared isn't taken out.
        await working.draft("", over: "Wrap")
        await working.board.leaves()
        #expect(working.board.drawings == drawings)
    }
}

/// The board of the tests as it is saved with a box you made.
private func boardWithNew(_ key: String, version: Int) throws -> ShownArtifact {
    let shown = try shownBoard(version: version)
    let place = #"{"x":0,"y":400,"w":146,"h":60}"#
    let part = #"""
        {"id":"p-000000000099","kind":"box","parent":null,"name":"",
        "settings":{"key":"\#(key)","at":\#(place)},"body":{"text":"Thank Sam"}}
        """#
    return ShownArtifact(
        artifact: shown.artifact, version: version, look: shown.look,
        parts: shown.parts + [try JSONDecoder().decode(ArtifactPart.self, from: Data(part.utf8))])
}

private struct NoBox: Error {}

@Suite @MainActor struct BoardOnPageTests {
    @Test(.timeLimit(.minutes(1))) func aMovedBoxStandsThereAtOnceAndIsSaved() async throws {
        let working = try await Working()
        let before = working.left
        #expect(!working.offers("undo"))
        async let first: Void = working.move(to: 400)
        let call = await sentCall(working.farEnd)
        #expect(working.left == 400 && working.offers("undo"))
        await working.farEnd.write(
            resultLine(callNumber(call), ArtifactChangeReturns(version: 7, atPos: 1)))
        await first
        // The read after it failed, so it stays as you see it until one works.
        #expect(working.left == 400 && working.reads == 1 && working.board.note == nil)
        await working.board.shows(try shownBoard(version: 6))
        #expect(working.left == 400)
        await working.board.shows(try shownBoard(version: 7))
        #expect(working.left == before)
        #expect(working.offers("undo") && !working.offers("redo"))
    }

    @Test(.timeLimit(.minutes(1))) func oneThingIsSavedAfterTheOther() async throws {
        let working = try await Working()
        async let first: Void = working.move(to: 400)
        let call = await sentCall(working.farEnd)
        async let second: Void = working.move(to: 500)
        while working.left != 500 { await Task.yield() }
        working.now = try shownBoard(version: 7)
        await working.farEnd.write(
            resultLine(callNumber(call), ArtifactChangeReturns(version: 7, atPos: 1)))
        let next = await working.save(as: 8, try shownBoard(version: 8))
        #expect(next["version"] == .int(7) && next["artifact"] == .string("a-00000000000a"))
        #expect(try leftAsked(next) == 500)
        await first
        await second
        #expect(working.reads == 2)
    }

    @Test(.timeLimit(.minutes(1))) func aNewBoxCanBeTypedOnBeforeItIsSaved() async throws {
        let working = try await Working()
        async let adding: Void = working.board.hear(
            #"{"do":"add","shape":"box","text":"Thank Sam","place":[0,400,146,60]}"#)
        let call = await sentCall(working.farEnd)
        #expect(working.shows("data-picked=\"box:new1\"") && working.shows(">Thank Sam<"))
        async let typing: Void = working.type("Thank Kim", over: "Thank Sam", on: "box:new1")
        while !working.shows(">Thank Kim<") { await Task.yield() }
        working.now = try boardWithNew("new1", version: 7)
        await working.farEnd.write(
            resultLine(callNumber(call), ArtifactChangeReturns(version: 7, atPos: 1)))
        let typed = await working.save(as: 8)
        #expect(try changeAsked(typed) == ["arrange", "p-000000000099", "Thank Kim"])
        await adding
        await typing
        // It is marked once, and not again by each drawing after it.
        #expect(working.shows("data-picked=\"\"") && working.shows(">Thank Kim<"))
    }

    @Test(.timeLimit(.minutes(1))) func aBoxDrawnWithoutWordsStays() async throws {
        let working = try await Working()
        let add = #"{"do":"add","shape":"oval","text":"","place":[0,400,90,40]}"#
        await working.board.hear(#"{"do":"draft","draft":\#(add)}"#)
        // The page closes before a word is typed.
        async let leaving: Void = working.board.leaves()
        let sent = await working.save(as: 7)
        await leaving
        guard case .object(let new)? = try settingsAsked(sent)["add"],
            case .array(let boxes)? = new["boxes"], case .object(let box)? = boxes.first
        else { throw NoBox() }
        #expect(box["text"] == .string("") && box["shape"] == .string("oval"))
        #expect(working.shows("data-ref=\"box:new1\""))
    }

    @Test(.timeLimit(.minutes(1))) func aCopiedBoxIsPasted() async throws {
        let working = try await Working()
        let drawings = working.board.drawings
        await working.does("paste")
        #expect(working.board.drawings == drawings + 1)
        // The board is as it was, so the page is not drawn anew.
        await working.does("hold", "box:b2")
        #expect(working.board.drawings == drawings + 1)
        async let pasting: Void = working.does("paste")
        let sent = await working.save(as: 7)
        await pasting
        #expect(try settingsAsked(sent)["add"] != nil)
        #expect(working.shows("data-ref=\"box:new1\"") && working.shows("data-ref=\"box:b2\""))
    }

    @Test(.timeLimit(.minutes(1))) func whatIsNotSavedGoesBackAndSaysWhy() async throws {
        let working = try await Working()
        let before = working.left
        async let moving: Void = working.move(to: 400)
        _ = await working.refuse("bad_change")
        await moving
        #expect(working.left == before && !working.offers("undo"))
        #expect(
            working.board.note == "made-up words This wasn't saved, and the board is as it was.")
        async let again: Void = working.move(to: 410)
        _ = await working.save(as: 7)
        await again
        #expect(working.board.note == nil)
    }

    @Test(.timeLimit(.minutes(1))) func itIsAskedAgainOverWhatSomebodyElseChanged() async throws {
        let working = try await Working()
        working.now = try boardNow("Box it up", version: 8)
        async let moving: Void = working.move(to: 400)
        _ = await working.refuse("changed_since_shown")
        let again = await working.save(as: 9)
        #expect(again["version"] == .int(8))
        #expect(try leftAsked(again) == 400)
        await moving
        #expect(working.board.note == nil && working.left == 400)
        #expect(working.shows(">Box it up<"))
    }

    @Test(.timeLimit(.minutes(1))) func undoAndRedoPutVersionsBack() async throws {
        let working = try await Working()
        async let moving: Void = working.move(to: 400)
        _ = await working.save(as: 7, try shownBoard(version: 7))
        await moving
        async let undoing: Void = working.does("undo")
        let undone = await working.save(as: 8, try boardNow("As before", version: 8))
        await undoing
        #expect(undone["to"] == .int(6) && undone["version"] == .int(7))
        #expect(working.shows(">As before<"))
        #expect(!working.offers("undo") && working.offers("redo"))
        async let redoing: Void = working.does("redo")
        let redone = await working.save(as: 9, try shownBoard(version: 9))
        await redoing
        #expect(redone["to"] == .int(7) && redone["version"] == .int(8))
        #expect(working.offers("undo") && !working.offers("redo"))
        // Nothing more to do again: the page is only drawn as it is.
        let drawings = working.board.drawings
        await working.does("redo")
        #expect(working.board.drawings == drawings + 1)
    }

    @Test(.timeLimit(.minutes(1))) func undoTakesBackWhatAChatDidAndSaysWhenItCannot()
        async throws
    {
        let working = try await Working()
        await working.board.shows(try boardNow("From the chat", version: 7))
        #expect(working.offers("undo"))
        async let undoing: Void = working.does("undo")
        let undone = await working.refuse("changed_since_shown")
        await undoing
        #expect(undone["to"] == .int(6))
        #expect(working.board.note == "made-up words" && working.offers("undo"))
    }

    @Test(.timeLimit(.minutes(1))) func whatChangesNothingIsOnlyDrawnAgain() async throws {
        let working = try await Working()
        let drawings = working.board.drawings
        for said in [
            "{}", #"{"do":"undo"}"#, #"{"do":"remove","refs":["box:b9"]}"#,
            #"{"do":"place","at":{"box:b2":[9e6,0,90,40]}}"#,
        ] {
            await working.board.hear(said)
        }
        #expect(working.board.drawings == drawings + 4)
        await working.board.hear("nonsense")
        #expect(working.board.drawings == drawings + 4)
        // The next act is this one, so none was sent before it.
        async let last: Void = working.move(to: 5)
        #expect(try leftAsked(await working.save(as: 7)) == 5)
        await last
    }

    @Test func aBoardThatIsOnlyReadHasNoTools() async throws {
        let board = BoardOnPage(try shownBoard(), acts: nil) { nil }
        #expect(board.firstText == nil)
        await board.shows(try shownBoard())
        #expect(board.firstText == board.text)
        #expect(board.text?.contains("<button") == false)
        let drawings = board.drawings
        await board.hear(#"{"do":"tidy"}"#)
        #expect(board.drawings == drawings + 1)
    }

    @Test func noTwoKeysOfNewBoxesAreAlikeAndTheServiceTakesThem() {
        let keys = (0..<50).map { _ in BoardOnPage.randomKey() }
        #expect(Set(keys).count == 50)
        #expect(
            keys.allSatisfy {
                $0.count == 13 && $0.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber) }
            })
    }
}
