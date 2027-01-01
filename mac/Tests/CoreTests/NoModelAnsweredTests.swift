// What a chat offers when no model answered its newest run, which model it
// says stepped in, and what it waits for while a model downloads.

import LinkRecords
import TestKit
import Testing

@testable import Core

private func ended(trouble: String, models: String = #"["paid"]"#) -> String {
    #"""
    "state": "ended", "reason": "failed", "trouble": "\#(trouble)", "differs": false,
    "changes": 0, "can_undo": false,
    "detail": {"text": "A made-up reason.", "source": "harness", "unseen": [], "cut": false},
    "totals": {"steps": 1, "tool_calls": 0, "tokens_in": 0, "tokens_out": 0,
               "cost_at_least": 0, "models": \#(models), "moved_up": false, "skills": []}
    """#
}

@MainActor private func shown(
    _ run: String, isPrivate: Bool = false, leftAlone: Set<RunId> = []
) throws -> ChatState {
    let store = try chatStore(
        session: sessionJSON(isPrivate: isPrivate), items: [messageJSON("m1", "A made-up ask")],
        runs: [runJSON(isPrivate: isPrivate, fields: run)])
    return try #require(shownChat(store, leftAlone: leftAlone))
}

private func isNotice(_ row: ChatRow) -> Bool {
    if case .notice = row { true } else { false }
}

private func failed(
    _ trouble: RunTrouble, model: String? = "paid", isKeptChat: Bool = false, job: JobId? = nil
) -> NoAnswer {
    NoAnswer(
        run: RunId(rawValue: "r1"), trouble: trouble, model: model, isKeptChat: isKeptChat,
        job: job)
}

@MainActor @Test func aRunThatGotNoAnswerSaysWhyOverTheComposer() throws {
    let models = #"["local", "paid"]"#
    #expect(
        try shown(ended(trouble: "out_of_credit", models: models)).stuck?.ending
            == .noAnswer(failed(.outOfCredit)))
    #expect(
        try shown(ended(trouble: "model_failed"), isPrivate: true).stuck?.ending
            == .noAnswer(failed(.modelFailed, isKeptChat: true)))
    // A reason this app does not know offers nothing it could be wrong about.
    let other = try shown(ended(trouble: "made_up_later"))
    #expect(other.stuck == nil && other.rows.contains(where: isNotice))
}

@MainActor @Test func whyIsSaidOnceAndStaysInTheChatWhenTheOwnerLeavesIt() throws {
    let run = ended(trouble: "model_failed")
    let asked = try shown(run)
    #expect(asked.stuck?.text.text == "A made-up reason.")
    #expect(!asked.rows.contains(where: isNotice))
    let left = try shown(run, leftAlone: [RunId(rawValue: "r1")])
    #expect(left.stuck == nil && left.rows.contains(where: isNotice))
}

/// The session of a job's runs.
private func ofAJob(rehearsal: Bool = false) -> Session {
    MadeUp.session(
        "s1",
        with: [
            "session_kind": .string("job"), "private": .bool(true),
            "job": .object([
                "job": .string("inbox-digest"), "private": .bool(true),
                "rehearsal": .bool(rehearsal),
            ]),
        ])
}

@Test func aJobsRunWithNoAnswerIsOfTheJobAndAMessageUnderItIsAChats() throws {
    let byJob: Run = try chatRecord(
        runJSON(trigger: "job", fields: ended(trouble: "model_failed")))
    let night = noAnswer(byJob, session: ofAJob())
    #expect(night?.job == JobId(rawValue: "inbox-digest") && night?.isKeptChat == false)
    #expect(noAnswer(byJob, session: ofAJob(rehearsal: true)) == nil)
    let yours: Run = try chatRecord(runJSON(fields: ended(trouble: "model_failed")))
    let asked = noAnswer(yours, session: ofAJob())
    #expect(asked?.job == nil && asked?.isKeptChat == true)
    // A coding chat can't be sent out: its copies stay with its first model.
    let coding = MadeUp.session(
        "s1", with: ["session_kind": .string("coding"), "private": .bool(true)])
    #expect(noAnswer(yours, session: coding)?.isKeptChat == false)
}

@Test func aJobWithNoAnswerIsGivenAnotherModelOnItsForm() {
    // Trying again runs the job on its own model, so none is offered to the run.
    let job = JobId(rawValue: "inbox-digest")
    let ended = failed(.modelFailed, model: "local", job: job)
    let offers = noAnswerOffers(ended, paidMain, in: ofAJob())
    #expect(offers.other == nil && offers.changeModel == .jobEdit(job))
    // With no other model its form has none to pick.
    let onlyHere = ModelsMadeUp.sources(
        ModelsMadeUp.models([ModelsMadeUp.local], main: "local", forPrivate: "local"))
    #expect(
        noAnswerOffers(ended, onlyHere, in: ofAJob()).changeModel == .settings(.models))
}

private let paidMain = ModelsMadeUp.sources(
    ModelsMadeUp.models(
        [ModelsMadeUp.paid, ModelsMadeUp.local], main: "paid", forPrivate: "local"),
    providers: [
        ModelsMadeUp.provider(
            "openai", [ProviderModel(name: "other", label: "Other", window: 200_000)]),
        ModelProvider(
            name: "anthropic", label: "Anthropic", keyPage: "https://keys.example",
            creditPage: "https://anthropic.example/credit",
            models: [
                ProviderModel(
                    name: "made-up-2", label: "Made-Up Paid 2", window: 200_000, model: "paid")
            ]),
    ])

/// What a chat offers, with a model of its own or none.
private func offered(_ ended: NoAnswer, _ sources: ModelSources, own: String? = nil)
    -> NoAnswerOffers
{
    var fields: [String: Json] = ["private": .bool(ended.isKeptChat)]
    if let own { fields["model"] = .string(own) }
    return noAnswerOffers(ended, sources, in: MadeUp.session("s1", with: fields))
}

@Test func outOfCreditOpensThePageOfTheModelsOwnCompany() {
    #expect(
        offered(failed(.outOfCredit), paidMain)
            == NoAnswerOffers(
                creditPage: "https://anthropic.example/credit",
                creditWords: NoAnswerWords.addCredit, other: nil,
                changeModel: .settings(.models)))
    // A model of no account has no such page.
    #expect(offered(failed(.outOfCredit, model: nil), paidMain).creditPage == nil)
    #expect(offered(failed(.keyRefused), paidMain).creditPage == nil)
}

@Test func aPlanAtItsLimitOpensThePageAboutItsUsage() {
    // A plan takes no payment there: the page says when the limit ends.
    let onPlan = ModelsMadeUp.sources(
        ModelsMadeUp.models([ModelsMadeUp.paid], main: "paid"),
        providers: [ModelsMadeUp.plan(model: "paid")])
    let offers = offered(failed(.outOfCredit), onPlan)
    #expect(offers.creditPage == ModelsMadeUp.usagePage)
    #expect(offers.creditWords == PlanWords.usage)
}

@Test func aChatOnThisMacIsOfferedThePaidMainModelWithWhomItIsSentTo() {
    let offers = offered(
        failed(.modelFailed, model: "local", isKeptChat: true), paidMain)
    let paid = PaidModel(model: RecordText("Made-Up Paid 2"), account: .words("Anthropic"))
    #expect(offers.other == OtherModel(model: paid.model, own: nil, sentTo: paid))
    #expect(offers.changeModel == nil)
    #expect(said(NoAnswerWords.isSent(to: paid)) == ", the whole chat is sent to Anthropic.")
    // A plan's account is named by its company, as the others are.
    let onPlan = ModelsMadeUp.sources(
        ModelsMadeUp.models(
            [ModelsMadeUp.paid, ModelsMadeUp.local], main: "paid", forPrivate: "local"),
        providers: [ModelsMadeUp.plan(model: "paid")])
    let ended = failed(.modelFailed, model: "local", isKeptChat: true)
    #expect(offered(ended, onPlan).other?.sentTo?.account == .words("OpenAI"))
    // With no paid model there is none to offer.
    let onlyHere = ModelsMadeUp.sources(
        ModelsMadeUp.models([ModelsMadeUp.local], main: "local", forPrivate: "local"))
    let here = offered(
        failed(.modelFailed, model: "local", isKeptChat: true), onlyHere)
    #expect(here.other == nil && here.changeModel == .settings(.models))
}

@Test func aChatWhoseOwnModelGaveNoAnswerIsOfferedTheMainOne() {
    // The models page would change the main model, which does not answer here.
    let offers = offered(failed(.modelFailed, model: "local"), paidMain, own: "local")
    #expect(
        offers.other == OtherModel(model: RecordText("Made-Up Paid 2"), own: nil, sentTo: nil))
    #expect(offers.changeModel == nil)
    // One the settings no longer name answered nothing.
    #expect(offered(failed(.modelFailed), paidMain, own: "gone").changeModel == .settings(.models))
}

@Test func aPaidBackupIsOfferedToAChatOnThisMacAndNeverTakesOverByItself() {
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models(
            [ModelsMadeUp.local, ModelsMadeUp.paid], main: "local", backup: "paid",
            forPrivate: "local"))
    let kept = offered(failed(.modelFailed, model: "local", isKeptChat: true), sources)
    #expect(kept.other?.own == "paid" && kept.other?.sentTo?.account == nil)
    // Another chat's backup was asked already.
    #expect(offered(failed(.modelFailed), sources).other == nil)
}

@Test func aChatWithItsOwnModelHereIsOfferedAMainOneHereWithNothingSent() {
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models(
            [ModelsMadeUp.paid, ModelsMadeUp.local, ModelsMadeUp.other], main: "local",
            forPrivate: "local"))
    let ended = failed(.modelFailed, model: "other", isKeptChat: true)
    let other = offered(ended, sources, own: "other").other
    #expect(other == OtherModel(model: RecordText("Made-Up Local 9B"), own: nil, sentTo: nil))
}

@MainActor @Test func theRunsLineNamesTheModelThatSteppedIn() throws {
    let took = #"""
        "state": "ended", "reason": "done", "differs": false, "changes": 0, "can_undo": false,
        "totals": {"steps": 1, "tool_calls": 0, "tokens_in": 0, "tokens_out": 0,
                   "cost_at_least": 0, "models": ["paid", "local"], "moved_up": false,
                   "took_over": "local", "skills": []}
        """#
    let store = try chatStore(
        session: sessionJSON(), items: [messageJSON("m1", "A made-up ask"), replyJSON("y1")],
        runs: [runJSON(fields: took)])
    #expect(runLineOf(shownRows(store))?.tookOver == "local")
}

// A model on its way.

private let coming = ModelsMadeUp.models(
    [
        ModelsMadeUp.paid,
        Model(name: "coming", onThisMac: true, priced: false, here: false, thinking: []),
    ], main: "coming", backup: nil)

private func wait(
    state: String = "working", isKept: Bool = false, working: [Working] = [],
    models: ModelListReturns = coming, _ download: ModelDownload
) -> ModelWait? {
    modelWait(
        MadeUp.session("s1", with: ["state": .string(state), "private": .bool(isKept)]),
        working: working, models: models, downloads: [download])
}

@Test func aChatSaysWhichModelItWaitsForAndHowMuchIsHere() {
    let onItsWay = ModelsMadeUp.download(.downloading, model: "coming")
    #expect(wait(onItsWay)?.name == RecordText("Made-Up Coming 35B"))
    #expect(wait(onItsWay)?.words == "6 of 20 GB. You'll get a reply when it's done.")
    #expect(wait(state: "idle", onItsWay) == nil)
    #expect(wait(ModelsMadeUp.download(.failed, model: "coming")) == nil)
    // One that nothing uses yet holds up no chat.
    #expect(wait(ModelsMadeUp.download(.downloading, model: "another")) == nil)
    #expect(wait(ModelsMadeUp.download(.downloading)) == nil)
}

@Test func aRunAtWorkWaitsForNoModel() {
    let onItsWay = ModelsMadeUp.download(.downloading, model: "coming")
    let atWork = Working(
        session: SessionId(rawValue: "s1"), step: 1, since: Time(text: "2026-12-09T22:15:04Z")!)
    #expect(wait(working: [atWork], onItsWay) == nil)
    let another = Working(session: SessionId(rawValue: "s2"), step: 1, since: atWork.since)
    #expect(wait(working: [another], onItsWay) != nil)
}

@Test func workHeldForTheOwnerIsNotWaitingForAModel() {
    let held = MadeUp.session(
        "s1",
        with: [
            "state": .string("working"),
            "held": .object([
                "session": .string("s1"), "since": .string("2026-12-09T22:15:04Z"),
                "wants": .object([
                    "text": .string("A made-up want."), "source": .string("harness"),
                    "unseen": .array([]), "cut": .bool(false),
                ]),
            ]),
        ])
    let onItsWay = ModelsMadeUp.download(.downloading, model: "coming")
    #expect(modelWait(held, working: [], models: coming, downloads: [onItsWay]) == nil)
}

@Test func aChatOnThisMacIsNotSaidToWaitForABackup() {
    let onItsWay = ModelsMadeUp.download(.downloading, model: "coming")
    #expect(wait(isKept: true, onItsWay) != nil)
    let asBackup = ModelsMadeUp.models([ModelsMadeUp.local], main: "local", backup: "coming")
    #expect(wait(models: asBackup, onItsWay) != nil)
    #expect(wait(isKept: true, models: asBackup, onItsWay) == nil)
}
