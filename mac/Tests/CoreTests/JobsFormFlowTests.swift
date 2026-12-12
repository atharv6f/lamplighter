// A new job from a form: the drafting is long work the page waits on, the
// review draws its card from the draft and then from the challenge, "Back to
// the form" throws the draft away and keeps what the owner typed, and
// "Cancel" throws it away and goes back to the jobs.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London")

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private func work(_ state: String, result: JobDraft? = nil) -> LinkOperation {
    let fields: [String: Json] = [
        "id": .string("op_draft"), "started_by": .string("job.draft"), "state": .string(state),
        "started_at": .string("2026-12-09T14:00:00Z"),
        "result": result.map {
            try! JSONDecoder().decode(Json.self, from: JSONEncoder().encode($0))
        }
            ?? .null,
    ]
    let data = try! JSONEncoder().encode(Json.object(fields))
    return try! JSONDecoder().decode(LinkOperation.self, from: data)
}

private let drafted = JobsMadeUp.draft(
    "draft_1", job: "garden-water", checkDrafted: true,
    planted: [(wrong: true, caught: true), (wrong: false, caught: true)])

/// A flow whose form was sent and whose drafting is done, so it shows the
/// review.
@MainActor private func reviewing(_ rig: ActRig, _ farEnd: PipeFarEnd) async -> (
    JobsFormFlow, Navigation
) {
    let navigation = Navigation(top: .jobForm(draft: nil))
    let flow = JobsFormFlow(store: rig.link.store, acts: rig.runner, navigation: navigation)
    flow.values.brief = "Made-up words of a job."
    flow.values.schedule = .atTimes(["18:00"], days: [.sun])
    async let sent: Void = flow.draftItsCheck()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.draft"))
    await farEnd.write(
        resultLine(callNumber(line), JobDraftReturns(operation: work("running"), atPos: 2)))
    await sent
    #expect(flow.stage == .drafting(work("running")))
    rig.link.store.operations[OperationId(rawValue: "op_draft")] = work("done", result: drafted)
    #expect(flow.stage == .review(drafted))
    return (flow, navigation)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func theReviewDrawsTheDraftBeforeThePressAndTheChallengeAfterIt() async throws {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let (flow, _) = await reviewing(rig, farEnd)
    guard case .drafted(let lines) = flow.reviewCard(zone: london) else {
        Issue.record("The card is not the draft's")
        return
    }
    #expect(lines == jobsCardLines(drafted, zone: london))
    async let pressed: Void = flow.setUp()
    let save = await sentCall(farEnd)
    #expect(save["method"] == .string("job.save"))
    #expect(params(save)["draft"] == .string("draft_1"))
    #expect(params(save)["draft_hash"] == .string("made-up-draft-hash"))
    let challenge = madeUpChallenge(.strong)
    await farEnd.write(
        refusalLine(
            callNumber(save),
            madeUpRefusal("confirmation_needed", kind: .needsUser, challenge: challenge)))
    await pressed
    guard case .challenged(let card) = flow.reviewCard(zone: london) else {
        Issue.record("The card is not the challenge's")
        return
    }
    #expect(card.challenge == challenge)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func backToTheFormThrowsTheDraftAwayAndKeepsWhatWasTyped() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let (flow, navigation) = await reviewing(rig, farEnd)
    let typed = flow.values
    async let back: Void = flow.backToTheForm()
    let discard = await sentCall(farEnd)
    #expect(discard["method"] == .string("job.discard_draft"))
    #expect(params(discard)["draft"] == .string("draft_1"))
    await farEnd.write(resultLine(callNumber(discard), JobDiscardDraftReturns(atPos: 3)))
    await back
    #expect(flow.stage == .filling)
    #expect(flow.values == typed)
    #expect(navigation.current == .jobForm(draft: nil))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func cancelThrowsTheDraftAwayAndGoesBackToTheJobs() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let (flow, navigation) = await reviewing(rig, farEnd)
    async let cancelled: Void = flow.cancel()
    let discard = await sentCall(farEnd)
    #expect(discard["method"] == .string("job.discard_draft"))
    await farEnd.write(resultLine(callNumber(discard), JobDiscardDraftReturns(atPos: 3)))
    await cancelled
    #expect(navigation.current == .jobs)
}

@MainActor @Test func aFormWithNoBriefDraftsNothing() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let flow = JobsFormFlow(store: rig.link.store, acts: rig.runner, navigation: Navigation())
    flow.values.brief = "  \n"
    await flow.draftItsCheck()
    #expect(flow.stage == .filling)
    #expect(flow.drafting?.state == .ready)
}

@Test func theFormSendsOnlyTheScheduleItHas() {
    var values = JobsFormValues()
    values.brief = "Made-up words of a job."
    values.schedule = .every(minutes: 120)
    let form = values.form
    #expect(form.everyMinutes == 120 && form.times == nil && form.days == nil && form.once == nil)
    #expect(form.mode == .ask && form.catchUpHours == nil && form.limits == nil)
}
