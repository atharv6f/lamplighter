// Changes that were made to a copy in another app: when they are looked for, which
// are picked at first, and what is sent when the owner settles them.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

private func change(_ id: String, both: Bool = false) -> CameBackChange {
    let words = { (text: String) in MarkedText(text: text, source: .you, unseen: [], cut: false) }
    return CameBackChange(
        id: id, sort: .changed, old: words("Before"), new: words("After"), both: both)
}

private func copy(_ name: String, in place: SendPlace, state: SendState = .sent) -> ArtifactSend {
    ArtifactSend(
        id: SendId(rawValue: name), version: 1, place: place, at: Time(Date()), state: state,
        canUndo: false,
        file: SentFile(
            name: "Harvest plan.docx", blob: BlobRef(id: "sent", bytes: 4), settled: false))
}

private let inGoogle = copy("k-g", in: .googleDrive)
private let inWord = copy("k-w", in: .word)
private let inPages = copy("k-p", in: .pages)

private func came(
    _ changes: [CameBackChange], shownOnly: Bool = false, file: String = "there"
) -> CameBack {
    CameBack(
        blob: BlobRef(id: file, bytes: 5), version: 2, changes: changes,
        shownOnly: shownOnly)
}

/// The changes coming back over a link, with a service the test plays.
@MainActor private final class Desk {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts", "files"])
    let apps = OpenedList()
    let farEnd: PipeFarEnd
    let back: ComingBack

    init() async {
        farEnd = await rig.link.connect()
        back = ComingBack(
            loader: rig.link.loader, acts: rig.runner, apps: apps, ids: CountingIds())
    }

    func answer(_ method: String, _ line: (Int) -> [UInt8]) async -> [String: Json] {
        let call = await sentCall(farEnd)
        #expect(call["method"] == .string(method))
        await farEnd.write(line(callNumber(call)))
        guard case .object(let params) = call["params"] else { return [:] }
        return params
    }

    /// The service says what is new in a copy.
    func say(_ came: CameBack) async -> [String: Json] {
        await answer("artifact.came_back") {
            resultLine($0, ArtifactCameBackReturns(came: came, atPos: 1))
        }
    }

    /// Looks by itself at Google's copy, with this in it.
    func found(_ found: CameBack) async {
        async let looked: Void = back.look(at: [inGoogle])
        _ = await say(found)
        await looked
    }

    func take(_ settle: ArtifactSettleReturns = ArtifactSettleReturns(version: 3, atPos: 4)) async
        -> [String: Json]
    {
        await answer("artifact.settle") { resultLine($0, settle) }
    }
}

private func file(_ text: String, _ hash: String) -> CopyAsked {
    .file(CopyBytes(data: Data(text.utf8), sha256: hash))
}

@MainActor @Test(.timeLimit(.minutes(1))) func allButWhatWasChangedHereTooIsPickedAtFirst() async {
    let desk = await Desk()
    let found = came([change("a"), change("b", both: true), change("c")])
    await desk.found(found)
    #expect(desk.back.state == .changed(inGoogle, found))
    #expect(desk.back.picked == ["a", "c"])
    desk.back.turn(change("a"))
    desk.back.turn(change("b"))
    #expect(desk.back.picked == ["b", "c"])
    // The same found again, in a file with other bytes, leaves what the owner picked.
    await desk.found(came([change("a"), change("b", both: true), change("c")], file: "anew"))
    #expect(desk.back.picked == ["b", "c"])
    async let done = desk.back.takeIn()
    let params = await desk.take()
    #expect(await done)
    #expect(params["send"] == .string("k-g"))
    #expect(params["file"] == .string("there"))
    #expect(params["version"] == .int(2))
    #expect(params["take"] == .array([.string("b"), .string("c")]))
    #expect(desk.back.state == .quiet)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLookAtAnotherTabsCopiesLetsTheFirstGo() async {
    let desk = await Desk()
    let ofAnotherTab = copy("k-2", in: .googleDrive), found = came([change("b")])
    async let first: Void = desk.back.look(at: [inGoogle])
    let unanswered = await sentCall(desk.farEnd)
    // The same copies again are not read twice.
    await desk.back.look(at: [inGoogle])
    async let second: Void = desk.back.look(at: [ofAnotherTab])
    let asked = await desk.say(found)
    await second
    #expect(asked["send"] == .string("k-2"))
    await desk.farEnd.write(
        resultLine(
            callNumber(unanswered), ArtifactCameBackReturns(came: came([change("a")]), atPos: 1)))
    await first
    #expect(desk.back.state == .changed(ofAnotherTab, found))
}

@MainActor @Test(.timeLimit(.minutes(1))) func leavingThemOutTakesNone() async {
    let desk = await Desk()
    await desk.found(came([change("a")]))
    async let done = desk.back.leaveOut()
    let params = await desk.take()
    #expect(await done)
    #expect(params["take"] == .array([]))
    #expect(desk.back.state == .quiet)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressThatWasTurnedDownKeepsTheList() async {
    let desk = await Desk()
    let found = came([change("a")])
    await desk.found(found)
    async let done = desk.back.takeIn()
    _ = await desk.answer("artifact.settle") {
        refusalLine($0, madeUpRefusal("artifact_changed", kind: .conflict))
    }
    #expect(await !done)
    #expect(desk.back.state == .changed(inGoogle, found))
    #expect(desk.back.press != nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func wordsFileIsHandedOverOnlyWhenItIsAnother() async {
    let desk = await Desk()
    await desk.apps.say(file("sent", "sent"), of: "k-w")
    // Nothing is asked of the service, or this would wait for its answer.
    await desk.back.look(at: [inWord])
    #expect(desk.back.state == .quiet)
    await desk.apps.say(file("there", "there"), of: "k-w")
    async let looked: Void = desk.back.look(at: [inWord])
    let added = await desk.answer("file.add") {
        resultLine(
            $0, FileAddReturns(received: 5, file: madeUpFile("there", name: "a.docx"), atPos: 1))
    }
    #expect(added["base64"] == .string(Data("there".utf8).base64EncodedString()))
    #expect(added["size"] == .int(5))
    let asked = await desk.say(came([change("a")]))
    await looked
    #expect(asked["file"] == .string("there"))
    #expect(desk.back.state == .changed(inWord, came([change("a")])))
}

@MainActor @Test(.timeLimit(.minutes(1))) func pagesIsAskedOnlyAfterAPress() async {
    let desk = await Desk()
    await desk.apps.say(.notAllowed, of: "k-p")
    await desk.back.look(at: [inPages])
    #expect(desk.back.state == .quiet)
    for (answer, words) in [
        (CopyAsked.notAllowed, SendOutWords.notAllowed), (.notOpen, SendOutWords.notOpen),
        (.severalOpen, SendOutWords.severalOpen), (.failed, SendOutWords.notRead),
    ] {
        await desk.apps.say(answer, of: "k-p")
        await desk.back.look(into: inPages)
        #expect(desk.back.state == .trouble(.app(words)))
    }
    desk.back.close()
    #expect(desk.back.state == .quiet)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressSaysThatNothingIsNew() async {
    let desk = await Desk()
    for (found, shownOnly) in [
        (came([]), false), (came([], shownOnly: true), true),
    ] {
        async let looked: Void = desk.back.look(into: inGoogle)
        _ = await desk.say(found)
        await looked
        #expect(desk.back.state == .nothingNew(shownOnly: shownOnly))
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatGoesWrongIsSaidOnlyAfterAPress() async {
    let desk = await Desk()
    let found = came([change("a")])
    let refused = madeUpRefusal("not_brought_back", kind: .unavailable)
    await desk.found(found)
    async let looked: Void = desk.back.look(at: [inGoogle])
    _ = await desk.answer("artifact.came_back") { refusalLine($0, refused) }
    await looked
    // The list that was there stays too.
    #expect(desk.back.state == .changed(inGoogle, found))
    async let pressed: Void = desk.back.look(into: inGoogle)
    _ = await desk.answer("artifact.came_back") { refusalLine($0, refused) }
    await pressed
    #expect(desk.back.state == .trouble(.service(refused.message)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressIsNotLostWhileItLooksByItself() async {
    let desk = await Desk()
    async let itself: Void = desk.back.look(at: [inGoogle])
    let first = await sentCall(desk.farEnd)
    async let pressed: Void = desk.back.look(into: inGoogle)
    let second = await sentCall(desk.farEnd)
    await desk.farEnd.write(
        resultLine(
            callNumber(first), ArtifactCameBackReturns(came: came([change("old")]), atPos: 1)))
    await itself
    #expect(desk.back.state == .looking)
    await desk.farEnd.write(
        resultLine(callNumber(second), ArtifactCameBackReturns(came: came([]), atPos: 1)))
    await pressed
    #expect(desk.back.state == .nothingNew(shownOnly: false))
}

@MainActor @Test func onlyACopyThatIsThereWithItsFileComesBack() async {
    let desk = await Desk()
    #expect(desk.back.comesBack(inGoogle))
    #expect(!desk.back.comesBack(copy("k-1", in: .googleDrive, state: .takenBack)))
    let noFile = ArtifactSend(
        id: SendId(rawValue: "k-1"), version: 1, place: .notion, at: Time(Date()), state: .sent,
        canUndo: false)
    #expect(!desk.back.comesBack(noFile))
}

@MainActor @Test func theNewestCopyInEachAppCanBeLookedAt() async {
    let desk = await Desk()
    let older = copy("k-old", in: .word)
    #expect(
        desk.back.comingBack(of: [inPages, inWord, older, inGoogle]) == [inPages, inWord, inGoogle])
}

@Test func theLinesOverAListSayHowManyAndWhere() {
    #expect(SendOutWords.changes(1, in: .googleDrive).text == "1 change made in Google Docs")
    #expect(SendOutWords.changes(3, in: .word).text == "3 changes made in Word")
}
