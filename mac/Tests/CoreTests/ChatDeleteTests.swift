// Deleting and exporting a chat: a chat whose first message still waits has
// no newest place, so the deletion is drawn off with words that say why;
// with one it sends the folder its copy goes to, a leading ~ made into the
// home folder, with the place the chat had when the owner was asked. An
// export sends the folder as typed and shows the path the service wrote.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let invoices = SessionId(rawValue: "ses_made_up_1")
private let home = "/Users/made-up"

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

/// A store whose chat has this newest place, or none while its first message
/// waits.
@MainActor private func store(newest: Pos?) -> Store {
    let store = Store()
    store.applyRead(SessionListReturns(sessions: [chat(newest: newest)], atPos: 42))
    return store
}

private func chat(newest: Pos?) -> Session {
    MadeUp.session(
        invoices.rawValue,
        with: ["name": .string("Invoices"), "newest_pos": newest.map { .int($0) } ?? .null])
}

@MainActor @Test(.timeLimit(.minutes(1)))
func whileTheFirstMessageWaitsTheDeletionIsOffWithItsWords() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let deletion = ChatDelete(
        of: chat(newest: nil), in: store(newest: nil), home: home, acts: rig.runner)
    #expect(deletion.notYet == "This chat can be deleted once its first message is saved.")
    await deletion.delete()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func oneYesDeletesTheChatAfterItsCopy() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    // The chat has moved on since the owner was asked. They have not been
    // told, so the place they saw is sent.
    let deletion = ChatDelete(
        of: chat(newest: 42), in: store(newest: 50), home: home, acts: rig.runner)
    #expect(deletion.thing == .chat(invoices))
    #expect(deletion.name == .chat(.named(RecordText("Invoices"))))
    #expect(deletion.notYet == nil)
    async let pressed: Void = deletion.delete()
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("session.delete"))
    #expect(params(sent)["session"] == .string("ses_made_up_1"))
    #expect(params(sent)["export_to"] == .string("/Users/made-up/Lamplighter exports"))
    #expect(params(sent)["expect"] == .int(42))
    let deleted = SessionDeleteReturns(
        path: "/Users/made-up/Lamplighter exports/invoices", events: 120, bytes: 4096, atPos: 43)
    await farEnd.write(resultLine(callNumber(sent), deleted))
    await pressed
    #expect(deletion.control.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func onceToldTheChatChangedAnotherPressDeletesItAsItIsNow() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let held = store(newest: 50)
    let deletion = ChatDelete(of: chat(newest: 42), in: held, home: home, acts: rig.runner)
    async let first: Void = deletion.delete()
    let refused = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(refused), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await first
    async let second: Void = deletion.delete()
    let sent = await sentCall(farEnd)
    #expect(params(sent)["expect"] == .int(50))
    // Another refusal says nothing of a change, so the place stays.
    await farEnd.write(refusalLine(callNumber(sent), madeUpRefusal("run_open", kind: .conflict)))
    await second
    held.applyRead(SessionListReturns(sessions: [chat(newest: 60)], atPos: 60))
    async let third: Void = deletion.delete()
    let last = await sentCall(farEnd)
    #expect(params(last)["expect"] == .int(50))
    await farEnd.write(refusalLine(callNumber(last), madeUpRefusal("run_open", kind: .conflict)))
    await third
}

@MainActor @Test func theQuestionSaysTheFolderTheCopyGoesTo() {
    #expect(Deletable.chat(invoices).consequence.text.contains(chatDeleteFirstFolder))
}

@Test func onlyALeadingTildeIsTheHomeFolder() {
    #expect(chatDeleteFolderSent("~", home: home) == "/Users/made-up")
    #expect(chatDeleteFolderSent("~/Exports", home: home) == "/Users/made-up/Exports")
    #expect(chatDeleteFolderSent("~other/Exports", home: home) == "~other/Exports")
    #expect(chatDeleteFolderSent("/Volumes/Backup/~/x", home: home) == "/Volumes/Backup/~/x")
    #expect(chatDeleteFolderSent(" ~/Exports", home: home) == " ~/Exports")
    #expect(chatDeleteFolderSent("~/Exports", home: nil) == "~/Exports")
}

@MainActor @Test(.timeLimit(.minutes(1))) func anExportSendsTheFolderAndShowsWhatWasWritten() async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let panel = ChatExport(invoices, home: home, acts: rig.runner)
    #expect(panel.folder == "~/Lamplighter exports")
    #expect(panel.written == nil)
    async let pressed: Void = panel.export()
    let first = await sentCall(farEnd)
    #expect(first["method"] == .string("session.export"))
    #expect(params(first)["session"] == .string("ses_made_up_1"))
    #expect(params(first)["to"] == .string("/Users/made-up/Lamplighter exports"))
    let written = SessionExportReturns(
        path: "/Users/made-up/Lamplighter exports/invoices.jsonl", events: 120, bytes: 4096,
        atPos: 43)
    await farEnd.write(resultLine(callNumber(first), written))
    await pressed
    #expect(panel.written == "/Users/made-up/Lamplighter exports/invoices.jsonl")
}

@MainActor @Test(.timeLimit(.minutes(1))) func anExportWithNoFolderSendsNothing() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let panel = ChatExport(invoices, home: home, acts: rig.runner)
    panel.folder = ""
    #expect(!panel.canExport)
    await panel.export()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    #expect(!ChatExport(invoices, home: home, acts: nil).canExport)
}
