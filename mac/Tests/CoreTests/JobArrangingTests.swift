// Changing a job's page: it is drawn at once, sent whole with the mark of the job,
// taken back where the service says no, and undone with one press.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let job = JobId(rawValue: "release-watch")
private let start = jobPageLayout(nil, waitsForYou: false, shown: nil)
private let moved = start.moving(.comingUp, to: JobPartPlace(.left, before: nil))

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private func drawn(_ layout: JobLayout, saved: JobLayout?, _ mark: String) -> JobPageDrawn {
    JobPageDrawn(layout: layout, saved: saved, jobHash: Hash(rawValue: mark))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMoveIsDrawnAtOnceAndSentWholeAndUndone() async {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let arranging = JobArranging(job: job, acts: rig.runner)
    async let changed: Void = arranging.change(
        from: drawn(start, saved: nil, "as-shown"), to: moved,
        saying: JobArrangedWords.moved(JobsLine("Coming up")))
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.arrange"))
    #expect(params(line)["job_hash"] == .string("as-shown"))
    guard case .object(let layout) = params(line)["layout"] else {
        Issue.record("No layout was sent")
        return
    }
    #expect(layout["left"] == .array(moved.left.map { .string($0.rawValue) }))
    #expect(arranging.drawn(over: nil) == moved && !arranging.mayChange)
    await farEnd.write(resultLine(callNumber(line), JobArrangeReturns(atPos: 2)))
    await changed
    #expect(arranging.done.map { jobsLineText($0.said) } == "Coming up moved")
    // The next change carries the mark of the new read, so it waits for it.
    #expect(!arranging.mayChange)
    arranging.jobChanged()
    #expect(arranging.mayChange)

    async let undone: Void = arranging.undo(shown: Hash(rawValue: "after"))
    let back = await sentCall(farEnd)
    #expect(params(back)["job_hash"] == .string("after"))
    // Before the move the page was as every job's starts.
    #expect((params(back)["layout"] ?? .null) == .null)
    await farEnd.write(resultLine(callNumber(back), JobArrangeReturns(atPos: 3)))
    await undone
    #expect(arranging.done == nil && arranging.drawn(over: moved) == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMoveTheServiceRefusedGoesBack() async {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let arranging = JobArranging(job: job, acts: rig.runner)
    async let changed: Void = arranging.change(
        from: drawn(start, saved: nil, "old"), to: moved, saying: JobsLine("Moved"))
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await changed
    #expect(arranging.drawn(over: nil) == nil && arranging.done == nil && arranging.mayChange)
}

@MainActor @Test func aPartLeftWhereItStoodSendsNothing() async {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let arranging = JobArranging(job: job, acts: rig.runner)
    await arranging.change(
        from: drawn(start, saved: nil, "x"), to: start, saying: JobsLine("Moved"))
    #expect(arranging.saving?.state == .ready)
    let reader = JobArranging(job: job, acts: nil)
    #expect(!reader.mayChange)
}
