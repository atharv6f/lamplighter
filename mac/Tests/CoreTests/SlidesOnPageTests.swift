// What you change on a slide by hand: it is saved in order, on the version it
// was made on, and typed words are never lost without a word about it.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let slide = "p-000000000001"
private let heading = "p-000000000002"

private func deck(version: Int, holds words: String? = "Bread") -> ShownArtifact {
    let frame = "<section><x-place name=\"b1\"></x-place></section>"
    var parts = [
        ArtifactPart(
            id: slide, kind: "slide", parent: nil, name: "",
            settings: ["frame": .string(frame)], body: [:])
    ]
    if let words {
        parts.append(
            ArtifactPart(
                id: heading, kind: "text", parent: slide, name: "",
                settings: ["place": .string("b1")], body: ["html": .string("<h1>\(words)</h1>")]))
    }
    return ShownArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: "a-00000000000a"), type: .slides, title: "Bakery",
            keptHere: false, outside: false, version: version), version: version, look: boardLook,
        parts: parts)
}

/// Slides a test changes on the page, with a service the test plays.
@MainActor private final class ByHand {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    /// What the slides are by now.
    var now = deck(version: 6)
    private(set) var reads = 0
    private(set) lazy var slides: SlidesOnPage = SlidesOnPage(now, acts: rig.runner) {
        [unowned self] in
        reads += 1
        slides.shows(now)
        return now
    }

    init() async { farEnd = await rig.link.connect() }

    /// Has the page say something, and gives what it is told back.
    func say(_ said: String) async throws -> [String: Json]? {
        guard let told = await slides.hear(said) else { return nil }
        #expect(told.function == "answered")
        return try JSONDecoder().decode([String: Json].self, from: Data(told.text.utf8))
    }

    /// Answers the next act as saved in a version. Gives the version it was
    /// made on, and its one change.
    func save(as version: Int) async -> (on: Json?, change: [String: Json]) {
        let call = await sentCall(farEnd)
        now = deck(version: version)
        await farEnd.write(
            resultLine(callNumber(call), ArtifactChangeReturns(version: version, atPos: 1)))
        return asked(call)
    }

    func refuse(_ reason: String) async -> (on: Json?, change: [String: Json]) {
        let call = await sentCall(farEnd)
        await farEnd.write(refusalLine(callNumber(call), madeUpRefusal(reason, kind: .conflict)))
        return asked(call)
    }

    private func asked(_ call: [String: Json]) -> (on: Json?, change: [String: Json]) {
        guard case .object(let params) = call["params"], case .array(let all) = params["changes"],
            all.count == 1, case .object(let change) = all[0]
        else { return (nil, [:]) }
        return (params["version"], change)
    }
}

private let moved = #"""
    {"change":"arrange","id":"a","version":6,"part":"\#(heading)","up":1,"holds":["\#(heading)"],
     "style":{"translate":"4px 5px"}}
    """#
private func typed(_ words: String, as change: String = "write", on version: Int = 6) -> String {
    #"{"change":"\#(change)","version":\#(version),"part":"\#(heading)","html":"<h1>\#(words)</h1>"}"#
}

@Suite @MainActor struct SlidesOnPageTests {
    @Test(.timeLimit(.minutes(1))) func aMovedCardIsSavedWithAllThatNamesIt() async throws {
        let byHand = await ByHand()
        async let told = byHand.say(moved)
        let sent = await byHand.save(as: 7)
        #expect(sent.on == .int(6))
        #expect(sent.change["kind"] == .string("arrange"))
        #expect(sent.change["part"] == .string(heading))
        guard case .string(let text) = sent.change["settings"] else {
            Issue.record("no settings")
            return
        }
        let settings = try JSONDecoder().decode([String: Json].self, from: Data(text.utf8))
        #expect(
            settings == [
                "up": .int(1), "holds": .array([.string(heading)]),
                "style": .object(["translate": .string("4px 5px")]),
            ])
        #expect(
            try await told == ["id": .string("a"), "version": .int(7), "undo": .bool(false)])
        #expect(byHand.reads == 1)
    }

    @Test(.timeLimit(.minutes(1))) func changesAreSavedOneAfterTheOther() async throws {
        let byHand = await ByHand()
        async let first = byHand.say(typed("Rolls"))
        let call = await sentCall(byHand.farEnd)
        // Tasks of the main actor begin in the order they are made, as the app's do.
        let second = Task { @MainActor in try await byHand.say(typed("Buns")) }
        let third = Task { @MainActor in try await byHand.say(moved) }
        // Nothing else is sent before the first one is answered.
        for _ in 0..<50 { await Task.yield() }
        await byHand.farEnd.write(
            resultLine(callNumber(call), ArtifactChangeReturns(version: 7, atPos: 1)))
        // Made on the page of version 6, yet it follows the one saved from here.
        #expect(await byHand.save(as: 8).on == .int(7))
        #expect(await byHand.save(as: 9).on == .int(8))
        #expect(try await first?["version"] == .int(7))
        #expect(try await second.value?["version"] == .int(8))
        #expect(try await third.value?["version"] == .int(9))
    }

    @Test(.timeLimit(.minutes(1))) func typedWordsWinOverOthersAndSaySo() async throws {
        let byHand = await ByHand()
        byHand.now = deck(version: 9, holds: "Cakes")
        byHand.slides.shows(byHand.now)
        async let told = byHand.say(typed("Rolls"))
        // Not made on version 9 at once: the owner never saw it.
        #expect(await byHand.refuse("changed_since_shown").on == .int(6))
        let again = await byHand.save(as: 10)
        #expect(again.on == .int(9))
        #expect(again.change["text"] == .string("<h1>Rolls</h1>"))
        let answer = try await told
        #expect(answer?["note"] == .string(SlidesWords.bothChanged.text))
        #expect(answer?["version"] == .int(10))
    }

    @Test(.timeLimit(.minutes(1))) func aMoveDoesNotHideThatOthersChangedTheWords() async throws {
        let byHand = await ByHand()
        // A chat saved version 7, which the page doesn't show yet.
        byHand.slides.shows(deck(version: 7, holds: "Cakes"))
        async let told = byHand.say(moved)
        #expect(await byHand.save(as: 8).on == .int(7))
        _ = try await told
        async let words = byHand.say(typed("Rolls"))
        #expect(await byHand.refuse("changed_since_shown").on == .int(6))
        #expect(await byHand.save(as: 9).on == .int(8))
        #expect(try await words?["note"] == .string(SlidesWords.bothChanged.text))
    }

    @Test(.timeLimit(.minutes(1))) func aMoveLeavesTheDraftOfTheSameBox() async throws {
        let byHand = await ByHand()
        #expect(try await byHand.say(typed("Rolls", as: "draft")) == nil)
        async let told = byHand.say(moved)
        let call = await sentCall(byHand.farEnd)
        async let left: Void = byHand.slides.leaves()
        await byHand.farEnd.write(
            resultLine(callNumber(call), ArtifactChangeReturns(version: 7, atPos: 1)))
        _ = try await told
        let sent = await byHand.save(as: 8)
        await left
        #expect(sent.on == .int(7))
        #expect(sent.change["text"] == .string("<h1>Rolls</h1>"))
    }

    @Test(.timeLimit(.minutes(1))) func wordsOfABoxThatIsGoneAreShown() async throws {
        let byHand = await ByHand()
        byHand.now = deck(version: 9, holds: nil)
        async let told = byHand.say(typed("Rolls &amp; <b>buns</b>"))
        _ = await byHand.refuse("changed_since_shown")
        let answer = try await told
        #expect(
            answer?["note"]
                == .string(SlidesWords.gone.text + " You typed: “Rolls & buns”"))
        #expect(answer?["undo"] == .bool(true))
    }

    @Test(.timeLimit(.minutes(1))) func whatCannotBeSavedSaysWhy() async throws {
        let byHand = await ByHand()
        async let told = byHand.say(typed("Rolls"))
        _ = await byHand.refuse("bad_change")
        let answer = try await told
        #expect(answer?["note"] == .string("made-up words You typed: “Rolls”"))
        #expect(answer?["undo"] == .bool(true))
        // A box others changed is not taken out all the same.
        async let removed = byHand.say(
            #"{"change":"remove","version":6,"part":"\#(heading)"}"#)
        #expect(await byHand.refuse("changed_since_shown").change["kind"] == .string("remove"))
        #expect(try await removed?["undo"] == .bool(true))
        // A change that says too little is taken back, and nothing is sent.
        let bare = try await byHand.say(#"{"change":"write","version":6}"#)
        #expect(bare?["undo"] == .bool(true))
    }

    @Test(.timeLimit(.minutes(1))) func anotherSlideComesAfterTheOneShown() async throws {
        let byHand = await ByHand()
        async let told = byHand.say(#"{"change":"add","version":6,"after":"\#(slide)"}"#)
        let sent = await byHand.save(as: 7)
        #expect(sent.change["kind"] == .string("add"))
        #expect(sent.change["after"] == .string(slide))
        #expect(sent.change["text"] == .string(SlidesWords.newSlide))
        #expect(try await told?["version"] == .int(7))
    }

    @Test(.timeLimit(.minutes(1))) func whatIsStillTypedIsSavedWhenThePageCloses() async throws {
        let byHand = await ByHand()
        #expect(try await byHand.say(typed("Rol", as: "draft")) == nil)
        #expect(try await byHand.say(typed("Rolls", as: "draft")) == nil)
        async let left: Void = byHand.slides.leaves()
        let sent = await byHand.save(as: 7)
        await left
        #expect(sent.change["kind"] == .string("write"))
        #expect(sent.change["text"] == .string("<h1>Rolls</h1>"))
        // Words that were put back as they were leave nothing to save.
        #expect(try await byHand.say(typed("Buns", as: "draft")) == nil)
        _ = try await byHand.say(
            #"{"change":"draft","version":7,"part":"\#(heading)"}"#)
        await byHand.slides.leaves()
        #expect(byHand.reads == 1)
    }

    @Test func slidesThatAreOnlyReadHaveNoButtons() async throws {
        let slides = SlidesOnPage(deck(version: 6), acts: nil) { nil }
        let fill = try JSONDecoder().decode(
            [String: Json].self, from: Data(slides.filled.text.utf8))
        #expect(fill["version"] == .int(6))
        #expect(fill["words"] == nil)
        #expect(await slides.hear(moved) == nil)
        let byHand = await ByHand()
        let changed = byHand.slides.filled.text
        #expect(changed.contains("Bring forward"))
        #expect(changed.contains(#""say":"#))
    }

    @Test func slidesWithNoChatHaveNoButtonThatAsksInIt() async throws {
        let byHand = await ByHand()
        let slides = SlidesOnPage(deck(version: 6), acts: byHand.rig.runner, hasChat: false) {
            nil
        }
        #expect(slides.filled.text.contains("Bring forward"))
        #expect(!slides.filled.text.contains(#""say":"#))
    }
}
