// A job's form after its page was left: it stays in the jobs while its check
// is being drafted and after the drafting failed, opens with what the owner
// typed, and is gone once its draft is ready, or cancelled.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let work = OperationId(rawValue: "op_draft")

private func operation(_ state: String) -> LinkOperation {
    var fields: [String: Json] = [
        "id": .string("op_draft"), "started_by": .string("job.draft"), "state": .string(state),
        "started_at": .string("2026-12-09T14:00:00Z"), "result": .null,
    ]
    if state == "failed" {
        fields["failure"] = .object([
            "kind": .string("invalid_input"), "effect": .string("none"),
            "reason": .string("bad_request"),
            "message": .object([
                "source": .string("service"), "text": .string("Made-up reason."),
                "cut": .bool(false), "unseen": .array([]),
            ]),
        ])
    }
    if state == "done" {
        let draft = JobsMadeUp.draft("draft_1", job: "garden-water", checkDrafted: true)
        fields["result"] = try! JSONDecoder().decode(Json.self, from: JSONEncoder().encode(draft))
    }
    let data = try! JSONEncoder().encode(Json.object(fields))
    return try! JSONDecoder().decode(LinkOperation.self, from: data)
}

/// A form that was sent, whose check is being drafted.
@MainActor private func sent(
    _ rig: ActRig, _ farEnd: PipeFarEnd, changing job: Job? = nil
) async -> JobsFormFlow {
    let flow = JobsFormFlow(
        store: rig.link.store, acts: rig.runner, navigation: Navigation(top: .jobs))
    if let job { flow.startEditing(job) }
    flow.values.name = "Garden water"
    flow.values.brief = "Made-up words of a job."
    async let pressed: Void = flow.draftItsCheck()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.draft"))
    await farEnd.write(
        resultLine(callNumber(line), JobDraftReturns(operation: operation("running"), atPos: 2)))
    await pressed
    return flow
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aFormLeftWhileItsCheckIsDraftedStaysInTheJobs() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let flow = await sent(rig, farEnd)
    let left = JobsFormsLeft()
    left.pageLeft(flow)
    #expect(
        left.rows == [
            JobsDraftRow(
                draft: "op_draft", opens: .jobForm(draft: "op_draft"),
                name: RecordText("Garden water"), words: "Not saved: its check is being drafted",
                isHeld: false)
        ])
    #expect(left.form(drafting: "op_draft") === flow)
    #expect(left.form(drafting: nil) == nil)
    // Left a second time, it is still one row.
    left.pageLeft(flow)
    #expect(left.rows.count == 1)

    rig.link.store.operations[work] = operation("failed")
    #expect(left.rows.map(\.words) == ["Not saved: its check couldn't be drafted"])
    #expect(left.form(drafting: "op_draft")?.values.brief == "Made-up words of a job.")

    // A draft that is ready is in the service's own list.
    rig.link.store.operations[work] = operation("done")
    #expect(left.rows.isEmpty)
    #expect(left.form(drafting: "op_draft") == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aChangeLeftWhileItsCheckIsDraftedOpensOnTheJobsOwnPage() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let job = JobsMadeUp.job("tidy-downloads")
    let flow = await sent(rig, farEnd, changing: job)
    let left = JobsFormsLeft()
    left.pageLeft(flow)
    #expect(left.rows.map(\.opens) == [.jobEdit(job.id)])
    #expect(left.rows.map(\.name) == [jobsName(job.id)])
    #expect(left.form(changing: job.id) === flow)
    #expect(left.form(changing: JobId(rawValue: "flat-rota")) == nil)
}

@MainActor @Test func aFormThatWasNeverSentIsNotKept() {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let flow = JobsFormFlow(
        store: rig.link.store, acts: rig.runner, navigation: Navigation(top: .jobs))
    flow.values.name = "Garden water"
    let left = JobsFormsLeft()
    left.pageLeft(flow)
    #expect(left.rows.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aFormWhoseDraftingFailedCanBeSentAgain() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let flow = await sent(rig, farEnd)
    rig.link.store.operations[work] = operation("failed")
    flow.values.brief = "Other made-up words."
    async let pressed: Void = flow.draftItsCheck()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.draft"))
    rig.link.store.operations[work] = nil
    await farEnd.write(
        resultLine(callNumber(line), JobDraftReturns(operation: operation("running"), atPos: 3)))
    await pressed
    #expect(flow.stage == .drafting(operation("running")))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func cancelStopsTheDraftingAndKeepsNoForm() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let flow = await sent(rig, farEnd)
    async let pressed: Void = flow.cancel()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("operation.cancel"))
    await farEnd.write(resultLine(callNumber(line), OperationCancelReturns(atPos: 3)))
    await pressed
    let left = JobsFormsLeft()
    left.pageLeft(flow)
    #expect(left.rows.isEmpty)
}
