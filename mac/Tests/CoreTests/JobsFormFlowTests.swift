// A new job from a form: the drafting is long work the page waits on, the
// review draws its card from the draft and then from the challenge, "Back to
// the form" keeps what the owner typed, and the draft until another is being
// drafted, and "Cancel" throws it away and goes back to the jobs.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private func work(_ state: String, result: JobDraft? = nil, id: String = "op_draft")
    -> LinkOperation
{
    let fields: [String: Json] = [
        "id": .string(id), "started_by": .string("job.draft"), "state": .string(state),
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

/// A flow whose form was sent, with a check wanted, and whose drafting is done,
/// so it shows the review.
@MainActor private func reviewing(
    _ rig: ActRig, _ farEnd: PipeFarEnd, of draft: JobDraft = drafted
) async -> (JobsFormFlow, Navigation) {
    let navigation = Navigation(top: .jobForm(draft: nil))
    let flow = JobsFormFlow(store: rig.link.store, acts: rig.runner, navigation: navigation)
    flow.values.name = "Garden water"
    flow.values.brief = "Made-up words of a job."
    flow.values.schedule = .atTimes(["18:00"], days: [.sun])
    flow.values.isChecked = true
    async let sent: Void = flow.draftItsCheck(sendOut: false)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("job.draft"))
    guard case .object(let form) = params(line)["form"] else {
        Issue.record("job.draft was sent with no form")
        return (flow, navigation)
    }
    #expect(form["name"] == .string("Garden water"))
    #expect(form["draft_check"] == .bool(true))
    await farEnd.write(
        resultLine(callNumber(line), JobDraftReturns(operation: work("running"), atPos: 2)))
    await sent
    #expect(flow.stage == .drafting(work("running")))
    rig.link.store.operations[OperationId(rawValue: "op_draft")] = work("done", result: draft)
    #expect(flow.stage == .review(draft))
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

/// The service takes a draft being thrown away.
private func discarded(_ draft: String, _ farEnd: PipeFarEnd) async {
    let discard = await sentCall(farEnd)
    #expect(discard["method"] == .string("job.discard_draft"))
    #expect(params(discard)["draft"] == .string(draft))
    await farEnd.write(resultLine(callNumber(discard), JobDiscardDraftReturns(atPos: 3)))
}

/// The service takes the form sent again, and drafts another check.
private func draftedAgain(_ farEnd: PipeFarEnd) async -> [String: Json] {
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("job.draft"))
    await farEnd.write(
        resultLine(
            callNumber(sent), JobDraftReturns(operation: work("running", id: "op_again"), atPos: 4))
    )
    guard case .object(let form) = params(sent)["form"] else { return [:] }
    return form
}

@MainActor @Test(.timeLimit(.minutes(1)))
func backToTheFormKeepsWhatWasTypedAndTheDraft() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let (flow, navigation) = await reviewing(rig, farEnd)
    let typed = flow.values
    flow.backToTheForm()
    #expect(flow.stage == .filling)
    #expect(flow.values == typed)
    #expect(navigation.current == .jobForm(draft: nil))
    // Nothing was thrown away, so the job is still among those not saved yet.
    // A send of its own would come late, so it is given time to.
    for _ in 0..<100 { await Task.yield() }
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func theDraftGoesOnceAnotherIsBeingDraftedInItsPlace() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let (flow, _) = await reviewing(rig, farEnd)
    flow.backToTheForm()
    flow.values.brief = "Other made-up words."
    async let again: Void = flow.draftItsCheck(sendOut: false)
    let form = await draftedAgain(farEnd)
    #expect(form["brief"] == .string("Other made-up words."))
    await discarded("draft_1", farEnd)
    await again
    #expect(flow.isDrafting)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aFormTheServiceRefusesKeepsTheDraftBeforeIt() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let (flow, _) = await reviewing(rig, farEnd)
    flow.backToTheForm()
    async let again: Void = flow.draftItsCheck(sendOut: false)
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("job.draft"))
    await farEnd.write(
        refusalLine(callNumber(sent), madeUpRefusal("cap_reached", kind: .needsUser)))
    await again
    #expect(flow.stage == .filling)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func cancelOnTheFormThrowsAwayTheDraftItCameBackFrom() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let (flow, navigation) = await reviewing(rig, farEnd)
    flow.backToTheForm()
    async let cancelled: Void = flow.cancel()
    await discarded("draft_1", farEnd)
    await cancelled
    #expect(navigation.current == .jobs)
}

@Test func theCardSaysWhatACheckGotWrongOnItsPlantedAnswers() {
    let planted = { (cases: [(wrong: Bool, caught: Bool)]) in
        JobsMadeUp.draft("draft_1", job: "garden-water", checkDrafted: true, planted: cases)
            .planted
    }
    #expect(jobsCheckGotWrong(planted([(true, true), (false, true)])) == nil)
    #expect(
        jobsCheckGotWrong(planted([(true, true), (false, false), (false, false)]))
            == "The check failed 2 right answers.")
    #expect(
        jobsCheckGotWrong(planted([(true, false), (false, false), (false, true)]))
            == "The check failed 1 right answer and missed 1 wrong answer.")
}

@MainActor @Test(.timeLimit(.minutes(1)))
func draftItAgainSendsTheSameFormAndThrowsTheDraftAway() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let failsRightAnswers = JobsMadeUp.draft(
        "draft_1", job: "garden-water", checkDrafted: true,
        planted: [(wrong: true, caught: true), (wrong: false, caught: false)])
    let (flow, _) = await reviewing(rig, farEnd, of: failsRightAnswers)
    #expect(flow.reviewGotWrong == "The check failed 1 right answer.")
    async let again: Void = flow.draftAgain(sendOut: false)
    let form = await draftedAgain(farEnd)
    #expect(form["name"] == .string("Garden water"))
    #expect(form["brief"] == .string("Made-up words of a job."))
    await discarded("draft_1", farEnd)
    await again
    #expect(flow.isDrafting)
    #expect(flow.reviewGotWrong == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aJobNoFairCheckWasDraftedForSaysSoAndCanBeSetUp() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let none = JobsMadeUp.draft(
        "draft_1", job: "garden-water", checkDrafted: false,
        jobFields: ["check": .string("claims")])
    let (flow, _) = await reviewing(rig, farEnd, of: none)
    #expect(flow.reviewHasNoCheck == JobsWords.noFairCheck)
    // The owner wanted one, so they are told before the job is set up.
    #expect(flow.draftToSaveAtOnce == nil)
    #expect(flow.reviewGotWrong == nil)
    #expect(flow.whySetUpIsOff == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aNewJobWithNoCheckGoesOnToTheConfirmationAtOnce() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let flow = JobsFormFlow(store: rig.link.store, acts: rig.runner, navigation: Navigation())
    flow.values.name = "Garden water"
    flow.values.brief = "Made-up words of a job."
    #expect(!flow.needsACheck)
    async let sent: Void = flow.draftItsCheck(sendOut: false)
    let line = await sentCall(farEnd)
    guard case .object(let form) = params(line)["form"] else {
        Issue.record("job.draft was sent with no form")
        return
    }
    #expect(form["draft_check"] == .bool(false))
    let none = JobsMadeUp.draft(
        "draft_1", job: "garden-water", checkDrafted: false,
        jobFields: ["check": .string("claims")])
    await farEnd.write(
        resultLine(
            callNumber(line), JobDraftReturns(operation: work("done", result: none), atPos: 2)))
    await sent
    #expect(flow.draftToSaveAtOnce == none.draftHash)
    // None was wanted, so none is missed.
    #expect(flow.reviewHasNoCheck == nil)
    #expect(flow.whySetUpIsOff == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aJobItsRepositoryJudgesCanBeSetUpWithNoWordOfACheck() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let coding = JobsMadeUp.draft(
        "draft_1", job: "garden-water", checkDrafted: false,
        jobFields: ["check": .string("tests:made-up"), "repo": .string("made-up/repo")])
    let (flow, _) = await reviewing(rig, farEnd, of: coding)
    #expect(flow.reviewHasNoCheck == nil)
    #expect(flow.whySetUpIsOff == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aDraftWhoseCheckIsMissingCannotBeSetUp() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let lost = JobsMadeUp.draft("draft_1", job: "garden-water", checkDrafted: false)
    let (flow, _) = await reviewing(rig, farEnd, of: lost)
    #expect(flow.reviewHasNoCheck == nil)
    #expect(flow.whySetUpIsOff == JobsWords.noCheckToRead)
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
    await flow.draftItsCheck(sendOut: false)
    #expect(flow.stage == .filling)
    #expect(flow.drafting?.state == .ready)
}

@Test func aTimeNoClockShowsIsRefusedAtTheForm() {
    var values = JobsFormValues()
    values.name = "Inbox digest"
    values.brief = "Made-up words of a job."
    for time in ["00:00", "07:30", "23:59"] {
        values.schedule = .atTimes([time], days: nil)
        #expect(values.timesExist && values.canDraft, "\(time)")
    }
    for time in ["25:99", "24:00", "12:60", "7:30", "07:30:00", "", "ab:cd", "\u{0661}2:00"] {
        values.schedule = .atTimes([time], days: nil)
        #expect(!values.timesExist && !values.canDraft, "\(time)")
    }
    values.schedule = .every(minutes: 120)
    #expect(values.canDraft)
}

@Test func aStartTheFormCantShowIsSaidAndSentAsNoChange() throws {
    let email: Json = .object([
        "kind": .string("email"), "account": .string("gmail"), "senders": .array([]),
    ])
    let half: Json = .object(["kind": .string("every"), "minutes": .int(30)])
    for (starts, said) in [
        ([email], "When new email arrives"),
        ([half, email], "Every 30 minutes. When new email arrives"),
    ] {
        let job = JobsMadeUp.job("post-room", ["times": .null, "starts": .array(starts)])
        var values = try #require(JobsFormValues(job))
        values.job = job.id
        let shown = jobsFormWhen(values.schedule).pieces.map { piece in
            if case .words(let words) = piece { words.text } else { "?" }
        }
        #expect(shown.joined() == said)
        #expect(values.canDraft && values.schedule.timeFields.isEmpty)
        let form = values.form(draftCheck: nil, sendOut: false)
        #expect(form.times == nil && form.days == nil)
        #expect(form.everyMinutes == nil && form.once == nil)
    }
}

@MainActor @Test func aFormWithATimeNoClockShowsDraftsNothing() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let flow = JobsFormFlow(store: rig.link.store, acts: rig.runner, navigation: Navigation())
    flow.values.name = "Inbox digest"
    flow.values.brief = "Made-up words of a job."
    flow.values.schedule = .atTimes(["25:99"], days: nil)
    await flow.draftItsCheck(sendOut: false)
    #expect(flow.drafting?.state == .ready)
    #expect(!flow.isDrafting)
}

@MainActor @Test func draftSaysWhyItIsOff() {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let flow = JobsFormFlow(store: rig.link.store, acts: rig.runner, navigation: Navigation())
    flow.values.brief = "  \n"
    #expect(flow.whyDraftIsOff == JobsWords.nameItFirst)
    flow.values.name = "!!!"
    #expect(flow.whyDraftIsOff == JobsWords.nameItFirst)
    flow.values.name = "Inbox digest"
    #expect(flow.whyDraftIsOff == JobsWords.writeWhatToDoFirst)
    flow.values.brief = "Made-up words of a job."
    flow.values.schedule = .atTimes(["25:99"], days: nil)
    #expect(flow.whyDraftIsOff == JobsWords.aTimeIsNotOnAClock)
    flow.values.schedule = .atTimes(["07:30"], days: nil)
    #expect(flow.whyDraftIsOff == nil)
    // No review yet, so "Set up" is not drawn and has nothing to say.
    #expect(flow.whySetUpIsOff == nil)
    let reader = JobsFormFlow(store: rig.link.store, acts: nil, navigation: Navigation())
    reader.values = flow.values
    #expect(reader.whyDraftIsOff == ActWords.notRunning)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func theFormSaysItIsDraftingFromThePressToTheReview() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let flow = JobsFormFlow(store: rig.link.store, acts: rig.runner, navigation: Navigation())
    flow.values.name = "Inbox digest"
    flow.values.brief = "Made-up words of a job."
    #expect(!flow.isDrafting)
    async let sent: Void = flow.draftItsCheck(sendOut: false)
    let line = await sentCall(farEnd)
    // Sent and not yet answered: the long work has not even started.
    #expect(flow.stage == .filling)
    #expect(flow.isDrafting)
    await farEnd.write(
        resultLine(callNumber(line), JobDraftReturns(operation: work("running"), atPos: 2)))
    await sent
    #expect(flow.isDrafting)
    rig.link.store.operations[OperationId(rawValue: "op_draft")] = work("done", result: drafted)
    #expect(!flow.isDrafting)
}

@Test func aNewJobNeedsANameAnIdCanBeMadeFrom() {
    for name in ["Inbox digest", "x", "7", "INVOICES", "café notes"] {
        #expect(jobsNameMakesAnId(name), "\(name)")
    }
    for name in ["", "   ", "!!!", "é", "日記", "\u{0661}"] {
        #expect(!jobsNameMakesAnId(name), "\(name)")
    }
    var values = JobsFormValues()
    values.brief = "Made-up words of a job."
    #expect(!values.canDraft)
    values.name = "Inbox digest"
    #expect(values.canDraft)
    #expect(values.form(draftCheck: nil, sendOut: false).name == "Inbox digest")
    // A change is sent by its id: it needs no name and sends none.
    values.job = JobId(rawValue: "inbox-digest")
    values.name = ""
    #expect(values.canDraft)
    values.name = "Something else"
    #expect(values.form(draftCheck: nil, sendOut: false).name == nil)
}

@Test func theFormSendsOnlyTheScheduleItHas() {
    var values = JobsFormValues()
    values.brief = "Made-up words of a job."
    values.schedule = .every(minutes: 120)
    let form = values.form(draftCheck: nil, sendOut: false)
    #expect(form.everyMinutes == 120 && form.times == nil && form.days == nil && form.once == nil)
    #expect(form.mode == .ask && form.catchUpHours == 12 && form.limits == nil)
}

@MainActor @Test func aDraftLeftEarlierOpensAtItsReviewWithItsFormBehindIt() {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let flow = JobsFormFlow(
        store: rig.link.store, acts: rig.runner, navigation: Navigation(top: .jobs))
    flow.reopen(drafted)
    #expect(flow.stage == .review(drafted))
    flow.backToTheForm()
    #expect(flow.stage == .filling)
    #expect(flow.values.brief == "Made-up words of a job.")
    #expect(flow.values.schedule == .atTimes(["14:15"], days: nil))
    #expect(flow.values.job == nil)
    // Drafted again, the same name makes the same id.
    #expect(flow.values.name == "garden-water")
    #expect(flow.values.form(draftCheck: nil, sendOut: false).name == "garden-water")
    flow.reopen(drafted)
    #expect(flow.stage == .filling)
}

@MainActor @Test func aChatsProposalFillsANewJobsForm() {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let flow = JobsFormFlow(store: rig.link.store, acts: rig.runner, navigation: Navigation())
    flow.fill(fromProposal: drafted)
    // A form to change and draft, not the proposal's review.
    #expect(flow.stage == .filling)
    #expect(flow.values.job == nil)
    // With no name of its own, its id makes the same id again.
    #expect(flow.values.name == "garden-water")
    #expect(flow.values.brief == "Made-up words of a job.")
    #expect(flow.values.canDraft)
}

@Test func aNewJobsFormKeepsTheNameItWasGiven() throws {
    let named = JobsMadeUp.job("morning-brief", ["name": .string("Family news")])
    #expect(try #require(JobsFormValues(named)).name == "Family news")
}

@Test func aJobWhoseWordsCameCutMakesNoForm() throws {
    var fields = try JSONDecoder().decode(
        [String: Json].self, from: JSONEncoder().encode(JobsMadeUp.job("inbox-digest")))
    fields["brief"] = .object([
        "source": .string("you"), "text": .string("Made-up words, their start"),
        "cut": .bool(true), "unseen": .array([]),
    ])
    let cut = try JSONDecoder().decode(Job.self, from: JSONEncoder().encode(Json.object(fields)))
    #expect(JobsFormValues(cut) == nil)
    #expect(JobsFormValues(JobsMadeUp.job("inbox-digest"))?.brief == "Made-up words of a job.")
}

@Test func eachPickShowsWhatWasChosen() {
    #expect(jobsChosen([Weekday.sat, .sun], in: jobsDayChoices) == "Weekends")
    #expect(jobsChosen([Weekday.sun], in: jobsDayChoices) == "Sundays")
    #expect(jobsChosen(12, in: jobsCatchUpChoices) == "Run up to 12 hours late")
    #expect(jobsChosen(nil, in: jobsCatchUpChoices) == nil)
    #expect(jobsChosen(PermissionMode.auto, in: jobsModeChoices) == "Auto")
    #expect(jobsChosen(7, in: jobsEveryChoices) == nil)
    let sundays = jobsFormWhen(.atTimes(["18:00"], days: [.sun]))
    #expect(sundays.pieces == ["Sundays", " at ", "6:00 PM"].map { .words($0) })
    #expect(jobsFormWhen(.every(minutes: 120)) == JobsLine("Every 2 hours"))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func setUpWaitsUntilACutCheckIsReadWhole() async throws {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit", "run_record"])
    let farEnd = await rig.link.connect()
    let flow = JobsFormFlow(
        store: rig.link.store, acts: rig.runner, navigation: Navigation(top: .jobs))
    var fields = try JSONDecoder().decode(
        [String: Json].self, from: JSONEncoder().encode(drafted))
    fields["check_text"] = .object([
        "source": .string("model"), "text": .string("made-up check, its start"),
        "cut": .bool(true), "unseen": .array([]),
        "whole": .object(["id": .string("made-up-blob"), "bytes": .int(900)]),
    ])
    let cut = try JSONDecoder().decode(
        JobDraft.self, from: JSONEncoder().encode(Json.object(fields)))
    flow.reopen(cut)
    #expect(!flow.reviewIsWhole)
    #expect(flow.whySetUpIsOff == JobsWords.readItAllFirst)
    // "Set up" sends nothing while the check is shown cut: the next line
    // the far end reads is the read of the check's rest.
    await flow.setUp()
    let whole = MarkedText(
        text: "made-up check, its start and its end", source: .model, unseen: [], cut: false)
    async let shown: Void = flow.showWholeInReview(.check)
    let read = await sentCall(farEnd)
    #expect(read["method"] == .string("record.blob"))
    await farEnd.write(resultLine(callNumber(read), RecordBlobReturns(text: whole, atPos: 1)))
    await shown
    #expect(flow.reviewText(.check) == whole)
    #expect(flow.reviewIsWhole)
    #expect(flow.whySetUpIsOff == nil)
    async let pressed: Void = flow.setUp()
    let save = await sentCall(farEnd)
    #expect(save["method"] == .string("job.save"))
    await farEnd.write(refusalLine(callNumber(save), kind: "invalid_input", reason: "no_such"))
    await pressed
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aCheckThatCannotBeReadKeepsSetUpOff() async throws {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit", "run_record"])
    let farEnd = await rig.link.connect()
    let flow = JobsFormFlow(
        store: rig.link.store, acts: rig.runner, navigation: Navigation(top: .jobs))
    var fields = try JSONDecoder().decode(
        [String: Json].self, from: JSONEncoder().encode(drafted))
    fields["check_text"] = .object([
        "source": .string("model"), "text": .string("made-up check, its start"),
        "cut": .bool(true), "unseen": .array([]),
        "whole": .object(["id": .string("made-up-blob"), "bytes": .int(900)]),
    ])
    let cut = try JSONDecoder().decode(
        JobDraft.self, from: JSONEncoder().encode(Json.object(fields)))
    flow.reopen(cut)
    async let shown: Void = flow.showWholeInReview(.check)
    let read = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(read), kind: "invalid_input", reason: "no_such"))
    await shown
    #expect(flow.reviewCannotReadWhole)
    #expect(!flow.reviewIsWhole)
    #expect(flow.reviewReading == nil)
}
