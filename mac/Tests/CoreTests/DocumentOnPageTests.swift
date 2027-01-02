// What is typed on a document's page: when it is saved, on which version, and
// what the page is told when it isn't.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let soup = #"{"kind":"write","part":"p-000000000008","runs":[{"text":"Stew","bold":true}]}"#

/// What a page says: what was typed, and what it calls the new parts.
private func said(
    _ typed: String, in version: Int = 6, names: String = "", done: Bool, follows: Bool = false
) -> String {
    #"{"version":\#(version),"follows":\#(follows),"typed":[\#(typed)],"#
        + #""names":[\#(names)],"done":\#(done)}"#
}

private func told(_ function: String, _ value: some Encodable) throws -> ToldPage {
    ToldPage(
        function: function, text: String(decoding: try JSONEncoder().encode(value), as: UTF8.self))
}

/// The same whatever order the fields are written in.
private func same(_ one: ToldPage?, _ other: ToldPage) throws -> Bool {
    let read = { (text: String) in try JSONDecoder().decode(Json.self, from: Data(text.utf8)) }
    guard let one else { return false }
    return try one.function == other.function && read(one.text) == read(other.text)
}

/// A document a test types in, with a service the test plays.
@MainActor private final class Typing {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    private(set) var reads = 0
    /// The version somebody reads now.
    var latest = 6
    private(set) lazy var document = DocumentOnPage(
        plan(version: 6), loader: rig.link.loader, acts: rig.runner
    ) { [unowned self] in
        reads += 1
        return plan(version: latest)
    }

    init() async { farEnd = await rig.link.connect() }

    func plan(version: Int) -> ShownArtifact {
        ShownArtifact(
            artifact: Artifact(
                id: ArtifactId(rawValue: "a-00000000000a"), type: .document, title: "Lunch",
                keptHere: false,
                outside: false, version: version),
            version: version, look: sheetLook, parts: planParts)
    }

    /// Answers the next act as saved in a version, and gives its params.
    func save(as version: Int, added: [String] = []) async -> DocumentTypeParams? {
        await answer {
            resultLine($0, DocumentTypeReturns(version: version, added: added, atPos: 1))
        }
    }

    func refuse(_ reason: String, kind: FailureKind) async -> DocumentTypeParams? {
        await answer { refusalLine($0, madeUpRefusal(reason, kind: kind)) }
    }

    private func answer(_ line: (Int) -> [UInt8]) async -> DocumentTypeParams? {
        let call = await sentCall(farEnd)
        #expect(call["method"] == .string("document.type"))
        await farEnd.write(line(callNumber(call)))
        guard let params = call["params"], let data = try? JSONEncoder().encode(params) else {
            return nil
        }
        return try? JSONDecoder().decode(DocumentTypeParams.self, from: data)
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func typedWordsAreSavedOnceThePageSaysSo() async throws {
    let typing = await Typing()
    // Kept only: nothing is sent, or the next call here would be this one.
    let early = soup.replacing("Stew", with: "St")
    #expect(await typing.document.hear(said(early, done: false)) == nil)
    async let first = typing.document.hear(said(soup, done: true))
    let sent = await typing.save(as: 7)
    #expect(sent?.version == 6)
    #expect(
        sent?.typed == [
            DocumentTyped(
                kind: .write, part: "p-000000000008",
                runs: [DocumentRun(text: "Stew", bold: true)])
        ])
    let saved = DocumentSaved(version: 7, added: [], holdsMore: false)
    #expect(try same(await first, told("saved", saved)))
    #expect(typing.reads == 1)

    // The page says which version it typed in. Two versions on, somebody
    // else's is between.
    let new = #"{"kind":"add","runs":[{"text":"Tea"}]}"#
    async let more = typing.document.hear(said(new, in: 7, names: #""new:1""#, done: true))
    #expect(await typing.save(as: 9, added: ["p-1"])?.version == 7)
    let after = DocumentSaved(version: 9, added: ["p-1"], holdsMore: true)
    #expect(try same(await more, told("saved", after)))
    // What is saved isn't saved again when the page closes.
    await typing.document.leaves()
    #expect(await typing.document.hear("nonsense") == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatIsLeftIsSavedWhenThePageCloses() async {
    let typing = await Typing()
    _ = await typing.document.hear(said(soup, done: false))
    async let left: Void = typing.document.leaves()
    #expect(await typing.save(as: 7)?.version == 6)
    await left
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatIsTypedDuringASaveIsSavedAfterIt() async {
    let typing = await Typing()
    let new = #"{"kind":"add","runs":[{"text":"Tea"}]}"#
    let more = #"{"kind":"write","part":"new:1","runs":[{"text":"Tea and cake"}]}"#
    async let first = typing.document.hear(said(new, names: #""new:1""#, done: true))
    let call = await sentCall(typing.farEnd)
    #expect(await typing.document.hear(said(more, done: false, follows: true)) == nil)
    async let left: Void = typing.document.leaves()
    await typing.farEnd.write(
        resultLine(callNumber(call), DocumentTypeReturns(version: 7, added: ["p-1"], atPos: 1)))
    _ = await first
    let last = await typing.save(as: 8)
    #expect(last?.version == 7)
    #expect(last?.typed.first?.part == "p-1")
    #expect(last?.typed.first?.runs == [DocumentRun(text: "Tea and cake")])
    await left
}

@MainActor @Test(.timeLimit(.minutes(1))) func aClashAtTheEndPutsTheWordsBesideTheOthers() async {
    let typing = await Typing()
    _ = await typing.document.hear(said(soup, done: false))
    typing.latest = 8
    async let left: Void = typing.document.leaves()
    _ = await typing.refuse("changed_since_shown", kind: .conflict)
    let beside = await typing.save(as: 9)
    #expect(beside?.version == 8)
    #expect(
        beside?.typed == [
            DocumentTyped(
                kind: .add, part: "p-000000000008", runs: [DocumentRun(text: "Stew", bold: true)])
        ])
    await left
}

@MainActor @Test(.timeLimit(.minutes(1))) func typingThatIsNotSavedSaysWhy() async throws {
    let typing = await Typing()
    async let first = typing.document.hear(said(soup, done: true))
    _ = await typing.refuse("changed_since_shown", kind: .conflict)
    let changed = DocumentRefused(text: ArtifactWords.changedWhileTyping.text, changed: true)
    #expect(try same(await first, told("refused", changed)))
    #expect(typing.reads > 0)

    async let other = typing.document.hear(said(soup, done: true))
    _ = await typing.refuse("bad_change", kind: .invalidInput)
    let bad = DocumentRefused(text: "made-up words", changed: false)
    #expect(try same(await other, told("refused", bad)))

    typing.rig.sendSwitch.mayBeSent = false
    let off = DocumentRefused(text: ActWords.notRunning.text, changed: false)
    #expect(
        try same(await typing.document.hear(said(soup, done: true)), told("refused", off)))
}

@Test func aFailedSaveAndWhatCameAfterItAreOne() throws {
    let first = try #require(
        DocumentSaid(
            said(
                #"""
                {"kind":"write","part":"a","runs":[{"text":"A1"}]},
                {"kind":"add","part":"a","like":"a","runs":[{"text":"B1"}]},
                {"kind":"add","part":"a","runs":[{"text":"C1"}]}
                """#, names: #""new:1","new:2""#, done: true)))
    func text(_ words: String) -> [DocumentRun] { [DocumentRun(text: words)] }
    let after = [
        DocumentTyped(kind: .write, part: "a", runs: text("A2")),
        DocumentTyped(kind: .write, part: "new:1", runs: text("B2")),
        DocumentTyped(kind: .remove, part: "new:2"),
        DocumentTyped(kind: .add, part: "new:1", runs: text("D"), like: "new:1"),
    ]
    #expect(
        DocumentLeft.together(first, then: after) == [
            DocumentTyped(kind: .add, part: "a", runs: text("B2"), like: "a"),
            DocumentTyped(kind: .write, part: "a", runs: text("A2")),
            DocumentTyped(kind: .add, part: "a", runs: text("D"), like: "a"),
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressedNumberSaysWhichTabItIsFrom() async throws {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd = await rig.link.connect()
    let budget = PartId(rawValue: "p-0000000000b1")
    var opened: [PartId] = []
    let shown = ShownArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: "a-00000000000a"), type: .document, title: "Lunch",
            keptHere: false, outside: false, version: 6),
        version: 6, look: sheetLook, parts: planParts,
        tabs: [ArtifactTab(id: budget, name: "Budget", type: .sheet)])
    let document = DocumentOnPage(
        shown, loader: rig.link.loader, acts: rig.runner, openTab: { opened.append($0) },
        readAgain: { nil })
    let number = "p-000000000031"
    async let first = document.hear(#"{"number":"\#(number)"}"#)
    let call = await sentCall(farEnd)
    #expect(call["method"] == .string("sheet.behind"))
    let behind = SheetBehindReturns(
        name: "Total", shown: "$54", parts: [], cameFrom: [], tab: budget, otherTabs: [], atPos: 1)
    await farEnd.write(resultLine(callNumber(call), behind))
    let card = NumberSource(
        number: number, title: "Total, in Budget", line: "Changes when Budget does",
        open: "Open Budget", tab: budget.rawValue)
    #expect(try same(await first, told("source", card)))

    #expect(await document.hear(#"{"tab":"\#(budget.rawValue)"}"#) == nil)
    #expect(await document.hear(#"{"tab":"p-0000000000b9"}"#) == nil)
    #expect(opened == [budget])

    // One that can't be found says so, and leads nowhere.
    async let lost = document.hear(#"{"number":"\#(number)"}"#)
    await farEnd.write(
        refusalLine(
            callNumber(await sentCall(farEnd)), madeUpRefusal("no_such_part", kind: .conflict)))
    let none = NumberSource(number: number, title: SheetWords.couldNotWorkOut.text)
    #expect(try same(await lost, told("source", none)))
}
