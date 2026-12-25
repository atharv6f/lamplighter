// A job's page: off is a press, on carries the mark of the job as the page
// drew it, and "Run now" runs it once.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let job = JobId(rawValue: "release-watch")

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1))) func turningAJobOnCarriesTheMarkOfTheJobAsShown() async {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let controls = JobControls(job: job, acts: rig.runner)
    async let turned: Void = controls.turn(
        on: true, shown: Hash(rawValue: "hash-as-shown"), shownNow: { nil })
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.resume"))
    #expect(params(line)["job"] == .string("release-watch"))
    #expect(params(line)["job_hash"] == .string("hash-as-shown"))
    await farEnd.write(resultLine(callNumber(line), JobResumeReturns(atPos: 2)))
    await turned
    #expect(controls.resuming?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func turningAJobOffIsAPause() async {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let controls = JobControls(job: job, acts: rig.runner)
    async let turned: Void = controls.turn(
        on: false, shown: Hash(rawValue: "hash-as-shown"), shownNow: { nil })
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.pause"))
    #expect(params(line)["job_hash"] == nil)
    await farEnd.write(resultLine(callNumber(line), JobPauseReturns(atPos: 2)))
    await turned
}

@MainActor @Test(.timeLimit(.minutes(1))) func runNowRunsTheJobOnce() async {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let controls = JobControls(job: job, acts: rig.runner)
    async let ran: Void = controls.runNow()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.run_now"))
    #expect(params(line)["job"] == .string("release-watch"))
    let occurrence = JobsMadeUp.occurrence(
        "release-watch", due: "2026-12-09T14:20:00Z", state: "running")
    await farEnd.write(
        resultLine(callNumber(line), JobRunNowReturns(occurrence: occurrence, atPos: 2)))
    await ran
    #expect(controls.runningNow?.result?.occurrence == occurrence)

    // Starting, until its run is seen at work or its time says how it went.
    let ended = JobsMadeUp.occurrence("release-watch", due: "2026-12-09T14:20:00Z", state: "ok")
    let before = JobsMadeUp.occurrence("release-watch", due: "2026-12-09T09:00:00Z", state: "ok")
    #expect(controls.isStarting(.loading))
    #expect(controls.isStarting(jobTimes([before])))
    #expect(controls.isStarting(jobTimes([occurrence, before])))
    #expect(!controls.isStarting(jobTimes([ended, before])))
    controls.runIsAtWork()
    #expect(!controls.isStarting(jobTimes([occurrence, before])))
}

@MainActor @Test func aJobNobodyAskedToRunIsNotStarting() {
    let controls = JobControls(job: job, acts: ActRig(capabilities: ["link", "jobs"]).runner)
    #expect(!controls.isStarting(.loading))
}

private func jobTimes(_ times: [Occurrence]) -> ReadState<PagedList<JobRunsReturns>> {
    .loaded(PagedList(pages: [JobsMadeUp.page(times)], more: .end))
}
