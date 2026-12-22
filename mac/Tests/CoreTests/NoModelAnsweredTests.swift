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

@MainActor private func ending(_ run: String, isPrivate: Bool = false) throws -> EndingChoices? {
    let store = try chatStore(
        session: sessionJSON(isPrivate: isPrivate), items: [messageJSON("m1", "A made-up ask")],
        runs: [runJSON(isPrivate: isPrivate, fields: run)])
    for row in shownRows(store) {
        if case .notice(let notice) = row { return notice.ending }
    }
    return nil
}

private func failed(_ trouble: RunTrouble, model: String? = "paid", isPrivateChat: Bool = false)
    -> NoAnswer
{
    NoAnswer(
        run: RunId(rawValue: "r1"), trouble: trouble, model: model, isPrivateChat: isPrivateChat)
}

@MainActor @Test func aRunThatGotNoAnswerSaysWhyUnderTheServicesWords() throws {
    let models = #"["local", "paid"]"#
    #expect(
        try ending(ended(trouble: "out_of_credit", models: models))
            == .noAnswer(failed(.outOfCredit)))
    #expect(
        try ending(ended(trouble: "model_failed"), isPrivate: true)
            == .noAnswer(failed(.modelFailed, isPrivateChat: true)))
    // A reason this app does not know offers nothing it could be wrong about.
    #expect(try ending(ended(trouble: "made_up_later")) == nil)
}

@Test func aJobsRunOffersNothingInItsChat() throws {
    let run: Run = try chatRecord(runJSON(fields: ended(trouble: "model_failed")))
    #expect(noAnswer(run, session: MadeUp.session("s1", kind: "job")) == nil)
    // A coding chat is private or not from its start.
    let coding = MadeUp.session(
        "s1", with: ["session_kind": .string("coding"), "private": .bool(true)])
    #expect(noAnswer(run, session: coding)?.isPrivateChat == false)
}

private let paidMain = ModelsMadeUp.sources(
    ModelsMadeUp.models(
        [ModelsMadeUp.paid, ModelsMadeUp.local], main: "paid", forPrivate: "local"),
    providers: [
        ModelsMadeUp.provider("openai", [ProviderModel(name: "other", label: "Other")]),
        ModelProvider(
            name: "anthropic", label: "Anthropic", keyPage: "https://keys.example",
            creditPage: "https://anthropic.example/credit",
            models: [ProviderModel(name: "made-up-2", label: "Made-Up Paid 2", model: "paid")]),
    ])

/// What a chat offers, with a model of its own or none.
private func offered(_ ended: NoAnswer, _ sources: ModelSources, own: String? = nil)
    -> NoAnswerOffers
{
    var fields: [String: Json] = ["private": .bool(ended.isPrivateChat)]
    if let own { fields["model"] = .string(own) }
    return noAnswerOffers(ended, sources, in: MadeUp.session("s1", with: fields))
}

@Test func outOfCreditOpensThePageOfTheModelsOwnCompany() {
    #expect(
        offered(failed(.outOfCredit), paidMain)
            == NoAnswerOffers(
                creditPage: "https://anthropic.example/credit",
                creditWords: NoAnswerWords.addCredit, paid: nil, standard: nil,
                changeModel: true,
                tryAgain: true))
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

@Test func withNoModelThereIsNothingToTryAgain() {
    let offers = offered(failed(.noModel, model: nil), paidMain)
    #expect(offers.changeModel && !offers.tryAgain)
    #expect(offered(failed(.modelFailed), paidMain).tryAgain)
}

@Test func aPrivateChatIsAskedBeforeItGoesToAPaidModel() {
    let offers = offered(
        failed(.modelFailed, model: "local", isPrivateChat: true), paidMain)
    #expect(offers.paid?.model == RecordText("Made-Up Paid 2"))
    #expect(offers.paid?.account == .words("Anthropic"))
    #expect(offers.tryAgain && !offers.changeModel)
    #expect(
        said(NoAnswerWords.isSent(to: offers.paid?.account))
            == ", the whole chat is sent to Anthropic.")
    // A plan's account is named by its company, as the others are.
    let onPlan = ModelsMadeUp.sources(
        ModelsMadeUp.models(
            [ModelsMadeUp.paid, ModelsMadeUp.local], main: "paid", forPrivate: "local"),
        providers: [ModelsMadeUp.plan(model: "paid")])
    let ended = failed(.modelFailed, model: "local", isPrivateChat: true)
    #expect(offered(ended, onPlan).paid?.account == .words("OpenAI"))
    // With no paid model there is none to offer.
    let onlyHere = ModelsMadeUp.sources(
        ModelsMadeUp.models([ModelsMadeUp.local], main: "local", forPrivate: "local"))
    let here = offered(
        failed(.modelFailed, model: "local", isPrivateChat: true), onlyHere)
    #expect(here.paid == nil && here.changeModel && here.tryAgain)
}

@Test func aChatWhoseOwnModelGaveNoAnswerIsOfferedTheMainOne() {
    // The models page would change the main model, which does not answer here.
    let offers = offered(failed(.modelFailed, model: "local"), paidMain, own: "local")
    #expect(offers.standard == RecordText("Made-Up Paid 2"))
    #expect(!offers.changeModel && offers.tryAgain && offers.paid == nil)
    // One the settings no longer name answered nothing.
    #expect(offered(failed(.modelFailed), paidMain, own: "gone").changeModel)
}

@Test func aPrivateChatWithItsOwnModelHereIsOfferedTheOneOthersUse() {
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models(
            [ModelsMadeUp.paid, ModelsMadeUp.local, ModelsMadeUp.other], main: "paid",
            forPrivate: "local"))
    let ended = failed(.modelFailed, model: "other", isPrivateChat: true)
    // Turning Private off would send it to no paid model.
    let offers = offered(ended, sources, own: "other")
    #expect(offers.paid == nil && offers.standard == RecordText("Made-Up Local 9B"))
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
        Model(name: "coming", onThisMac: true, priced: false, here: false),
    ], main: "coming", backup: nil)

private func wait(
    state: String = "working", isPrivate: Bool = false, working: [Working] = [],
    models: ModelListReturns = coming, _ download: ModelDownload
) -> ModelWait? {
    modelWait(
        MadeUp.session("s1", with: ["state": .string(state), "private": .bool(isPrivate)]),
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

@Test func aPrivateChatWaitsForThePrivateChatsModelAlone() {
    let onItsWay = ModelsMadeUp.download(.downloading, model: "coming")
    #expect(wait(isPrivate: true, onItsWay) == nil)
    let forPrivate = ModelsMadeUp.models([ModelsMadeUp.paid], main: "paid", forPrivate: "coming")
    #expect(wait(isPrivate: true, models: forPrivate, onItsWay) != nil)
    #expect(wait(models: forPrivate, onItsWay) == nil)
}
