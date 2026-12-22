// Changing a job: the form starts from the job, every field filled in; a
// change carries the mark of the job as the page drew it, so only a draft of
// that job is saved; a job that changes in the service while the owner edits
// it fills the form in again and throws the old draft away; removing a job
// goes back to the jobs.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private func work(_ result: JobDraft? = nil) -> LinkOperation {
    let fields: [String: Json] = [
        "id": .string("op_edit"), "started_by": .string("job.draft"),
        "state": .string(result == nil ? "running" : "done"),
        "started_at": .string("2026-12-09T14:00:00Z"),
        "result": result.map {
            try! JSONDecoder().decode(Json.self, from: JSONEncoder().encode($0))
        } ?? .null,
    ]
    let data = try! JSONEncoder().encode(Json.object(fields))
    return try! JSONDecoder().decode(LinkOperation.self, from: data)
}

private let watch = JobsMadeUp.job(
    "release-watch",
    [
        "job_hash": .string("hash-first"), "every_minutes": .int(120), "times": .null,
        "first_look": .object([
            "script": .null, "addresses": .array([.string("https://example.com/releases")]),
        ]),
        "connector_tools": .array([.string("made-up.read")]), "wait_hours": .int(6),
    ])

private let changed = JobsMadeUp.job(
    "release-watch",
    [
        "job_hash": .string("hash-second"), "every_minutes": .int(60), "times": .null,
        "brief": jobsMarked("Look at the made-up release page each hour."),
    ])

/// A form editing the job, its change drafted against the mark given.
@MainActor private func drafted(
    _ rig: ActRig, _ farEnd: PipeFarEnd, replacing mark: String
) async -> JobsFormFlow {
    let flow = JobsFormFlow(
        store: rig.link.store, acts: rig.runner, navigation: Navigation(top: .jobEdit(watch.id)))
    flow.startEditing(watch)
    flow.values.schedule = .every(minutes: 240)
    async let sent: Void = flow.draftItsCheck()
    let line = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(line), JobDraftReturns(operation: work(), atPos: 2)))
    await sent
    let draft = JobsMadeUp.draft(
        "draft_edit", job: "release-watch", checkDrafted: true, replaces: mark)
    rig.link.store.operations[OperationId(rawValue: "op_edit")] = work(draft)
    #expect(flow.stage == .review(draft))
    return flow
}

@Test func aChangeSendsBackEveryFieldThePageDoesNotShow() throws {
    var values = try #require(JobsFormValues(watch))
    values.job = watch.id
    let form = values.form
    #expect(form.id == watch.id)
    #expect(form.name == nil)
    #expect(form.everyMinutes == 120)
    #expect(form.firstLookAddresses == ["https://example.com/releases"])
    #expect(form.connectorTools == ["made-up.read"])
    #expect(form.waitHours == 6)
    #expect(form.telling == watch.telling)
    #expect(form.limits == watch.limits)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func anEditCarriesTheMarkOfTheJobAsShownAndAChangedJobDrawsTheNewOne() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let flow = await drafted(rig, farEnd, replacing: "hash-first")
    #expect(flow.values.job == watch.id)
    async let pressed: Void = flow.setUp()
    let save = await sentCall(farEnd)
    #expect(save["method"] == .string("job.save"))
    #expect(params(save)["draft_hash"] == .string("made-up-draft-hash"))
    await farEnd.write(
        refusalLine(
            callNumber(save),
            madeUpRefusal(
                "confirmation_needed", kind: .needsUser, challenge: madeUpChallenge(.strong))))
    await pressed
    #expect(flow.saving?.card != nil)

    async let read: Void = flow.jobRead(changed)
    let discard = await sentCall(farEnd)
    #expect(discard["method"] == .string("job.discard_draft"))
    #expect(params(discard)["draft"] == .string("draft_edit"))
    await farEnd.write(resultLine(callNumber(discard), JobDiscardDraftReturns(atPos: 3)))
    await read
    #expect(flow.saving?.card == nil)
    #expect(flow.stage == .filling)
    #expect(flow.changedWhileEditing)
    #expect(flow.editing == changed)
    #expect(flow.values.brief == "Look at the made-up release page each hour.")
    #expect(flow.values.schedule == .every(minutes: 60))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aDraftOfAnotherMarkIsNeverSaved() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let flow = await drafted(rig, farEnd, replacing: "hash-older")
    await flow.setUp()
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    #expect(flow.saving?.state == .ready)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func theSameJobReadAgainKeepsWhatWasTyped() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    _ = await rig.link.connect()
    let flow = JobsFormFlow(
        store: rig.link.store, acts: rig.runner, navigation: Navigation(top: .jobEdit(watch.id)))
    await flow.jobRead(watch)
    #expect(flow.values.schedule == .every(minutes: 120))
    flow.values.brief = "Typed by the owner."
    await flow.jobRead(watch)
    #expect(flow.values.brief == "Typed by the owner.")
    #expect(!flow.changedWhileEditing)
    #expect(!flow.cannotEdit)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func removingAJobGoesBackToTheJobsOnceItIsDone() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let navigation = Navigation(top: .jobs)
    navigation.open(.job(watch.id))
    navigation.open(.jobEdit(watch.id))
    let removal = JobRemoval(job: watch.id, acts: rig.runner, navigation: navigation)
    async let removed: Void = removal.remove()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.remove"))
    #expect(params(line)["job"] == .string("release-watch"))
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("job_running", kind: .conflict)))
    await removed
    #expect(navigation.current == .jobEdit(watch.id))
    async let again: Void = removal.remove()
    let second = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(second), JobRemoveReturns(atPos: 4)))
    await again
    #expect(navigation.current == .jobs)
}
