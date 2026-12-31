// The round arrow over a sheet or a page: when it is there, what a press
// sends, and what is said after it.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let id = ArtifactId(rawValue: "a-00000000000a")
private let utc = DrawingZone(ownerZone: "UTC", orThisMacs: "UTC")
private let now = Time(text: "2026-12-09T12:00:00Z")!
private let early = Time(text: "2026-12-09T07:00:00Z")!

/// The arrow of an artifact on a link, with a service the test plays.
@MainActor private final class Arrow {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    private(set) var updating: UpdateNow!

    init(lookedAt: Time?, acts: Bool = true) async {
        farEnd = await rig.link.connect()
        updating = UpdateNow(of: id, loader: rig.link.loader, acts: acts ? rig.runner : nil)
        async let read: Void = rig.link.loader.open(Calls.artifactLookUp, updating.read)
        await answer("artifact.look_up") { resultLine($0, answered(lookedAt)) }
        await read
    }

    func answered(_ lookedAt: Time?) -> ArtifactLookUpReturns {
        ArtifactLookUpReturns(lookedAt: lookedAt, atPos: 1)
    }

    /// Answers the next call, which must be of this method about the artifact.
    func answer(_ method: String, _ line: (Int) -> [UInt8]) async {
        let call = await sentCall(farEnd)
        #expect(call["method"] == .string(method))
        #expect(call["params"]?["artifact"] == .string(id.rawValue))
        await farEnd.write(line(callNumber(call)))
    }

    var tip: String? { updating.tip(now: now.date, in: utc)?.text }
}

@MainActor @Test(.timeLimit(.minutes(1))) func theArrowIsThereOnlyForRowsThatWereLookedUp() async {
    #expect(await Arrow(lookedAt: early).tip == "Update now. Last updated 7:00 AM.")
    #expect(await Arrow(lookedAt: nil).tip == nil)
    // The reader of a stopped service takes no act.
    #expect(await Arrow(lookedAt: early, acts: false).tip == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)), arguments: [(true, "Updated"), (false, "Nothing new")])
func aPressLooksItUpAgainAndSaysWhatCame(changed: Bool, says: String) async {
    let arrow = await Arrow(lookedAt: early)
    #expect(arrow.updating.line == nil)
    async let pressed: Void = arrow.updating.press()
    await arrow.answer("artifact.update_now") {
        #expect(arrow.updating.line == "Updating")
        #expect(!arrow.updating.canPress)
        return resultLine(
            $0, ArtifactUpdateNowReturns(version: 4, changed: changed, lookedAt: now, atPos: 2))
    }
    await arrow.answer("artifact.look_up") { resultLine($0, arrow.answered(now)) }
    await pressed
    #expect(arrow.updating.line?.text == says)
    #expect(arrow.updating.canPress)
    #expect(arrow.tip == "Update now. Last updated 12:00 PM.")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusalLeavesItsWordsAndTheArrow() async {
    let arrow = await Arrow(lookedAt: early)
    async let pressed: Void = arrow.updating.press()
    await arrow.answer("artifact.update_now") {
        refusalLine($0, madeUpRefusal("look_up_failed", kind: .conflict))
    }
    await arrow.answer("artifact.look_up") { resultLine($0, arrow.answered(early)) }
    await pressed
    #expect(arrow.updating.line == nil)
    guard case .refused = arrow.updating.control?.state else {
        Issue.record("the refusal is not kept for the panel to say")
        return
    }
    #expect(arrow.updating.canPress)
}

@MainActor @Test func onlyASheetOrAPageHasTheArrow() {
    let types: [ArtifactType] = [.document, .slides, .sheet, .page, .whiteboard]
    #expect(types.filter(UpdateNow.isFor) == [.sheet, .page])
}
