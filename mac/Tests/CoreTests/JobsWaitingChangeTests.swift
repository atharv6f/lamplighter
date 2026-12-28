// A change to a job is never lost without a word: one that keeps the job's
// check goes from "Save" to the confirmation, one left earlier waits on the
// job and is saved from there, and one that can't be saved any more says so.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let mail = JobsMadeUp.job("mail-sort", ["job_hash": .string("hash-first")])
private let mailSearch = "made-up__search"

/// A change that gives the job an account's tool and leaves its words alone.
private func change(_ id: String = "drf_change", replacing hash: String = "hash-first") -> JobDraft
{
    JobsMadeUp.draft(
        id, job: "mail-sort", checkDrafted: false,
        jobFields: ["connector_tools": .array([.string(mailSearch)])], replaces: hash,
        changed: ["connector_tools"])
}

private func jobs(_ drafts: [JobDraft]) -> ReadState<JobListReturns> {
    .loaded(
        JobListReturns(
            jobs: [mail], drafts: drafts, rev: Rev(rawValue: "made-up"), atPos: 1))
}

private func done(_ draft: JobDraft) throws -> LinkOperation {
    let result = try JSONDecoder().decode(Json.self, from: JSONEncoder().encode(draft))
    let fields: [String: Json] = [
        "id": .string("op_change"), "started_by": .string("job.draft"),
        "state": .string("done"), "started_at": .string("2026-12-09T14:00:00Z"),
        "result": result,
    ]
    return try JSONDecoder().decode(
        LinkOperation.self, from: JSONEncoder().encode(Json.object(fields)))
}

@MainActor private func editing(_ rig: ActRig) -> JobsFormFlow {
    let flow = JobsFormFlow(
        store: rig.link.store, acts: rig.runner, navigation: Navigation(top: .jobEdit(mail.id)))
    flow.startEditing(mail)
    return flow
}

@Test func onlyAChangeThatLeavesTheCheckAloneKeepsIt() {
    #expect(change().keepsItsCheck)
    let newJob = JobsMadeUp.draft("drf_1", job: "mail-sort", checkDrafted: false)
    #expect(!newJob.keepsItsCheck)
    let drafted = JobsMadeUp.draft(
        "drf_1", job: "mail-sort", checkDrafted: true, replaces: "hash-first",
        changed: ["brief", "check"])
    #expect(!drafted.keepsItsCheck)
    // Its own check is gone, so there is nothing to read and nothing kept.
    let lost = JobsMadeUp.draft(
        "drf_1", job: "mail-sort", checkDrafted: false, replaces: "hash-first",
        changed: ["brief", "check"])
    #expect(!lost.keepsItsCheck)
    #expect(jobsCardCheck(change()) == "Stays the same")
}

@Test func aJobHasNoCheckOfItsOwnWhenNoneWasFairOrItsRepositoryJudgesIt() {
    let drafted = { (fields: [String: Json], checkDrafted: Bool) in
        JobsMadeUp.draft(
            "drf_1", job: "mail-sort", checkDrafted: checkDrafted, jobFields: fields)
    }
    let none = drafted(["check": .string("claims")], false)
    #expect(none.hasNoCheckOfItsOwn)
    #expect(jobsCardCheck(none) == "None")
    let coding = drafted(
        ["check": .string("tests:made-up"), "repo": .string("made-up/repo")], false)
    #expect(coding.hasNoCheckOfItsOwn)
    #expect(jobsCardCheck(coding) == "Its repository's tests")
    // It names a check that is not there, so it has one that is missing.
    #expect(!drafted([:], false).hasNoCheckOfItsOwn)
    #expect(!drafted(["check": .string("claims")], true).hasNoCheckOfItsOwn)
    // A change that keeps the built-in check had none drafted, so none failed.
    let kept = JobsMadeUp.draft(
        "drf_1", job: "mail-sort", checkDrafted: false, jobFields: ["check": .string("claims")],
        replaces: "hash-first", changed: ["connector_tools"])
    #expect(!kept.hasNoCheckOfItsOwn)
    #expect(jobsCardCheck(kept) == "None")
}

@Test func theNewestChangeToTheJobWaitsOnIt() {
    let newJob = JobsMadeUp.draft("drf_new", job: "mail-sort", checkDrafted: true)
    let other = JobsMadeUp.draft(
        "drf_other", job: "flat-rota", checkDrafted: true, replaces: "hash-first")
    let ofAnEarlierJob = change("drf_past", replacing: "hash-older")
    let read = jobs([change("drf_old"), change("drf_newest"), ofAnEarlierJob, newJob, other])
    #expect(jobsChangeWaiting(on: mail.id, in: read)?.draft == "drf_newest")
    #expect(jobsChangeWaiting(on: mail.id, in: jobs([ofAnEarlierJob, newJob, other])) == nil)
    #expect(jobsChangeWaiting(on: mail.id, in: .loading) == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aChangeThatKeepsItsCheckGoesOnToTheConfirmation() async throws {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let flow = editing(rig)
    flow.values.connectorTools = [mailSearch]
    #expect(!flow.needsACheck)
    async let sent: Void = flow.draftItsCheck(sendOut: false)
    let line = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(line), JobDraftReturns(operation: try done(change()), atPos: 2)))
    await sent
    #expect(flow.draftToSaveAtOnce == Hash(rawValue: "made-up-draft-hash"))
    #expect(flow.whySetUpIsOff == nil)
    async let pressed: Void = flow.setUp()
    let save = await sentCall(farEnd)
    #expect(save["method"] == .string("job.save"))
    await farEnd.write(
        refusalLine(
            callNumber(save),
            madeUpRefusal(
                "confirmation_needed", kind: .needsUser, challenge: madeUpChallenge(.strong))))
    await pressed
    #expect(flow.saving?.card != nil)
}

/// What the form asks of the job's check: true for a new one, false for none,
/// nil to leave it.
@MainActor private func asksForACheck(_ flow: JobsFormFlow, _ farEnd: PipeFarEnd)
    async -> Json?
{
    async let sent: Void = flow.draftItsCheck(sendOut: false)
    let line = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(line), madeUpRefusal("bad_job", kind: .needsUser)))
    await sent
    guard case .object(let params) = line["params"], case .object(let form) = params["form"]
    else { return nil }
    return form["draft_check"]
}

@MainActor @Test(.timeLimit(.minutes(1)))
func theSwitchTakesAJobsCheckOffOrAddsOne() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let checked = editing(rig)
    #expect(checked.values.isChecked)
    let kept = await asksForACheck(checked, farEnd)
    #expect(kept == nil || kept == .null)
    checked.values.isChecked = false
    checked.values.brief = "Sort the made-up mail."
    #expect(!checked.needsACheck)
    #expect(await asksForACheck(checked, farEnd) == .bool(false))

    let unchecked = JobsFormFlow(
        store: rig.link.store, acts: rig.runner, navigation: Navigation(top: .jobs))
    unchecked.startEditing(JobsMadeUp.job("mail-sort", ["check": .string("claims")]))
    #expect(!unchecked.values.isChecked)
    unchecked.values.isChecked = true
    #expect(unchecked.needsACheck)
    #expect(await asksForACheck(unchecked, farEnd) == .bool(true))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aJobThatWantsACheckAndGetsNoneIsNotSavedWithoutAWord() async throws {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let flow = JobsFormFlow(
        store: rig.link.store, acts: rig.runner, navigation: Navigation(top: .jobs))
    flow.startEditing(JobsMadeUp.job("mail-sort", ["check": .string("claims")]))
    flow.values.isChecked = true
    flow.values.brief = "Sort the made-up mail."
    // The job had none before either, so its check is not among what changed.
    let none = JobsMadeUp.draft(
        "drf_none", job: "mail-sort", checkDrafted: false, jobFields: ["check": .string("claims")],
        replaces: "hash-first", changed: ["brief"])
    async let sent: Void = flow.draftItsCheck(sendOut: false)
    let line = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(line), JobDraftReturns(operation: try done(none), atPos: 2)))
    await sent
    #expect(flow.reviewHasNoCheck == JobsWords.noFairCheck)
    #expect(flow.draftToSaveAtOnce == nil)
}

@MainActor @Test func newWordsNeedANewCheckAndNothingElseDoes() {
    let flow = editing(ActRig(capabilities: ["link", "jobs", "job_edit"]))
    #expect(!flow.needsACheck)
    flow.values.schedule = .every(minutes: 60)
    flow.values.connectorTools = ["made-up__look"]
    #expect(!flow.needsACheck)
    // The service leaves out the spaces around the words.
    flow.values.brief += " \n"
    #expect(!flow.needsACheck)
    flow.values.brief = "Sort the made-up mail."
    #expect(flow.needsACheck)
    // One it has not is drafted only when it is wanted.
    let newJob = JobsFormFlow(store: Store(), acts: nil, navigation: Navigation(top: .jobs))
    #expect(!newJob.needsACheck)
    newJob.values.isChecked = true
    #expect(newJob.needsACheck)
    newJob.values.repo = "made-up/repo"
    #expect(!newJob.needsACheck)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aNewCheckIsDraftedForTheJobAsItIsAndShownOnItsForm() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let navigation = Navigation(top: .jobCheck(mail.id))
    let flow = JobsFormFlow(store: rig.link.store, acts: rig.runner, navigation: navigation)
    let forms = JobsFormsLeft()
    async let pressed: Void = flow.draftANewCheck(for: mail, keptIn: forms)
    let line = await sentCall(farEnd)
    guard case .object(let params) = line["params"], case .object(let form) = params["form"]
    else {
        Issue.record("job.draft was sent with no form")
        return
    }
    #expect(form["id"] == .string("mail-sort"))
    #expect(form["brief"] == .string(mail.brief.text))
    #expect(form["draft_check"] == .bool(true))
    let running = try! JSONDecoder().decode(
        LinkOperation.self,
        from: Data(
            #"{"id": "op_new", "started_by": "job.draft", "state": "running", "started_at": "2026-12-09T14:00:00Z"}"#
                .utf8))
    await farEnd.write(
        resultLine(callNumber(line), JobDraftReturns(operation: running, atPos: 2)))
    await pressed
    #expect(navigation.current == .jobEdit(mail.id))
    // The form's page goes on with this flow, which says what it waits for.
    #expect(forms.form(changing: mail.id) === flow)
    #expect(flow.needsACheck && !flow.newWords)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aNewCheckTheServiceRefusesStaysOnThePageOfThePress() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let navigation = Navigation(top: .jobCheck(mail.id))
    let flow = JobsFormFlow(store: rig.link.store, acts: rig.runner, navigation: navigation)
    async let pressed: Void = flow.draftANewCheck(for: mail, keptIn: JobsFormsLeft())
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("cap_reached", kind: .needsUser)))
    await pressed
    #expect(navigation.current == .jobCheck(mail.id))
}

@MainActor @Test func aNewCheckLeftEarlierIsStillOneWhenDraftedAgain() {
    let flow = editing(ActRig(capabilities: ["link", "jobs", "job_edit"]))
    let newCheck = JobsMadeUp.draft(
        "drf_check", job: "mail-sort", checkDrafted: true, replaces: "hash-first",
        changed: ["check"])
    flow.openWaitingChange(newCheck)
    #expect(flow.values.isChecked && flow.values.newCheck)
    let plain = editing(ActRig(capabilities: ["link", "jobs", "job_edit"]))
    plain.openWaitingChange(change())
    #expect(plain.values.isChecked && !plain.values.newCheck)
    // One that takes the check off is no new check, also once it is wanted again.
    let off = editing(ActRig(capabilities: ["link", "jobs", "job_edit"]))
    off.openWaitingChange(
        JobsMadeUp.draft(
            "drf_off", job: "mail-sort", checkDrafted: false,
            jobFields: ["check": .string("claims")], replaces: "hash-first", changed: ["check"]))
    #expect(!off.values.isChecked && !off.values.newCheck)
}

@MainActor @Test func aChangeLeftEarlierOpensOnTheJobAndWaitsForAPress() {
    let flow = editing(ActRig(capabilities: ["link", "jobs", "job_edit"]))
    flow.openWaitingChange(change())
    #expect(flow.stage == .review(change()))
    #expect(flow.values.connectorTools == [mailSearch])
    #expect(flow.values.job == mail.id)
    #expect(flow.whySetUpIsOff == nil)
    // Nobody pressed "Save" on this page.
    #expect(flow.draftToSaveAtOnce == nil)
}

@MainActor @Test func aFormTheOwnerChangedIsNotReplacedByAChangeLeftEarlier() {
    let flow = editing(ActRig(capabilities: ["link", "jobs", "job_edit"]))
    flow.values.brief = "Typed by the owner."
    flow.openWaitingChange(change())
    #expect(flow.stage == .filling)
    #expect(flow.values.brief == "Typed by the owner.")
}

@MainActor @Test func aChangeOfTheJobAsItWasSaysWhyItCannotBeSaved() {
    let flow = editing(ActRig(capabilities: ["link", "jobs", "job_edit"]))
    flow.openWaitingChange(change(replacing: "hash-older"))
    #expect(flow.whySetUpIsOff == JobsWords.jobChangedSince)
}
