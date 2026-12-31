// A job that says it is finished: what its line and its card say, and what each
// answer sends.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let job = JobId(rawValue: "release-watch")

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test func aJobThatSaysItIsFinishedNeedsTheOwnerInACardOfItsOwn() {
    let store = Store()
    let entry = JobsMadeUp.attention("a1", kind: "job_over", job: "release-watch")
    #expect(needsYouText(entry, in: store) == .words("Says it's finished"))
    #expect(needsYouCard(entry, store: store) == nil)
    #expect(
        jobsLineText(JobOverWords.because("the parcel has arrived"))
            == "You said what ends it: “the parcel has arrived”.")
}

@MainActor @Test(.timeLimit(.minutes(1))) func endItEndsTheJob() async {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let acts = JobOverActs(job: job, acts: rig.runner)
    async let ended: Void = acts.end()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.end"))
    #expect(params(line)["job"] == .string("release-watch"))
    await farEnd.write(resultLine(callNumber(line), JobEndReturns(atPos: 2)))
    await ended
    #expect(acts.ending?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func keepItGoingNamesTheWordsTheCardShowed() async {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let acts = JobOverActs(job: job, acts: rig.runner)
    async let kept: Void = acts.keepGoing(past: "the parcel has arrived")
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.keep_on"))
    #expect(params(line)["job"] == .string("release-watch"))
    #expect(params(line)["words"] == .string("the parcel has arrived"))
    await farEnd.write(resultLine(callNumber(line), JobKeepOnReturns(atPos: 2)))
    await kept
    #expect(acts.keeping?.state == .done)
}
