// The rename of a chat: Return sends the new name, or none to take the name
// away; going elsewhere saves what was typed; a field left as it opened sends
// nothing; and the field closes once the name is saved, by whichever send.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

/// The chat as the service's record shows it: by the owner's name for it,
/// else by its first words.
private func shown(
    _ id: String = "ses_made_up_1", name: String?, firstWords: MarkedText? = nil
) -> Session {
    let session = MadeUp.session(id)
    return Session(
        id: session.id, sessionKind: session.sessionKind, name: name, firstWords: firstWords,
        beganOn: session.beganOn, replyPlace: session.replyPlace, keptHere: session.keptHere,
        thinking: .normal, answers: .normal, readOutside: session.readOutside, mode: session.mode,
        startedAt: session.startedAt,
        lastAt: session.lastAt, state: session.state)
}

/// The params of an act that was sent.
private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private func saved(_ line: [String: Json]) -> [UInt8] {
    resultLine(callNumber(line), SessionRenameReturns(atPos: 6))
}

private func refused(_ line: [String: Json]) -> [UInt8] {
    refusalLine(callNumber(line), madeUpRefusal("bad_request", kind: .invalidInput))
}

/// The rename as "Rename" in the title starts it.
@MainActor private func begun(_ shown: Session, _ rig: ActRig) -> ChatRename {
    ChatRename(of: shown, in: .title, acts: rig.runner)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRenameSendsTheNameWithoutItsSpaces() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = begun(shown(name: "Invoices"), rig)
    #expect(rename.typed == "Invoices")
    rename.typed = " Invoices for 2026 "
    async let ended: Void = rename.save()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.rename"))
    #expect(params(line)["session"] == .string("ses_made_up_1"))
    #expect(params(line)["name"] == .string("Invoices for 2026"))
    #expect(!rename.isOver)
    await farEnd.write(saved(line))
    await ended
    #expect(rename.isOver)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anEmptiedFieldTakesTheNameAway() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = begun(shown(name: "Invoices"), rig)
    rename.typed = "  "
    async let ended: Void = rename.save()
    let line = await sentCall(farEnd)
    // The contract reads a name left out as null: no name.
    #expect(params(line)["name"] == nil)
    #expect(params(line)["session"] == .string("ses_made_up_1"))
    await farEnd.write(saved(line))
    await ended
    #expect(rename.isOver)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFieldLeftAsItOpenedSendsNothing() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    // By Return and by going elsewhere, for a name and for none. The name may
    // be another by now, and the old one must not take its place.
    for name in ["Invoices", nil] {
        let returned = begun(shown(name: name), rig)
        returned.typed += " "
        await returned.save()
        #expect(returned.isOver)
        let left = begun(shown(name: name), rig)
        await left.leave()
        #expect(left.isOver)
    }
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatWithNoNameStartsItsFieldWithItsFirstWords()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let words = MarkedText(text: "Plan the\nmade-up trip ", source: .you, unseen: [], cut: true)
    let offered = begun(shown(name: nil, firstWords: words), rig)
    #expect(offered.typed == "Plan the made-up trip")
    // Left as offered, the first words are not made the chat's name.
    await offered.save()
    #expect(offered.isOver)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    // First words with a character a reader cannot see are not offered.
    let hidden = MarkedText(
        text: "Plan\u{200B} it", source: .you,
        unseen: [Unseen(start: 4, end: 5, name: "ZERO WIDTH SPACE")], cut: false)
    #expect(begun(shown(name: nil, firstWords: hidden), rig).typed == "")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedRenameKeepsTheFieldAndEscapeDropsIt() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = begun(shown(name: nil), rig)
    rename.typed = "Invoices"
    async let ended: Void = rename.save()
    await farEnd.write(refused(await sentCall(farEnd)))
    await ended
    #expect(!rename.isOver)
    #expect(rename.typed == "Invoices")
    rename.cancel()
    #expect(rename.isOver)
}

@MainActor @Test(.timeLimit(.minutes(1))) func goingElsewhereDoesNotSendARefusedNameAgain() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    // An empty one too: its refusal and the way to press again stay.
    for name in ["Taxes", ""] {
        let rename = begun(shown(name: "Invoices"), rig)
        rename.typed = name
        async let ended: Void = rename.save()
        await farEnd.write(refused(await sentCall(farEnd)))
        await ended
        await rename.leave()
        #expect(!rename.isOver)
    }
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNameTypedOnWhileOneIsSentStaysUntilItIsSavedToo()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = begun(shown(name: "Invoices"), rig)
    rename.typed = "Taxes"
    async let first: Void = rename.save()
    let line = await sentCall(farEnd)
    rename.typed = "Taxes 2026"
    await farEnd.write(saved(line))
    await first
    #expect(rename.control.result != nil)
    #expect(!rename.isOver)
    #expect(rename.didNotGo)
    async let second: Void = rename.save()
    let next = await sentCall(farEnd)
    #expect(params(next)["name"] == .string("Taxes 2026"))
    await farEnd.write(saved(next))
    await second
    #expect(rename.isOver)
}

@MainActor @Test(.timeLimit(.minutes(1))) func goingElsewhereSavesWhatWasTyped() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = begun(shown(name: "Invoices"), rig)
    rename.typed = "Taxes"
    async let left: Void = rename.leave()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.rename"))
    #expect(params(line)["name"] == .string("Taxes"))
    await farEnd.write(saved(line))
    await left
    #expect(rename.isOver)
}

@MainActor @Test(.timeLimit(.minutes(1))) func goingElsewhereNeverTakesTheNameAway() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = begun(shown(name: "Invoices"), rig)
    rename.typed = " "
    await rename.leave()
    #expect(rename.isOver)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func goingElsewhereLetsARenameOnItsWayEnd() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = begun(shown(name: "Invoices"), rig)
    rename.typed = ""
    async let ended: Void = rename.save()
    let line = await sentCall(farEnd)
    // Return took the name away, and the field lost the keyboard before the
    // service answered.
    await rename.leave()
    #expect(!rename.isOver)
    await farEnd.write(saved(line))
    await ended
    #expect(rename.control.result != nil)
    #expect(rename.isOver)
}

/// The link drops before the answer, so whether the name was saved is not
/// known.
@MainActor private func unanswered(_ rig: ActRig) async -> ChatRename {
    let farEnd = await rig.link.connect()
    let rename = begun(shown(name: "Invoices"), rig)
    rename.typed = "Taxes"
    async let ended: Void = rename.save()
    _ = await sentCall(farEnd)
    await farEnd.close()
    await ended
    return rename
}

@MainActor @Test(.timeLimit(.minutes(1))) func theFieldClosesWhenALaterSendSavesTheName() async {
    let rig = ActRig()
    let rename = await unanswered(rig)
    #expect(rename.control.state == .notConfirmed)
    #expect(!rename.isOver)
    // With the link back, the act goes once more by itself. As in the app, it
    // is acts being allowed again that wakes it.
    rig.sendSwitch.mayBeSent = false
    let farEnd = await rig.linkBack()
    let line = await sentCall(farEnd)
    #expect(params(line)["name"] == .string("Taxes"))
    await farEnd.write(saved(line))
    while !rename.isOver, !Task.isCancelled {
        await Task.yield()
    }
    #expect(rename.isOver)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewNameTakesThePlaceOfOneWithNoAnswer() async {
    let rig = ActRig()
    let rename = await unanswered(rig)
    rename.typed = "Taxes 2026"
    let farEnd = await rig.link.connect()
    async let ended: Void = rename.save()
    let line = await sentCall(farEnd)
    #expect(params(line)["name"] == .string("Taxes 2026"))
    await farEnd.write(saved(line))
    await ended
    #expect(rename.isOver)
}

@MainActor @Test(.timeLimit(.minutes(1))) func putBackAsItWasARefusedNameSendsNothing() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    // Refused, "Taxes" changed nothing, so there is nothing to put back.
    let refusedOne = begun(shown(name: "Invoices"), rig)
    refusedOne.typed = "Taxes"
    async let first: Void = refusedOne.save()
    await farEnd.write(refused(await sentCall(farEnd)))
    await first
    refusedOne.typed = "Invoices"
    await refusedOne.save()
    #expect(refusedOne.isOver)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theOldNameIsSentOverOneThatMayBeSaved() async {
    let rig = ActRig()
    let unknown = await unanswered(rig)
    unknown.typed = "Invoices"
    let back = await rig.link.connect()
    async let second: Void = unknown.save()
    let line = await sentCall(back)
    #expect(params(line)["name"] == .string("Invoices"))
    await back.write(saved(line))
    await second
    #expect(unknown.isOver)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNameThatCouldNotBeSentGoesTheNextTime() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let rename = begun(shown(name: "Invoices"), rig)
    rename.typed = "Taxes"
    rig.sendSwitch.mayBeSent = false
    await rename.leave()
    #expect(rename.control.state == .ended(.notSent))
    #expect(!rename.isOver)
    #expect(rename.didNotGo)
    rig.sendSwitch.mayBeSent = true
    async let left: Void = rename.leave()
    let line = await sentCall(farEnd)
    #expect(params(line)["name"] == .string("Taxes"))
    await farEnd.write(saved(line))
    await left
    #expect(rename.isOver)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theFieldClosesToShowWhatWasSaved() async {
    let rig = ActRig()
    let rename = await unanswered(rig)
    rename.control.seeWhatWasSaved()
    #expect(rename.isOver)
}

// The window's part: where the field is, and what becomes of it when the
// owner goes on.

@MainActor @Test(.timeLimit(.minutes(1))) func aNameThatDidNotGoShowsInTheRowOnceItsPageIsClosed()
    async throws
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let window = ChatsInOrderWindow.of(Navigation(), local: [:])
    let chat = shown(name: "Invoices")
    window.beginRenaming(chat, in: .title, acts: rig.runner)
    let rename = try #require(window.rename(inTitleOf: chat.id, acts: rig.runner))
    rename.typed = "Taxes"
    #expect(window.chatsKeptListed(acts: rig.runner) == [])
    async let left: Void = rename.leave()
    let line = await sentCall(farEnd)
    // On its way, the row shows the name as it was.
    #expect(window.rename(inRowOf: chat.id, pageIsOpen: false, acts: rig.runner) == nil)
    await farEnd.write(refused(line))
    await left
    let inRow = window.rename(inRowOf: chat.id, pageIsOpen: false, acts: rig.runner)
    #expect(inRow?.typed == "Taxes")
    #expect(inRow?.takesTheKeyboard == false)
    #expect(window.chatsKeptListed(acts: rig.runner) == [chat.id])
    // With its page open it is in the title, and never in both.
    #expect(window.rename(inRowOf: chat.id, pageIsOpen: true, acts: rig.runner) == nil)
    #expect(window.rename(inTitleOf: chat.id, acts: rig.runner) === inRow)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anotherPageSavesTheNameTypedInATitle() async throws {
    let rig = ActRig()
    let trial = ActRig()
    let farEnd = await rig.link.connect()
    let window = ChatsInOrderWindow.of(Navigation(), local: [:])
    let chat = shown(name: "Invoices")
    window.beginRenaming(chat, in: .title, acts: rig.runner)
    let rename = try #require(window.rename(inTitleOf: chat.id, acts: rig.runner))
    rename.typed = "Taxes"
    // A panel beside the chat leaves its title there, and the trial copy's
    // page is not the owner's service's.
    window.leaveTitles(besides: chat.id, acts: rig.runner)
    window.leaveTitles(besides: nil, acts: trial.runner)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    // A save has a turn of its own, so the read alone can be sent before it.
    #expect(rename.control.state == .ready)
    window.leaveTitles(besides: nil, acts: rig.runner)
    let line = await sentCall(farEnd)
    #expect(params(line)["name"] == .string("Taxes"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNameTypedInARowWaitsUntilTheWindowCloses()
    async throws
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let window = ChatsInOrderWindow.of(Navigation(), local: [:])
    let chat = shown(name: "Invoices")
    window.beginRenaming(chat, in: .row, acts: rig.runner)
    let rename = try #require(
        window.rename(inRowOf: chat.id, pageIsOpen: false, acts: rig.runner))
    rename.typed = "Taxes"
    // The app may open a page itself while the owner types, such as a chat
    // just started. The row stays, also when its folder closes.
    window.leaveTitles(besides: nil, acts: rig.runner)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    // A save has a turn of its own, so the read alone can be sent before it.
    #expect(rename.control.state == .ready)
    #expect(window.chatsKeptListed(acts: rig.runner) == [chat.id])
    window.leaveEveryRename()
    let line = await sentCall(farEnd)
    #expect(params(line)["name"] == .string("Taxes"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anotherSourceSavesTheNamesOfTheOneThatWent()
    async throws
{
    let rig = ActRig()
    let trial = ActRig()
    let farEnd = await rig.link.connect()
    let window = ChatsInOrderWindow.of(Navigation(), local: [:])
    let chat = shown(name: "Invoices")
    window.beginRenaming(chat, in: .title, acts: rig.runner)
    let rename = try #require(window.rename(inTitleOf: chat.id, acts: rig.runner))
    rename.typed = "Taxes"
    // The source shown is the chat's own: the name is still typed on.
    window.leaveSources(besides: rig.runner)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    // A save has a turn of its own, so the read alone can be sent before it.
    #expect(rename.control.state == .ready)
    window.leaveSources(besides: trial.runner)
    let line = await sentCall(farEnd)
    #expect(params(line)["name"] == .string("Taxes"))
}

@MainActor @Test func aFieldTakesTheKeyboardOnceForEachRename() {
    let rename = begun(shown(name: "Invoices"), ActRig())
    #expect(rename.takesTheKeyboard)
    rename.tookTheKeyboard()
    #expect(!rename.takesTheKeyboard)
    rename.open(in: .row)
    #expect(rename.takesTheKeyboard)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anotherChatsRenameSavesTheFirst() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let window = ChatsInOrderWindow.of(Navigation(), local: [:])
    let first = shown(name: "Invoices")
    let second = shown("ses_made_up_2", name: "Trip")
    window.beginRenaming(first, in: .row, acts: rig.runner)
    window.rename(inRowOf: first.id, pageIsOpen: false, acts: rig.runner)?.typed = "Taxes"
    window.beginRenaming(second, in: .row, acts: rig.runner)
    let line = await sentCall(farEnd)
    #expect(params(line)["session"] == .string("ses_made_up_1"))
    #expect(params(line)["name"] == .string("Taxes"))
    #expect(window.rename(inRowOf: second.id, pageIsOpen: false, acts: rig.runner)?.typed == "Trip")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFieldOpenedAgainStaysWhenTheNameIsSaved()
    async throws
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let window = ChatsInOrderWindow.of(Navigation(), local: [:])
    let chat = shown(name: "Invoices")
    window.beginRenaming(chat, in: .title, acts: rig.runner)
    let rename = try #require(window.rename(inTitleOf: chat.id, acts: rig.runner))
    rename.typed = "Taxes"
    // The press that opens the row's menu saves the name, and "Rename" comes
    // before the service answered.
    async let left: Void = rename.leave()
    let line = await sentCall(farEnd)
    window.beginRenaming(chat, in: .row, acts: rig.runner)
    await farEnd.write(saved(line))
    await left
    #expect(window.rename(inRowOf: chat.id, pageIsOpen: true, acts: rig.runner) === rename)
    // Left as it is, it closes and sends nothing more.
    await rename.leave()
    #expect(rename.isOver)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNameTypedForOneServiceNeverGoesToTheOther() async {
    let owners = ActRig()
    let trial = ActRig()
    let farEnd = await owners.link.connect()
    let window = ChatsInOrderWindow.of(Navigation(), local: [:])
    let chat = shown(name: "Invoices")
    window.beginRenaming(chat, in: .row, acts: owners.runner)
    let first = window.rename(inRowOf: chat.id, pageIsOpen: false, acts: owners.runner)
    first?.typed = "Taxes"
    // The trial copy has a chat with the same id, and no field for it yet.
    #expect(window.rename(inRowOf: chat.id, pageIsOpen: false, acts: trial.runner) == nil)
    window.beginRenaming(chat, in: .row, acts: trial.runner)
    let second = window.rename(inRowOf: chat.id, pageIsOpen: false, acts: trial.runner)
    #expect(second?.typed == "Invoices")
    #expect(await owners.link.nextIsOnlyARead(farEnd))
    #expect(first?.control.state == .ready)
}

@MainActor @Test(.timeLimit(.minutes(1))) func renamingTheSameChatElsewhereTakesTheTypedNameThere()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let window = ChatsInOrderWindow.of(Navigation(), local: [:])
    let chat = shown(name: "Invoices")
    window.beginRenaming(chat, in: .title, acts: rig.runner)
    window.rename(inTitleOf: chat.id, acts: rig.runner)?.typed = "Taxes"
    window.beginRenaming(chat, in: .row, acts: rig.runner)
    #expect(window.rename(inTitleOf: chat.id, acts: rig.runner) == nil)
    let inRow = window.rename(inRowOf: chat.id, pageIsOpen: true, acts: rig.runner)
    #expect(inRow?.typed == "Taxes")
    #expect(inRow?.takesTheKeyboard == true)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    // Closed, it starts anew from the name shown.
    inRow?.cancel()
    #expect(window.rename(inRowOf: chat.id, pageIsOpen: true, acts: rig.runner) == nil)
    window.beginRenaming(chat, in: .title, acts: rig.runner)
    #expect(window.rename(inTitleOf: chat.id, acts: rig.runner)?.typed == "Invoices")
}

@MainActor @Test func aPictureStartsWithAChatBeingRenamed() {
    let rig = ActRig()
    let chat = shown(name: "Invoices")
    func window(_ place: String) -> ChatsInOrderWindow {
        let window = ChatsInOrderWindow.of(
            Navigation(), local: ["chats.renaming": .object([place: .string("ses_made_up_1")])])
        window.beginSeededRename(of: shown("ses_made_up_2", name: "Trip"), acts: rig.runner)
        window.beginSeededRename(of: chat, acts: rig.runner)
        return window
    }
    #expect(window("title").rename(inTitleOf: chat.id, acts: rig.runner) != nil)
    let row = window("row")
    #expect(row.rename(inRowOf: chat.id, pageIsOpen: true, acts: rig.runner) != nil)
    #expect(row.rename(inTitleOf: chat.id, acts: rig.runner) == nil)
    // Once closed it stays closed.
    row.rename(inRowOf: chat.id, pageIsOpen: true, acts: rig.runner)?.cancel()
    row.beginSeededRename(of: chat, acts: rig.runner)
    #expect(row.rename(inRowOf: chat.id, pageIsOpen: true, acts: rig.runner) == nil)
}
