// What is typed on a document's page: when it is saved, on which version, and
// what the page is told when it isn't.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let soup = #"{"kind":"write","part":"p-000000000008","runs":[{"text":"Stew","bold":true}]}"#

/// A document a test types in, with a service the test plays.
@MainActor private final class Typing {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    private(set) var reads = 0
    private(set) lazy var document = DocumentOnPage(plan(version: 6), acts: rig.runner) {
        [unowned self] in reads += 1
    }

    init() async { farEnd = await rig.link.connect() }

    func plan(version: Int) -> ShownArtifact {
        ShownArtifact(
            artifact: Artifact(
                id: ArtifactId(rawValue: "a-00000000000a"), type: .document, title: "Lunch",
                private: false,
                outside: false, version: version),
            version: version, look: sheetLook, parts: planParts)
    }

    func say(_ typed: String, done: Bool) async -> ToldPage? {
        await document.hear(#"{"typed":[\#(typed)],"done":\#(done)}"#)
    }

    /// Answers the next act as saved in a version, and gives its params.
    func save(as version: Int) async -> [String: Json] {
        let call = await sentCall(farEnd)
        #expect(call["method"] == .string("document.type"))
        await farEnd.write(
            resultLine(callNumber(call), DocumentTypeReturns(version: version, atPos: 1)))
        guard case .object(let params) = call["params"] else { return [:] }
        return params
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func typedWordsAreSavedOnceThePageSaysSo() async {
    let typing = await Typing()
    // Kept only: nothing is sent, or the next call here would be this one.
    #expect(await typing.say(soup.replacing("Stew", with: "St"), done: false) == nil)
    async let told = typing.say(soup, done: true)
    let sent = await typing.save(as: 7)
    #expect(sent["version"] == .int(6))
    #expect(
        sent["typed"]
            == .array([
                .object([
                    "kind": .string("write"), "part": .string("p-000000000008"),
                    "runs": .array([.object(["text": .string("Stew"), "bold": .bool(true)])]),
                ])
            ]))
    #expect(await told == nil)
    #expect(typing.reads == 1)

    // The next is worked out on what was typed before it, and one after
    // somebody else's version 8 still on the version that was seen.
    async let more = typing.say(soup, done: true)
    #expect(await typing.save(as: 9)["version"] == .int(7))
    #expect(await more == nil)
    async let last = typing.say(soup, done: true)
    #expect(await typing.save(as: 10)["version"] == .int(7))
    #expect(await last == nil)
    // What is saved isn't saved again when the page closes.
    await typing.document.leaves()
    #expect(await typing.document.hear("nonsense") == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatIsLeftIsSavedWhenThePageCloses() async {
    let typing = await Typing()
    _ = await typing.say(soup, done: false)
    async let left: Void = typing.document.leaves()
    #expect(await typing.save(as: 7)["version"] == .int(6))
    await left
}

@MainActor @Test(.timeLimit(.minutes(1))) func typingThatIsNotSavedSaysWhy() async {
    let typing = await Typing()
    async let told = typing.say(soup, done: true)
    var call = await sentCall(typing.farEnd)
    await typing.farEnd.write(
        refusalLine(callNumber(call), madeUpRefusal("changed_since_shown", kind: .conflict)))
    #expect(
        await told
            == ToldPage(function: "refused", text: ArtifactWords.changedWhileTyping.text))

    async let other = typing.say(soup, done: true)
    call = await sentCall(typing.farEnd)
    await typing.farEnd.write(
        refusalLine(callNumber(call), madeUpRefusal("bad_change", kind: .invalidInput)))
    #expect(await other == ToldPage(function: "refused", text: "made-up words"))

    // The same as it says already: the page gets the document back.
    async let same = typing.say(soup, done: true)
    _ = await typing.save(as: 6)
    #expect(await same == typing.document.filled)

    typing.rig.sendSwitch.mayBeSent = false
    #expect(
        await typing.say(soup, done: true)
            == ToldPage(function: "refused", text: ActWords.notRunning.text))
}
