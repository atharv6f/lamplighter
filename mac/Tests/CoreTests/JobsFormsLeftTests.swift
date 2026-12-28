// A job's form after its page was left: it stays in the jobs while its check
// is being drafted and after the drafting failed, opens with what the owner
// typed, and is gone once its draft is ready, or cancelled. A new job that was
// not sent is there again for the next "New job".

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
    flow.values.isChecked = true
    async let pressed: Void = flow.draftItsCheck(sendOut: false)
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

/// A new job's form with a name typed in it.
@MainActor private func typed(_ rig: ActRig) -> JobsFormFlow {
    let flow = JobsFormFlow(
        store: rig.link.store, acts: rig.runner, navigation: Navigation(top: .jobs))
    flow.values.name = "Garden water"
    return flow
}

@MainActor @Test func aNewJobLeftBeforeItWasSentIsThereForTheNextNewJob() {
    let flow = typed(ActRig(capabilities: ["link", "jobs", "job_edit"]))
    let left = JobsFormsLeft()
    #expect(left.unsentNewJob == nil)
    left.pageLeft(flow)
    #expect(left.unsentNewJob === flow)
    // Nothing of it is saved anywhere, so the jobs list no row for it.
    #expect(left.rows.isEmpty)
}

@MainActor @Test func aFormWithNothingInItIsNotKept() {
    let flow = typed(ActRig(capabilities: ["link", "jobs", "job_edit"]))
    flow.values.name = ""
    let left = JobsFormsLeft()
    left.pageLeft(flow)
    #expect(left.unsentNewJob == nil)
}

@MainActor @Test func cancelDropsWhatWasTypedInANewJob() async {
    let flow = typed(ActRig(capabilities: ["link", "jobs", "job_edit"]))
    let left = JobsFormsLeft()
    left.pageLeft(flow)
    await flow.cancel()
    #expect(left.unsentNewJob == nil)
    left.pageLeft(flow)
    #expect(left.unsentNewJob == nil)
}

/// The form of a change to a job, with other words typed in it.
@MainActor private func changed(_ rig: ActRig, _ job: Job) -> JobsFormFlow {
    let flow = JobsFormFlow(
        store: rig.link.store, acts: rig.runner, navigation: Navigation(top: .jobs))
    flow.startEditing(job)
    flow.values.brief = "Other made-up words."
    return flow
}

@MainActor @Test func aChangeLeftBeforeItWasSentIsThereForTheNextEdit() {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let job = JobsMadeUp.job("tidy-downloads")
    let flow = changed(rig, job)
    let left = JobsFormsLeft()
    left.pageLeft(flow)
    #expect(left.form(changing: job.id) === flow)
    #expect(left.form(changing: job.id)?.values.brief == "Other made-up words.")
    #expect(left.form(changing: JobId(rawValue: "flat-rota")) == nil)
    // Nothing of it is saved anywhere, so the jobs list no row for it.
    #expect(left.rows.isEmpty)
    // A form set back to what the job has holds no change.
    flow.values.brief = job.brief.text
    left.pageLeft(flow)
    #expect(left.form(changing: job.id) == nil)
}

@MainActor @Test func whatWasTypedAfterBackToTheFormIsKept() {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let job = JobsMadeUp.job("tidy-downloads")
    let flow = JobsFormFlow(store: rig.link.store, acts: rig.runner, navigation: Navigation())
    flow.startEditing(job)
    flow.openWaitingChange(JobsMadeUp.draft("draft_1", job: "tidy-downloads", checkDrafted: true))
    flow.backToTheForm()
    flow.values.brief = "Other made-up words."
    let left = JobsFormsLeft()
    left.pageLeft(flow)
    #expect(left.form(changing: job.id) === flow)
}

@MainActor @Test func cancelDropsWhatWasTypedInAChange() async {
    let job = JobsMadeUp.job("tidy-downloads")
    let flow = changed(ActRig(capabilities: ["link", "jobs", "job_edit"]), job)
    let left = JobsFormsLeft()
    left.pageLeft(flow)
    await flow.cancel()
    #expect(left.form(changing: job.id) == nil)
    #expect(flow.values.brief == job.brief.text)
}

@MainActor @Test func onlyANewJobNoOneElseHoldsIsTheNextNewJob() {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let draft = JobsMadeUp.draft("draft_1", job: "garden-water", checkDrafted: true)
    let new = { JobsFormFlow(store: rig.link.store, acts: rig.runner, navigation: Navigation()) }
    // The chat still asks about the job it proposed.
    let proposal = new()
    proposal.fill(fromProposal: draft)
    // The service lists the draft the owner went back to the form from.
    let wentBack = new()
    wentBack.reopen(draft)
    wentBack.backToTheForm()
    // A change belongs to its job's own page.
    let change = new()
    change.startEditing(JobsMadeUp.job("tidy-downloads"))
    change.values.brief = "Other made-up words."
    let left = JobsFormsLeft()
    for flow in [proposal, wentBack, change] { left.pageLeft(flow) }
    #expect(left.unsentNewJob == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aNewJobThatWasSentIsNoLongerTheNextNewJob() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let flow = await sent(rig, farEnd)
    let left = JobsFormsLeft()
    left.pageLeft(flow)
    #expect(left.unsentNewJob == nil)
    #expect(left.rows.count == 1)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aFormWhoseDraftingFailedCanBeSentAgain() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let flow = await sent(rig, farEnd)
    rig.link.store.operations[work] = operation("failed")
    flow.values.brief = "Other made-up words."
    async let pressed: Void = flow.draftItsCheck(sendOut: false)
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
