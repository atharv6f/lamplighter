// The folder's own menu: a rename sends the new name and closes the title's
// field, the same name or none sends nothing, Escape keeps the name, and
// removing the folder takes the press of the service's card and goes home.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let larkspur = FolderId(rawValue: "fld_made_up_1")

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

/// Navigation that has the folder's page open, so going home shows.
@MainActor private func onTheFolder() -> Navigation {
    Navigation(top: .folder(larkspur))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRenameSendsTheNewNameAndClosesTheField() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let edits = FolderEdits(larkspur, acts: rig.runner, navigation: onTheFolder())
    edits.beginRename(from: "Larkspur")
    #expect(edits.renaming == "Larkspur")
    edits.renaming = " Larkspur work "
    async let saved: Void = edits.saveRename(over: "Larkspur")
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("folder.rename"))
    #expect(params(line)["folder"] == .string("fld_made_up_1"))
    #expect(params(line)["name"] == .string("Larkspur work"))
    await farEnd.write(resultLine(callNumber(line), FolderRenameReturns(atPos: 6)))
    await saved
    #expect(edits.renaming == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedRenameKeepsTheField() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let edits = FolderEdits(larkspur, acts: rig.runner, navigation: onTheFolder())
    edits.beginRename(from: "Larkspur")
    edits.renaming = "Larkspur work"
    async let saved: Void = edits.saveRename(over: "Larkspur")
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("bad_request", kind: .invalidInput)))
    await saved
    #expect(edits.renaming == "Larkspur work")
}

@MainActor @Test(.timeLimit(.minutes(1))) func theSameNameOrNoneSendsNothing() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let edits = FolderEdits(larkspur, acts: rig.runner, navigation: onTheFolder())
    edits.beginRename(from: "Larkspur")
    edits.renaming = "Larkspur "
    await edits.saveRename(over: "Larkspur")
    #expect(edits.renaming == nil)
    edits.beginRename(from: "Larkspur")
    edits.renaming = "  "
    await edits.saveRename(over: "Larkspur")
    #expect(edits.renaming == nil)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test func escapeKeepsTheNameAndTheReaderCannotRename() {
    let edits = FolderEdits(larkspur, acts: nil, navigation: onTheFolder())
    edits.beginRename(from: "Larkspur")
    #expect(edits.renaming == nil)
    let rig = ActRig()
    let live = FolderEdits(larkspur, acts: rig.runner, navigation: onTheFolder())
    live.beginRename(from: "Larkspur")
    live.cancelRename()
    #expect(live.renaming == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func removingTheFolderTakesThePressOfItsCardThenGoesHome()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = onTheFolder()
    let edits = FolderEdits(larkspur, acts: rig.runner, navigation: navigation)
    async let pressed: Void = edits.removeFolder()
    let first = await sentCall(farEnd)
    #expect(first["method"] == .string("folder.remove"))
    #expect(params(first)["folder"] == .string("fld_made_up_1"))
    await farEnd.write(
        refusalLine(
            callNumber(first),
            madeUpRefusal(
                "confirmation_needed", kind: .needsUser, challenge: madeUpChallenge(.press))))
    await pressed
    #expect(navigation.current == .folder(larkspur))
    guard let card = edits.remove?.card else {
        Issue.record("no card")
        return
    }
    await rig.arm(card)
    async let confirmed: Void = edits.confirmRemove()
    let second = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(second), FolderRemoveReturns(atPos: 7)))
    await confirmed
    #expect(navigation.current == .home)
}
