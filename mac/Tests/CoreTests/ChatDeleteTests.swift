// Deleting and exporting a chat: a chat whose first message still waits has
// no newest place, so the deletion is drawn off with words that say why;
// with one it sends the folder as typed, a leading ~ made into the home
// folder, with the place the panel drew. An export sends the same folder
// and shows the path the service wrote.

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

@MainActor @Test(.timeLimit(.minutes(1)))
func whileTheFirstMessageWaitsTheDeletionIsOffWithItsWords() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let panel = ChatDelete(invoices, newest: nil, home: home, acts: rig.runner)
    #expect(!panel.canDelete)
    #expect(panel.notYet == "This chat can be deleted once its first message is saved")
    await panel.delete()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theDeletionSendsTheFolderAsTypedWithThePlaceDrawn()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let panel = ChatDelete(invoices, newest: 42, home: home, acts: rig.runner)
    #expect(panel.canDelete)
    #expect(panel.notYet == nil)
    #expect(panel.folder == "~/Lamplighter exports")
    panel.folder = "~/Old chats/2026 "
    async let pressed: Void = panel.delete()
    let first = await sentCall(farEnd)
    #expect(first["method"] == .string("session.delete"))
    #expect(params(first)["session"] == .string("ses_made_up_1"))
    #expect(params(first)["export_to"] == .string("/Users/made-up/Old chats/2026 "))
    #expect(params(first)["expect"] == .int(42))
    await farEnd.write(
        refusalLine(
            callNumber(first),
            madeUpRefusal(
                "confirmation_needed", kind: .needsUser, challenge: madeUpChallenge(.press))))
    await pressed
    guard let control = panel.control, let card = control.card else {
        Issue.record("no card")
        return
    }
    await rig.arm(card)
    async let confirmed: Void = control.pressConfirming()
    let second = await sentCall(farEnd)
    #expect(params(second)["export_to"] == .string("/Users/made-up/Old chats/2026 "))
    let deleted = SessionDeleteReturns(
        path: "/Users/made-up/Old chats/2026/invoices.jsonl", events: 120, bytes: 4096, atPos: 43)
    await farEnd.write(resultLine(callNumber(second), deleted))
    await confirmed
    #expect(control.result == deleted)
}

@MainActor @Test(.timeLimit(.minutes(1))) func noFolderOrNoRunnerDeletesNothing() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let panel = ChatDelete(invoices, newest: 42, home: home, acts: rig.runner)
    panel.folder = ""
    #expect(!panel.canDelete)
    await panel.delete()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    #expect(!ChatDelete(invoices, newest: 42, home: home, acts: nil).canDelete)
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
