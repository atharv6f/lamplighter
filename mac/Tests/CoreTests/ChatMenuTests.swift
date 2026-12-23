// The chat's menu and the bars around its composer: a rename sends the new
// name, or none to take the name away; "Replies go to" and "Carry on here"
// move the reply place; a move to a folder files the chat, takes it out, or
// makes a folder first; and "Take it back" sends the kept message's id.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let invoices = SessionId(rawValue: "ses_made_up_1")

/// The chat as its page shows it: by the owner's name for it, else by its
/// first words.
private func shown(name: String?, firstWords: MarkedText? = nil) -> Session {
    let session = MadeUp.session("ses_made_up_1")
    return Session(
        id: session.id, sessionKind: session.sessionKind, name: name, firstWords: firstWords,
        beganOn: session.beganOn, replyPlace: session.replyPlace, private: session.private,
        readOutside: session.readOutside, mode: session.mode, startedAt: session.startedAt,
        lastAt: session.lastAt, state: session.state)
}

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRenameSendsTheNameWithoutItsSpaces() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = ChatRename(invoices, acts: rig.runner)
    rename.begin(from: shown(name: "Invoices"))
    #expect(rename.renaming == "Invoices")
    rename.renaming = " Invoices for 2026 "
    async let saved: Void = rename.save(over: "Invoices")
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.rename"))
    #expect(params(line)["session"] == .string("ses_made_up_1"))
    #expect(params(line)["name"] == .string("Invoices for 2026"))
    await farEnd.write(resultLine(callNumber(line), SessionRenameReturns(atPos: 6)))
    await saved
    #expect(rename.renaming == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anEmptyFieldTakesTheNameAway() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = ChatRename(invoices, acts: rig.runner)
    rename.begin(from: shown(name: "Invoices"))
    rename.renaming = "  "
    async let saved: Void = rename.save(over: "Invoices")
    let line = await sentCall(farEnd)
    // The contract reads a name left out as null: no name.
    #expect(params(line)["name"] == nil)
    #expect(params(line)["session"] == .string("ses_made_up_1"))
    await farEnd.write(resultLine(callNumber(line), SessionRenameReturns(atPos: 6)))
    await saved
    #expect(rename.renaming == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theSameNameOrNoNameOverNoneSendsNothing() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = ChatRename(invoices, acts: rig.runner)
    rename.begin(from: shown(name: "Invoices"))
    rename.renaming = "Invoices "
    await rename.save(over: "Invoices")
    #expect(rename.renaming == nil)
    rename.begin(from: shown(name: nil))
    #expect(rename.renaming == "")
    await rename.save(over: nil)
    #expect(rename.renaming == nil)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatWithNoNameStartsItsFieldWithItsFirstWords()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = ChatRename(invoices, acts: rig.runner)
    let words = MarkedText(text: "Plan the\nmade-up trip ", source: .you, unseen: [], cut: true)
    rename.begin(from: shown(name: nil, firstWords: words))
    #expect(rename.renaming == "Plan the made-up trip")
    // Left as offered, the first words are not made the chat's name.
    await rename.save(over: nil)
    #expect(rename.renaming == nil)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    // First words with a character a reader cannot see are not offered.
    let hidden = MarkedText(
        text: "Plan\u{200B} it", source: .you,
        unseen: [Unseen(start: 4, end: 5, name: "ZERO WIDTH SPACE")], cut: false)
    rename.begin(from: shown(name: nil, firstWords: hidden))
    #expect(rename.renaming == "")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedRenameKeepsTheFieldAndEscapeDropsIt() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = ChatRename(invoices, acts: rig.runner)
    rename.begin(from: shown(name: nil))
    rename.renaming = "Invoices"
    async let saved: Void = rename.save(over: nil)
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("bad_request", kind: .invalidInput)))
    await saved
    #expect(rename.renaming == "Invoices")
    rename.cancel()
    #expect(rename.renaming == nil)
    let reader = ChatRename(invoices, acts: nil)
    reader.begin(from: shown(name: "Invoices"))
    #expect(reader.renaming == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func goingElsewhereSavesWhatWasTyped() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = ChatRename(invoices, acts: rig.runner)
    rename.begin(from: shown(name: "Invoices"))
    rename.renaming = "Taxes"
    async let left: Void = rename.leave(over: "Invoices")
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.rename"))
    #expect(params(line)["name"] == .string("Taxes"))
    await farEnd.write(resultLine(callNumber(line), SessionRenameReturns(atPos: 6)))
    await left
    #expect(rename.renaming == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func goingElsewhereNeverTakesTheNameAway() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = ChatRename(invoices, acts: rig.runner)
    rename.begin(from: shown(name: "Invoices"))
    rename.renaming = " "
    await rename.leave(over: "Invoices")
    #expect(rename.renaming == nil)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func goingElsewhereLetsARenameOnItsWayEnd() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = ChatRename(invoices, acts: rig.runner)
    rename.begin(from: shown(name: "Invoices"))
    rename.renaming = ""
    async let saved: Void = rename.save(over: "Invoices")
    let line = await sentCall(farEnd)
    // Return took the name away, and the field lost the keyboard before the
    // service answered.
    await rename.leave(over: "Invoices")
    #expect(rename.renaming == "")
    await farEnd.write(resultLine(callNumber(line), SessionRenameReturns(atPos: 6)))
    await saved
    #expect(rename.control?.result != nil)
    #expect(rename.renaming == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func repliesMoveToThePlacePickedOrCarryOnHere() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let move = ChatReplyPlace(invoices, acts: rig.runner)
    await move.move(to: .mac, from: .mac)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    async let picked: Void = move.move(to: .phone, from: .mac)
    let first = await sentCall(farEnd)
    #expect(first["method"] == .string("session.move"))
    #expect(params(first)["session"] == .string("ses_made_up_1"))
    #expect(params(first)["to"] == .string("phone"))
    let onPhone = MadeUp.session("ses_made_up_1", with: ["reply_place": .string("phone")])
    await farEnd.write(
        resultLine(callNumber(first), SessionMoveReturns(session: onPhone, atPos: 6)))
    await picked
    async let back: Void = move.move(to: .mac, from: .phone)
    let picked2 = await sentCall(farEnd)
    #expect(params(picked2)["to"] == .string("mac"))
    await farEnd.write(
        resultLine(callNumber(picked2), SessionMoveReturns(session: onPhone, atPos: 7)))
    await back
    async let carried: Void = move.carryOnHere()
    let second = await sentCall(farEnd)
    #expect(params(second)["to"] == .string("mac"))
    await farEnd.write(
        resultLine(callNumber(second), SessionMoveReturns(session: onPhone, atPos: 8)))
    await carried
}

@Test func thePhoneBarShowsOnlyWhileRepliesGoToThePhone() {
    #expect(chatPhoneBarShows(MadeUp.session("a", with: ["reply_place": .string("phone")])))
    #expect(
        !chatPhoneBarShows(
            MadeUp.session(
                "b", with: ["reply_place": .string("mac"), "began_on": .string("phone")])))
}

@MainActor @Test func theMoveListsTheFoldersByNameWithTheChatsOwnMarked() {
    let store = Store()
    store.folders = [
        FolderId(rawValue: "fld_a"): MadeUp.folder("fld_a", name: "Larkspur"),
        FolderId(rawValue: "fld_b"): MadeUp.folder("fld_b", name: "Home"),
    ]
    let filed = MadeUp.session("ses_made_up_1", with: ["folder": .string("fld_a")])
    let state = chatMoveState(filed, store: store)
    #expect(state.folders.map(\.name) == [RecordText("Home"), RecordText("Larkspur")])
    #expect(state.folders.map(\.holdsTheChat) == [false, true])
    #expect(state.canTakeOut)
    #expect(!chatMoveState(MadeUp.session("ses_made_up_2"), store: store).canTakeOut)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMoveFilesTheChatOrTakesItOut() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let move = ChatMove(invoices, acts: rig.runner)
    let larkspur = FolderId(rawValue: "fld_b")
    await move.file(in: larkspur, from: larkspur)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    async let filed: Void = move.file(in: larkspur, from: nil)
    let first = await sentCall(farEnd)
    #expect(first["method"] == .string("session.file"))
    #expect(params(first)["folder"] == .string("fld_b"))
    await farEnd.write(resultLine(callNumber(first), SessionFileReturns(atPos: 6)))
    await filed
    async let out: Void = move.file(in: nil, from: larkspur)
    let second = await sentCall(farEnd)
    // The contract reads a folder left out as null: out of its folder.
    #expect(params(second)["folder"] == nil)
    #expect(params(second)["session"] == .string("ses_made_up_1"))
    await farEnd.write(resultLine(callNumber(second), SessionFileReturns(atPos: 7)))
    await out
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewFolderIsMadeThenTheChatIsFiledInIt() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let move = ChatMove(invoices, acts: rig.runner)
    move.naming.name = " Taxes "
    async let done: Void = move.fileInANewFolder()
    let create = await sentCall(farEnd)
    #expect(create["method"] == .string("folder.create"))
    #expect(params(create)["name"] == .string("Taxes"))
    await farEnd.write(
        resultLine(
            callNumber(create),
            FolderCreateReturns(folder: MadeUp.folder("fld_new", name: "Taxes"), atPos: 6)))
    let file = await sentCall(farEnd)
    #expect(file["method"] == .string("session.file"))
    #expect(params(file)["session"] == .string("ses_made_up_1"))
    #expect(params(file)["folder"] == .string("fld_new"))
    await farEnd.write(resultLine(callNumber(file), SessionFileReturns(atPos: 7)))
    await done
    #expect(move.naming.name == "")
    await move.fileInANewFolder()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFolderNotMadeFilesNothing() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let move = ChatMove(invoices, acts: rig.runner)
    move.naming.name = "Taxes"
    async let done: Void = move.fileInANewFolder()
    let create = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(create), madeUpRefusal("bad_request", kind: .invalidInput)))
    await done
    #expect(move.naming.name == "Taxes")
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func takingAKeptMessageBackSendsItsId() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let takeBack = SafeModeChatTakeBack(
        ItemId(rawValue: "itm_made_up_4"), in: invoices, acts: rig.runner)
    async let taken: Void = takeBack.takeBack()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.take_back"))
    #expect(params(line)["session"] == .string("ses_made_up_1"))
    #expect(params(line)["message"] == .string("itm_made_up_4"))
    await farEnd.write(resultLine(callNumber(line), SessionTakeBackReturns(atPos: 6)))
    await taken
    #expect(takeBack.control?.result == SessionTakeBackReturns(atPos: 6))
}
