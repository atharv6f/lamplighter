// The model of a job on its form and on its page: what can be picked, and what a
// pick sends of a job that is kept on this Mac so far.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let paid = ModelsMadeUp.paid
private let local = ModelsMadeUp.local
private let other = ModelsMadeUp.other

private func form(_ model: String? = nil, isKept: Bool, isNew: Bool = false) -> JobsFormValues {
    var fields: [String: Json] = ["kept_here": .bool(isKept)]
    if let model { fields["model"] = .string(model) }
    let job = JobsMadeUp.job("tea-notes", fields)
    var values = JobsFormValues(job) ?? JobsFormValues()
    values.job = isNew ? nil : job.id
    return values
}

private func models(
    _ values: JobsFormValues, main: String, of all: [Model] = [paid, local, other]
) -> JobModels? {
    jobModels(
        values,
        ModelsMadeUp.sources(ModelsMadeUp.models(all, main: main, forPrivate: "local")))
}

private func names(_ models: JobModels?) -> [String] {
    (models?.choices ?? []).map { ($0.isMain ? "main " : "") + ($0.own ?? "none") }
}

/// A loader that read the models as a job's page does.
@MainActor private func loader(main: String) async -> ReadLoader {
    let rig = ActRig(capabilities: ["link", "models", "jobs"])
    let farEnd = await rig.link.connect()
    let loader = rig.link.loader
    async let opened: Void = loader.open(Calls.modelList, ModelListParams())
    let answer = ModelsMadeUp.models([paid, local, other], main: main, forPrivate: "local")
    await farEnd.write(resultLine(callNumber(await sentCall(farEnd)), answer))
    await opened
    return loader
}

@Test func aJobFollowsTheMainModelOrIsGivenAnother() {
    let shown = models(form(isKept: false), main: "paid")
    #expect(names(shown) == ["main none", "local", "other"])
    #expect(shown?.chosen.own == nil && shown?.chosen.model == RecordText("Made-Up Paid 2"))
    #expect(models(form("other", isKept: false), main: "paid")?.chosen.own == "other")
    // The main model picked by its name is still the main one.
    #expect(models(form("paid", isKept: false), main: "paid")?.chosen.isMain == true)
}

@Test func aJobKeptHereHasAPaidMainModelAsAPickOfItsOwn() {
    let shown = models(form(isKept: true), main: "paid")
    #expect(names(shown) == ["none", "paid", "other"])
    #expect(shown?.chosen.model == RecordText("Made-Up Local 9B"))
    // With the main model on this Mac it is a job like any other.
    #expect(names(models(form(isKept: true), main: "local")) == ["main none", "paid", "other"])
    // One not set up yet starts on the main model.
    #expect(
        names(models(form(isKept: true, isNew: true), main: "paid"))
            == ["main none", "local", "other"])
}

@Test func aJobHasNoModelToPickWithOneModelAndShowsOneThatIsGone() {
    #expect(models(form(isKept: false), main: "local", of: [local]) == nil)
    let gone = models(form("gone", isKept: false), main: "local", of: [local])
    #expect(gone?.chosen.model == RecordText("gone"))
    #expect(names(gone) == ["main none"])
    // One with no key can't answer, so it is no choice.
    let keyless = Model(
        name: "k", label: "K", onThisMac: false, priced: true, keySet: false, thinking: [])
    #expect(models(form(isKept: false), main: "local", of: [local, keyless]) == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aJobKeptHereIsSentOnlyToAPaidModelItIsGiven() async {
    let loader = await loader(main: "paid")
    #expect(loader.sentTo(form("paid", isKept: true))?.model == RecordText("Made-Up Paid 2"))
    // It goes on here with none, whatever the main model is by now.
    #expect(loader.sentTo(form(isKept: true)) == nil && loader.staysHere(form(isKept: true)))
    #expect(loader.sentTo(form("other", isKept: true)) == nil)
    #expect(loader.sentTo(form("paid", isKept: false)) == nil)
    #expect(!loader.staysHere(form("paid", isKept: true)))
    // A job a chat on this Mac proposed starts on the paid main model.
    let new = form(isKept: true, isNew: true)
    #expect(loader.sentTo(new) != nil && !loader.staysHere(new))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aDraftedJobSaysWhomItIsSentToAlsoBeforeTheModelsAreRead() async {
    let sends = JobsMadeUp.draft(
        "draft_1", job: "tea-notes", checkDrafted: false, jobFields: ["model": .string("paid")],
        sendsOut: true)
    let read = await loader(main: "local")
    #expect(read.sentTo(sends)?.model == RecordText("Made-Up Paid 2"))
    #expect(ActRig().link.loader.sentTo(sends)?.receiver == SendingWords.someCompany)
    let staysHere = JobsMadeUp.draft(
        "draft_1", job: "tea-notes", checkDrafted: false, jobFields: ["model": .string("paid")])
    #expect(read.sentTo(staysHere) == nil)
}

@MainActor @Test func aFormKnowsThatItsJobIsKeptHere() {
    let flow = { JobsFormFlow(store: Store(), acts: nil, navigation: Navigation(top: .jobs)) }
    // The yes made the drafted job one that is no longer kept.
    let sent = JobsMadeUp.draft(
        "draft_1", job: "tea-notes", checkDrafted: false, replaces: "made-up-hash", sendsOut: true)
    let kept = JobsMadeUp.draft(
        "draft_2", job: "tea-notes", checkDrafted: false, jobFields: ["kept_here": .bool(true)])
    for draft in [sent, kept] {
        let reopened = flow()
        reopened.reopen(draft)
        #expect(reopened.values.isKept)
        let proposed = flow()
        proposed.fill(fromProposal: draft)
        #expect(proposed.values.isKept)
    }
    let edited = flow()
    edited.startEditing(JobsMadeUp.job("tea-notes", ["kept_here": .bool(true)]))
    #expect(edited.values.isKept && !edited.holdsAnUnsentChange)
}

@Test func aFormSendsTheYesOnlyWhenItWasSaid() {
    let values = form("paid", isKept: true)
    #expect(values.form(draftCheck: nil, sendOut: true).sendOut == true)
    #expect(values.form(draftCheck: nil, sendOut: false).sendOut == nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func thePressThatSendsAFormSendsItsYesAndANewCheckIsNone() async {
    let rig = ActRig(capabilities: ["link", "jobs", "job_edit"])
    let farEnd = await rig.link.connect()
    let job = JobsMadeUp.job("tea-notes", ["kept_here": .bool(true), "model": .string("paid")])
    let refused = madeUpRefusal("goes_out", kind: .denied)
    let flow = JobsFormFlow(store: rig.link.store, acts: rig.runner, navigation: Navigation())
    flow.startEditing(job)
    async let sent: Void = flow.draftItsCheck(sendOut: true)
    let line = await sentCall(farEnd)
    #expect(sendOut(line) == .bool(true))
    await farEnd.write(refusalLine(callNumber(line), refused))
    await sent
    async let check: Void = flow.draftANewCheck(for: job, keptIn: JobsFormsLeft())
    let second = await sentCall(farEnd)
    #expect((sendOut(second) ?? .null) == .null)
    await farEnd.write(refusalLine(callNumber(second), refused))
    await check
}

private func sendOut(_ line: [String: Json]) -> Json? {
    guard case .object(let params) = line["params"], case .object(let form) = params["form"]
    else { return nil }
    return form["send_out"]
}

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aJobsPageSaysWhomAPaidModelSendsWhatTheJobKept() async throws {
    let read = await loader(main: "paid")
    let kept = JobsMadeUp.job("tea-notes", ["kept_here": .bool(true)])
    let models = try #require(read.jobModels(of: kept))
    #expect(names(models) == ["none", "paid", "other"])
    let sent = models.choices.map { read.sentTo(kept, given: $0) != nil }
    #expect(sent == [false, true, false])
    // A job that is not kept here has nothing to say it of.
    let withLocalMain = await loader(main: "local")
    let open = JobsMadeUp.job("tea-notes")
    let choices = try #require(withLocalMain.jobModels(of: open)).choices
    #expect(names(withLocalMain.jobModels(of: open)) == ["main none", "paid", "other"])
    #expect(choices.allSatisfy { withLocalMain.sentTo(open, given: $0) == nil })
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPickOnAJobsPageIsSentAtOnce() async throws {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let change = JobModelChange(job: JobId(rawValue: "tea-notes"), acts: rig.runner)
    let choices = try #require(models(form(isKept: false), main: "paid")).choices
    for (choice, model) in zip(choices, ["", "local"]) {
        async let picked: Void = change.pick(choice, sentTo: nil)
        let line = await sentCall(farEnd)
        #expect(line["method"] == .string("job.use_model"))
        #expect(params(line)["job"] == .string("tea-notes"))
        #expect(params(line)["model"] == .string(model) && params(line)["send_out"] == nil)
        await farEnd.write(resultLine(callNumber(line), JobUseModelReturns(atPos: 2)))
        await picked
        #expect(change.set?.state == .done)
    }
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aPaidModelForAKeptJobWaitsForTheOwner() async throws {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let change = JobModelChange(job: JobId(rawValue: "tea-notes"), acts: rig.runner)
    let choice = try #require(models(form(isKept: true), main: "paid")).choices[1]
    let to = PaidModel(model: RecordText("Made-Up Paid 2"), account: nil)
    await change.pick(choice, sentTo: to)
    #expect(change.asked?.paid == to && change.set?.state == .ready)
    change.keep()
    #expect(change.asked == nil)
    await change.sendOut()
    #expect(change.set?.state == .ready)

    await change.pick(choice, sentTo: to)
    async let sent: Void = change.sendOut()
    let line = await sentCall(farEnd)
    #expect(params(line)["model"] == .string("paid") && params(line)["send_out"] == .bool(true))
    await farEnd.write(resultLine(callNumber(line), JobUseModelReturns(atPos: 2)))
    await sent
    #expect(change.asked == nil && change.set?.state == .done)
}
