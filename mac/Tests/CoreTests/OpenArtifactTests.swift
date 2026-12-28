// An artifact open in the app: its pieces read and joined, what its place
// shows while they come and when one fails, and the text of its page.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let id = ArtifactId(rawValue: "a-00000000000a")
private let look = ArtifactLook(
    name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
    accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia", headingSize: 22,
    textSize: 12, spacing: .normal, corners: 6)

private func artifact(_ type: ArtifactType = .page, version: Int = 1) -> Artifact {
    Artifact(
        id: id, type: type, title: "Picnic plan", private: false, outside: false,
        version: version)
}

/// The JSON of one page, as the service writes it.
private func onePage(_ html: String) -> String {
    #"[{"id":"p-000000000001","kind":"page","parent":null,"name":"","settings":{},"#
        + #""body":{"html":\#(encodedJSON(html))}}]"#
}

private func piece(_ parts: String, version: Int = 1, next: Int? = nil) -> ArtifactGetReturns {
    ArtifactGetReturns(
        artifact: artifact(version: version), version: version, look: look, parts: parts,
        nextOffset: next, rev: Rev(rawValue: "r\(version)"), atPos: 1)
}

/// The params of a line the client sent.
private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

/// The text of the page the artifact shows, if it shows one.
@MainActor private func shownText(_ open: OpenArtifact) -> String? {
    guard case .shown(let shown) = open.state else { return nil }
    return ArtifactPages.text(of: shown)
}

/// An artifact open on a link, with a service the test plays.
@MainActor private struct Opened {
    let rig = LoaderRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    let open: OpenArtifact

    init() async {
        farEnd = await rig.connect()
        open = OpenArtifact(id, loader: rig.loader)
    }

    /// Answers the read of the first piece, which the screen holds.
    func answerFirst(_ answer: ArtifactGetReturns) async {
        async let read: Void = rig.loader.open(Calls.artifactGet, open.read)
        let call = await sentCall(farEnd)
        await farEnd.write(resultLine(callNumber(call), answer))
        await read
    }

    /// Answers the next call, and gives its params.
    func answerNext(_ answer: ArtifactGetReturns) async -> [String: Json] {
        let call = await sentCall(farEnd)
        await farEnd.write(resultLine(callNumber(call), answer))
        return params(call)
    }

    /// Refuses the next call.
    func refuseNext(_ reason: String, kind: String = "internal") async {
        let call = await sentCall(farEnd)
        await farEnd.write(refusalLine(callNumber(call), kind: kind, reason: reason))
    }

    /// Has the first piece read again, answered as `answering` says.
    func readAgain(_ answering: @MainActor () async -> Void) async {
        async let read: Void = open.tryAgain()
        await answering()
        await read
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func anArtifactInOnePieceIsShownOnceItIsRead() async {
    let opened = await Opened()
    #expect(opened.open.state == .reading)
    await opened.answerFirst(piece(onePage("<p>Où?</p>")))
    #expect(opened.open.state == .reading)
    await opened.open.follow()
    #expect(shownText(opened.open) == "<p>Où?</p>")
    // Nothing more was asked for.
    #expect(await opened.rig.nextIsOnlyARead(opened.farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aLongArtifactsPiecesAreJoinedAtTheVersionOfTheFirst() async {
    let opened = await Opened()
    let whole = onePage("<p>Bring a rug 🧺</p>")
    let cut = [whole.prefix(30), whole.dropFirst(30).prefix(50), whole.dropFirst(80)].map(
        String.init)
    await opened.answerFirst(piece(cut[0], version: 4, next: 30))
    async let rest: Void = opened.open.follow()
    let second = await opened.answerNext(piece(cut[1], version: 4, next: 80))
    #expect(second["artifact"] == .string(id.rawValue))
    #expect(second["version"] == .int(4))
    #expect(second["offset"] == .int(30))
    #expect(opened.open.state == .reading)
    let third = await opened.answerNext(piece(cut[2], version: 4))
    #expect(third["offset"] == .int(80))
    await rest
    #expect(shownText(opened.open) == "<p>Bring a rug 🧺</p>")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPieceThatCannotBeReadIsSaidAndTriedAgain() async {
    let opened = await Opened()
    let whole = onePage("<p>Lunch</p>")
    let start = piece(String(whole.prefix(30)), next: 30)
    await opened.answerFirst(start)
    async let rest: Void = opened.open.follow()
    await opened.refuseNext("made_up")
    await rest
    #expect(opened.open.state == .couldNotRead)
    // The same answer comes once more, as after a reconnect. The screen has
    // to see that it came, or it would never ask for the rest.
    let before = opened.open.moment
    await opened.readAgain {
        _ = await opened.answerNext(start)
        _ = await opened.answerNext(piece(String(whole.dropFirst(30))))
    }
    #expect(opened.open.moment != before)
    #expect(shownText(opened.open) == "<p>Lunch</p>")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSheetThatCannotBeWorkedOutSaysWhy() async {
    let opened = await Opened()
    let first = ArtifactGetReturns(
        artifact: artifact(.sheet), version: 1, look: look, parts: "[]", nextOffset: nil,
        rev: Rev(rawValue: "r1"), atPos: 1)
    await opened.answerFirst(first)
    async let rest: Void = opened.open.follow()
    await opened.refuseNext("not_worked_out", kind: "unavailable")
    await rest
    #expect(opened.open.state == .couldNotRead)
    #expect(opened.open.why?.text == "made-up")
    // Another trouble has no such words, and those of the last one are gone.
    await opened.readAgain {
        _ = await opened.answerNext(first)
        await opened.refuseNext("made_up")
    }
    #expect(opened.open.state == .couldNotRead)
    #expect(opened.open.why == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anArtifactThatNeverEndsIsNotFollowed() async {
    let opened = await Opened()
    await opened.answerFirst(piece("[", next: 1))
    async let rest: Void = opened.open.follow()
    for start in 2...ArtifactPieces.most {
        _ = await opened.answerNext(piece("", next: start))
    }
    await rest
    #expect(opened.open.state == .couldNotRead)
}

@MainActor @Test(.timeLimit(.minutes(1))) func partsThatDoNotReadAreSaid() async {
    let opened = await Opened()
    await opened.answerFirst(piece("[{}]"))
    await opened.open.follow()
    #expect(opened.open.state == .couldNotRead)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aDeletedArtifactStaysGoneUntilAnAnswerHasItAgain() async {
    let opened = await Opened()
    let first = piece(onePage("<p>Lunch</p>"))
    await opened.answerFirst(first)
    await opened.open.follow()
    let before = opened.open.moment
    await opened.readAgain { await opened.refuseNext("no_such", kind: "not_found") }
    #expect(opened.open.state == .gone)
    #expect(opened.open.moment != before)
    await opened.open.follow()
    // A later read is on its way, then fails: the page doesn't come back.
    await opened.readAgain {
        let call = await sentCall(opened.farEnd)
        #expect(opened.open.state == .gone)
        await opened.open.follow()
        #expect(opened.open.state == .gone)
        await opened.farEnd.write(
            refusalLine(callNumber(call), kind: "internal", reason: "made_up"))
    }
    await opened.open.follow()
    #expect(opened.open.state == .gone)
    await opened.readAgain { _ = await opened.answerNext(first) }
    await opened.open.follow()
    #expect(shownText(opened.open) == "<p>Lunch</p>")
}

@MainActor @Test(.timeLimit(.minutes(1))) func anArtifactDeletedBetweenItsPiecesIsGone() async {
    let opened = await Opened()
    await opened.answerFirst(piece("[", next: 1))
    async let rest: Void = opened.open.follow()
    await opened.refuseNext("no_such", kind: "not_found")
    await rest
    #expect(opened.open.state == .gone)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aShownArtifactStaysWhenALaterReadFailsAndGivesWayToANewerVersion() async {
    let opened = await Opened()
    await opened.answerFirst(piece(onePage("<p>One</p>")))
    await opened.open.follow()
    await opened.readAgain { await opened.refuseNext("made_up") }
    await opened.open.follow()
    #expect(shownText(opened.open) == "<p>One</p>")
    await opened.readAgain {
        _ = await opened.answerNext(piece(onePage("<p>Two</p>"), version: 2))
    }
    // It is there at once: a change saved from here is made on it next.
    #expect(shownText(opened.open) == "<p>Two</p>")
}

/// As when the screen goes, or asks anew for a newer version.
@MainActor @Test(.timeLimit(.minutes(1))) func aCancelledJoinEndsAndSaysNothing() async {
    let opened = await Opened()
    await opened.answerFirst(piece("[", next: 1))
    let old = Task { await opened.open.follow() }
    _ = await sentCall(opened.farEnd)
    old.cancel()
    // No answer came, and none is waited for.
    await old.value
    #expect(opened.open.state == .reading)
    #expect(await opened.rig.nextIsOnlyARead(opened.farEnd))
}

private func shown(_ type: ArtifactType, _ parts: String) throws -> ShownArtifact {
    ShownArtifact(
        artifact: artifact(type), version: 1, look: look,
        parts: try JSONDecoder().decode([ArtifactPart].self, from: Data(parts.utf8)))
}

@Test func onlyAPageWithItsOneTextHasAPage() throws {
    let page = onePage("<p>Lunch</p>")
    #expect(ArtifactPages.text(of: try shown(.page, page)) == "<p>Lunch</p>")
    let another = page.replacing("\"kind\":\"page\"", with: "\"kind\":\"text\"")
    let noText = page.replacing("\"html\"", with: "\"md\"")
    let two = "[" + page.dropFirst().dropLast() + "," + page.dropFirst()
    for parts in ["[]", another, noText, two] {
        #expect(ArtifactPages.text(of: try shown(.page, parts)) == nil, "\(parts)")
    }
    // What is no page has none yet, and neither has a type this app
    // doesn't know.
    for type in [ArtifactType.sheet, ArtifactType(rawValue: "made_up")] {
        #expect(ArtifactPages.text(of: try shown(type, page)) == nil, "\(type)")
    }
}

@Test func aPageWithRowsInASheetHasNoPicture() throws {
    let page = onePage("<p>Miles in all: 0</p>")
    #expect(ArtifactPages.pictured(try shown(.page, page)) == "<p>Miles in all: 0</p>")
    let withRows = page.replacing(
        "\"settings\":{}", with: #""settings":{"rows_in":"a-00000000000b"}"#)
    #expect(ArtifactPages.pictured(try shown(.page, withRows)) == nil)
    // Only its picture goes: it opens as before.
    #expect(ArtifactPages.text(of: try shown(.page, withRows)) != nil)
}

@MainActor @Test func anArtifactOpensBesideItsChatAndClosesBackToIt() {
    let chat = SessionId(rawValue: "s1")
    let navigation = Navigation()
    navigation.openTop(.chat(chat))
    navigation.openChatPanel(.artifact(chat, id))
    #expect(chatSession(of: navigation.current) == chat)
    #expect(artifactShown(by: navigation.current) == id)
    #expect(ChatPanelPlace(navigation.current) == nil)
    // Another panel takes its place, and it takes that one's.
    navigation.openChatPanel(.runDetails(chat, RunId(rawValue: "r1")))
    #expect(artifactShown(by: navigation.current) == nil)
    navigation.openChatPanel(.artifact(chat, id))
    navigation.closeChatPanel(of: chat)
    #expect(navigation.trail == [.chat(chat)])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSheetsTablesAreReadAndJoinedInPlaceOfItsParts()
    async
{
    let opened = await Opened()
    await opened.answerFirst(
        ArtifactGetReturns(
            artifact: artifact(.sheet, version: 3), version: 3, look: look, parts: "[",
            nextOffset: 1, rev: Rev(rawValue: "r3"), atPos: 1))
    async let rest: Void = opened.open.follow()
    for (start, text, next) in [
        (0, String(tripJSON.prefix(40)), 40), (40, String(tripJSON.dropFirst(40)), nil as Int?),
    ] {
        let call = await sentCall(opened.farEnd)
        #expect(call["method"] == .string("sheet.values"))
        #expect(params(call)["version"] == .int(3))
        #expect(params(call)["offset"] == .int(start))
        await opened.farEnd.write(
            resultLine(
                callNumber(call),
                SheetValuesReturns(version: 3, tables: text, nextOffset: next, atPos: 1)))
    }
    await rest
    guard case .shown(let shown) = opened.open.state else {
        Issue.record("The sheet is not shown.")
        return
    }
    #expect(shown.tables == shownTrip)
    #expect(shown.parts.isEmpty)
}
