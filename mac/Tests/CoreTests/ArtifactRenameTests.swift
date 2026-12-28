// "Rename" over an artifact: what Return sends, when the field closes, and what
// happens when the title was changed meanwhile.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let plan = ArtifactId(rawValue: "a-00000000000a")

@MainActor private func opened(on rig: ActRig, typing title: String) -> ArtifactRename {
    let rename = ArtifactRename(plan, acts: rig.runner)
    rename.begin(from: "Picnic plan")
    rename.typed = title
    return rename
}

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1))) func returnSavesTheTitleAndClosesTheField() async {
    let rig = ActRig(capabilities: ["link", "artifacts"])
    let farEnd = await rig.link.connect()
    let rename = opened(on: rig, typing: " Lunch plan ")
    async let saved: Void = rename.save()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("artifact.rename"))
    #expect(params(line)["artifact"] == .string(plan.rawValue))
    #expect(params(line)["before"] == .string("Picnic plan"))
    #expect(params(line)["title"] == .string("Lunch plan"))
    await farEnd.write(resultLine(callNumber(line), ArtifactRenameReturns(atPos: 6)))
    await saved
    // The field stays until the new title was read.
    var typedWhileReading: String?
    await rename.came(to: rename.act?.state ?? .ready) {
        typedWhileReading = rename.typed
        return "Lunch plan"
    }
    #expect(typedWhileReading == " Lunch plan ")
    #expect(rename.typed == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aTitleChangedMeanwhileKeepsWhatWasTypedAndReturnThenGoesOverIt() async {
    let rig = ActRig(capabilities: ["link", "artifacts"])
    let farEnd = await rig.link.connect()
    let rename = opened(on: rig, typing: "Lunch plan")
    async let saved: Void = rename.save()
    await farEnd.write(
        refusalLine(
            callNumber(await sentCall(farEnd)),
            madeUpRefusal("changed_since_shown", kind: .conflict)))
    await saved
    await rename.came(to: rename.act?.state ?? .ready) { "Trip" }
    #expect(rename.typed == "Lunch plan")
    async let again: Void = rename.save()
    let line = await sentCall(farEnd)
    #expect(params(line)["before"] == .string("Trip"))
    await farEnd.write(resultLine(callNumber(line), ArtifactRenameReturns(atPos: 7)))
    await again
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aTitleThatIsNoTitleSaysNothingOfOneChangedMeanwhile() async {
    let rig = ActRig(capabilities: ["link", "artifacts"])
    let farEnd = await rig.link.connect()
    let rename = opened(on: rig, typing: "Too long")
    async let saved: Void = rename.save()
    await farEnd.write(
        refusalLine(
            callNumber(await sentCall(farEnd)), madeUpRefusal("bad_change", kind: .invalidInput)))
    await saved
    await rename.came(to: rename.act?.state ?? .ready) { "Trip" }
    rename.typed = "Lunch plan"
    async let again: Void = rename.save()
    let line = await sentCall(farEnd)
    // So the service refuses it, and the owner is told.
    #expect(params(line)["before"] == .string("Picnic plan"))
    await farEnd.write(resultLine(callNumber(line), ArtifactRenameReturns(atPos: 7)))
    await again
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatIsTypedOnAfterReturnStays() async {
    let rig = ActRig(capabilities: ["link", "artifacts"])
    let farEnd = await rig.link.connect()
    let rename = opened(on: rig, typing: "Lunch")
    async let saved: Void = rename.save()
    let line = await sentCall(farEnd)
    rename.typed = "Lunch outside"
    await farEnd.write(resultLine(callNumber(line), ArtifactRenameReturns(atPos: 6)))
    await saved
    await rename.came(to: .done) { "Lunch" }
    #expect(rename.typed == "Lunch outside")
    async let again: Void = rename.save()
    let next = await sentCall(farEnd)
    #expect(params(next)["before"] == .string("Lunch"))
    #expect(params(next)["title"] == .string("Lunch outside"))
    await farEnd.write(resultLine(callNumber(next), ArtifactRenameReturns(atPos: 7)))
    await again
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFieldOpenedAnewIsNotClosedByTheOneBefore() async {
    let rig = ActRig(capabilities: ["link", "artifacts"])
    let farEnd = await rig.link.connect()
    let rename = opened(on: rig, typing: "Lunch")
    async let saved: Void = rename.save()
    await farEnd.write(
        resultLine(callNumber(await sentCall(farEnd)), ArtifactRenameReturns(atPos: 6)))
    await saved
    await rename.came(to: .done) {
        rename.cancel()
        rename.begin(from: "Lunch")
        return "Lunch"
    }
    #expect(rename.typed == "Lunch")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTitleWithNoAnswerGivesWayToAnother() async {
    let rig = ActRig(capabilities: ["link", "artifacts"])
    let lost = await rig.link.connect()
    let rename = opened(on: rig, typing: "Lunch plan")
    async let saved: Void = rename.save()
    _ = await sentCall(lost)
    await lost.close()
    await saved
    #expect(rename.act?.state == .notConfirmed)
    rename.typed = "Dinner plan"
    let farEnd = await rig.link.connect()
    async let again: Void = rename.save()
    let line = await sentCall(farEnd)
    #expect(params(line)["title"] == .string("Dinner plan"))
    await farEnd.write(resultLine(callNumber(line), ArtifactRenameReturns(atPos: 7)))
    await again
}

@MainActor @Test(.timeLimit(.minutes(1))) func theSameTitleOrNoneSendsNothingAndCloses() async {
    let rig = ActRig(capabilities: ["link", "artifacts"])
    let farEnd = await rig.link.connect()
    for title in ["Picnic plan ", "  "] {
        let rename = opened(on: rig, typing: title)
        await rename.save()
        #expect(rename.typed == nil)
    }
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test func escapeKeepsTheTitleAndTheReaderCannotRename() {
    let rename = opened(on: ActRig(), typing: "Lunch plan")
    rename.cancel()
    #expect(rename.typed == nil)
    let reader = ArtifactRename(plan, acts: nil)
    reader.begin(from: "Picnic plan")
    #expect(reader.typed == nil)
}
