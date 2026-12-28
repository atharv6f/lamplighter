// A model of its own for one chat: what the chat's menu shows, what the rest
// of its page then says of models, and the acts each press sends.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let paid = ModelsMadeUp.paid
private let local = ModelsMadeUp.local
private let other = ModelsMadeUp.other

private let sources = ModelsMadeUp.sources(
    ModelsMadeUp.models([paid, local, other], main: "paid", backup: "local", forPrivate: "local"))

private func chat(own: String? = nil, isKept: Bool = false, _ more: [String: Json] = [:])
    -> Session
{
    var fields: [String: Json] = ["state": .string("idle"), "private": .bool(isKept)]
    if let own { fields["model"] = .string(own) }
    return MadeUp.session("s1", with: fields.merging(more) { $1 })
}

@Test func theMenuShowsTheMainModelAndTheChatsOwn() {
    let main = RecordText("Made-Up Paid 2")
    #expect(
        chatModelMenu(chat(), sources)
            == ChatModelMenu(
                standard: main, standardName: "paid", own: nil, canChange: true))
    #expect(chatModelMenu(chat(own: "other"), sources)?.own == RecordText("Made-Up Other 4B"))
    // The main model by its own name is no other model.
    #expect(chatModelMenu(chat(own: "paid"), sources)?.own == nil)
    // Nor is one the settings no longer name: the main model answers.
    #expect(chatModelMenu(chat(own: "gone"), sources)?.own == nil)
}

@Test func aChatKeptOnThisMacGoesOnWithTheModelHere() throws {
    let menu = try #require(chatModelMenu(chat(isKept: true), sources))
    #expect(menu.standardName == "paid" && menu.own == RecordText("Made-Up Local 9B"))
    // A paid model of its own answers only once the owner sent the chat to it.
    let kept = chatModelMenu(chat(own: "paid", isKept: true), sources)?.own
    #expect(kept == RecordText("Made-Up Local 9B"))
    let own = chatModelMenu(chat(own: "other", isKept: true), sources)?.own
    #expect(own == RecordText("Made-Up Other 4B"))
}

@Test func theMenuIsDrawnOnlyWhereThereIsAChoice() {
    let one = ModelsMadeUp.sources(ModelsMadeUp.models([paid], main: "paid"))
    #expect(chatModelMenu(chat(), one) == nil)
    #expect(chatModelMenu(chat(["session_kind": .string("job")]), sources) == nil)
    #expect(chatModelMenu(chat(["state": .string("working")]), sources)?.canChange == false)
}

private func chat(_ more: [String: Json]) -> Session { chat(own: nil, isKept: false, more) }

@Test func theListTicksTheModelThatAnswersInTheChat() {
    let list = modelPickList(for: .main, from: sources.used(by: chat(own: "other")), typed: "")
    let ticked = list.groups.flatMap(\.rows).filter(\.isChosen).map(\.pick)
    #expect(ticked == [.named("other")])
}

@Test func theChatsOwnModelTakesTheMainOnesPlace() {
    let used = sources.used(by: chat(own: "other")).models
    #expect(used.main == "other" && used.backup == "local")
    let asBackup = sources.used(by: chat(own: "local")).models
    #expect(asBackup.main == "local" && asBackup.backup == nil)
}

@Test func aNewChatNamesTheModelItWillUse() throws {
    let main = try #require(startModel(own: nil, keptHere: false, typed: "", sources))
    #expect(main.model == RecordText("Made-Up Paid 2") && !main.onThisMac)
    #expect(main.standardName == "paid")
    let picked = try #require(startModel(own: "other", keptHere: false, typed: "", sources))
    #expect(picked.model == RecordText("Made-Up Other 4B") && picked.onThisMac)
    #expect(picked.standardName == "paid")
    #expect(ticked(picked) == [.named("other")])
}

@Test func aNewChatNamesTheModelThatStandsInForOneAway() throws {
    let away = Model(
        name: "away", onThisMac: true, priced: false, up: false,
        downSince: Time(Date(timeIntervalSince1970: 1_796_824_320)))
    func start(own: String? = nil, keptHere: Bool = false) -> StartModel? {
        let models = ModelListReturns(
            models: [paid, away, other], routes: [:], main: "away", backup: "paid",
            private: "away", answersNow: "other", privateNow: "other", movedUp: 0,
            rev: Rev(rawValue: "a"), atPos: 3)
        return startModel(
            own: own, keptHere: keptHere, typed: "", ModelsMadeUp.sources(models))
    }
    let plain = try #require(start())
    #expect(plain.model == RecordText("Made-Up Other 4B") && plain.onThisMac)
    // The settings are as they were: the main model answers once it is back.
    #expect(plain.standardName == "away" && ticked(plain) == [.named("away")])
    #expect(start(keptHere: true)?.model == RecordText("Made-Up Other 4B"))
    #expect(start(own: "paid")?.model == RecordText("Made-Up Paid 2"))
}

private func ticked(_ start: StartModel) -> [ModelPick] {
    start.list.groups.flatMap(\.rows).filter(\.isChosen).map(\.pick)
}

@Test func aNewChatWithOneModelNamesNone() {
    let one = ModelsMadeUp.sources(ModelsMadeUp.models([paid], main: "paid"))
    #expect(startModel(own: nil, keptHere: false, typed: "", one) == nil)
}

@Test func aChatOnItsOwnPlanModelHasThePageOfItsUsage() {
    let models = ModelsMadeUp.models([paid, local], main: "local")
    let onPlan = ModelsMadeUp.sources(models, providers: [ModelsMadeUp.plan(model: "paid")])
    #expect(planUsagePage(onPlan.used(by: chat())) == nil)
    #expect(planUsagePage(onPlan.used(by: chat(own: "paid"))) == ModelsMadeUp.usagePage)
}

@MainActor private final class ModelRig {
    let acts = ActRig(capabilities: ["link", "models", "sessions", "chat_model"])
    lazy var model = ChatModel(
        session: SessionId(rawValue: "s1"), acts: acts.runner, loader: acts.link.loader,
        paid: { [acts] pick in
            acts.link.loader.modelSources.flatMap { self.isKept ? paidModel(pick, $0) : nil }
        })
    /// Whether the chat is kept on this Mac so far.
    var isKept = false

    /// Connects, with the models read as the chat's page reads them.
    func connect() async -> PipeFarEnd {
        let farEnd = await acts.link.connect()
        async let opened: Void = acts.link.loader.open(Calls.modelList, ModelListParams())
        let models = ModelsMadeUp.models([paid, local], main: "paid")
        await farEnd.write(resultLine(callNumber(await sentCall(farEnd)), models))
        await opened
        return farEnd
    }
}

private let isSet = SessionSetModelReturns(session: MadeUp.session("s1"), atPos: 5)

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1))) func aModelOfTheSettingsIsSetAtOnce() async {
    let rig = ModelRig()
    let farEnd = await rig.connect()
    rig.model.openList()
    rig.model.typed = "loc"
    async let pressed: Void = rig.model.pick(.named("local"), standard: "paid")
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.set_model"))
    #expect(params(line)["session"] == .string("s1"))
    #expect(params(line)["model"] == .string("local"))
    #expect(!rig.model.isListOpen && rig.model.typed.isEmpty)
    await farEnd.write(resultLine(callNumber(line), isSet))
    await pressed
    #expect(rig.model.set?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theMainModelLeavesTheChatWithNoneOfItsOwn() async {
    let rig = ModelRig()
    let farEnd = await rig.connect()
    async let pressed: Void = rig.model.pick(.named("paid"), standard: "paid")
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.set_model"))
    #expect((params(line)["model"] ?? .null) == .null)
    await farEnd.write(resultLine(callNumber(line), isSet))
    await pressed
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewModelIsInTheSettingsBeforeTheChatHasIt() async {
    let rig = ModelRig()
    let farEnd = await rig.connect()
    async let pressed: Void = rig.model.pick(.ofAccount("openai", "gpt"), standard: "paid")
    let first = await sentCall(farEnd)
    #expect(rig.model.own.adding.isGiving)
    #expect(first["method"] == .string("model.assign_from_provider"))
    #expect((params(first)["use"] ?? .null) == .null)
    #expect(params(first)["rev"] == .string("made-up-models-rev"))
    let added = ModelAssignFromProviderReturns(model: "gpt-2", atPos: 4)
    await farEnd.write(resultLine(callNumber(first), added))
    let second = await sentCall(farEnd)
    #expect(second["method"] == .string("session.set_model"))
    #expect(params(second)["model"] == .string("gpt-2"))
    await farEnd.write(resultLine(callNumber(second), isSet))
    await pressed
    // The page sees the same change, and does not set it twice: a press
    // would leave the act sending.
    await rig.model.own.added()
    #expect(rig.model.set?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewModelTheServiceRefusedLeavesTheChatAsItIs()
    async
{
    let rig = ModelRig()
    let farEnd = await rig.connect()
    async let pressed: Void = rig.model.pick(.onThisMac(.ollama, "new"), standard: "paid")
    let first = await sentCall(farEnd)
    #expect(first["method"] == .string("model.assign_from_app"))
    await farEnd.write(
        refusalLine(callNumber(first), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await pressed
    #expect(!rig.model.own.adding.isGiving)
    #expect(rig.model.set?.state == .ready)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPaidModelForAChatOnThisMacIsAskedAboutFirst() async
{
    let rig = ModelRig()
    rig.isKept = true
    let farEnd = await rig.connect()
    await rig.model.pick(.named("paid"), standard: "paid")
    #expect(rig.model.asked?.paid.model == RecordText("Made-Up Paid 2"))
    #expect(rig.model.set?.state == .ready)
    rig.model.keep()
    #expect(rig.model.asked == nil)
    // Nothing was sent by a press the owner took back.
    await rig.model.sendOut()
    #expect(rig.model.set?.state == .ready)
    await rig.model.pick(.named("paid"), standard: "paid")
    async let pressed: Void = rig.model.sendOut()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.set_model"))
    #expect(params(line)["send_out"] == .bool(true))
    #expect(rig.model.asked == nil)
    await farEnd.write(resultLine(callNumber(line), isSet))
    await pressed
}

@MainActor @Test(.timeLimit(.minutes(1))) func aYesIsForTheOnePickItWasGivenFor() async {
    let rig = ModelRig()
    rig.isKept = true
    let farEnd = await rig.connect()
    await rig.model.pick(.named("paid"), standard: "paid")
    async let sentOut: Void = rig.model.sendOut()
    await farEnd.write(
        refusalLine(callNumber(await sentCall(farEnd)), madeUpRefusal("run_open", kind: .conflict)))
    await sentOut
    async let pressed: Void = rig.model.pick(.named("local"), standard: "paid")
    let line = await sentCall(farEnd)
    #expect((params(line)["send_out"] ?? .null) == .null)
    await farEnd.write(resultLine(callNumber(line), isSet))
    await pressed
}
