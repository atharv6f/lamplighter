// Making a folder from the side menu: the name typed goes as `folder.create`
// without the spaces around it, the folder is made, a name of only spaces
// sends nothing, a refused name stays in the field, and closing the field
// drops the name.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private let made = FolderCreateReturns(
    folder: MadeUp.folder("fld_made_up_new", name: "Garden"), atPos: 5)

@MainActor @Test(.timeLimit(.minutes(1))) func theNameTypedMakesTheFolder() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let naming = FolderNaming(acts: rig.runner)
    naming.name = "  Garden "
    #expect(!naming.made)
    async let saved: Void = naming.save()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("folder.create"))
    #expect(params(line)["name"] == .string("Garden"))
    await farEnd.write(resultLine(callNumber(line), made))
    await saved
    #expect(naming.made)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedNameStaysInTheField() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let naming = FolderNaming(acts: rig.runner)
    naming.name = "Garden"
    async let saved: Void = naming.save()
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("bad_request", kind: .invalidInput)))
    await saved
    #expect(!naming.made)
    #expect(naming.name == "Garden")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNameOfOnlySpacesSendsNothing() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let naming = FolderNaming(acts: rig.runner)
    naming.name = "   "
    await naming.save()
    #expect(!naming.made)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test func closingTheFieldDropsTheName() {
    let naming = FolderNaming(acts: nil)
    naming.name = "Garden"
    naming.close()
    #expect(naming.name.isEmpty)
}
