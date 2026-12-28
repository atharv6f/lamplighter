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

private func chat(own: String? = nil, isPrivate: Bool = false, _ more: [String: Json] = [:])
    -> Session
{
    var fields: [String: Json] = ["state": .string("idle"), "private": .bool(isPrivate)]
    if let own { fields["model"] = .string(own) }
    return MadeUp.session("s1", with: fields.merging(more) { $1 })
}

@Test func theMenuShowsTheMainModelAndTheChatsOwn() {
    let main = RecordText("Made-Up Paid 2")
    #expect(
        chatModelMenu(chat(), sources)
            == ChatModelMenu(
                standard: main, standardName: "paid", isMain: true, own: nil, canChange: true))
    #expect(chatModelMenu(chat(own: "other"), sources)?.own == RecordText("Made-Up Other 4B"))
    // The main model by its own name is no other model.
    #expect(chatModelMenu(chat(own: "paid"), sources)?.own == nil)
    // Nor is one the settings no longer name: the main model answers.
    #expect(chatModelMenu(chat(own: "gone"), sources)?.own == nil)
}

@Test func aPrivateChatShowsTheModelPrivateChatsUse() throws {
    let menu = try #require(chatModelMenu(chat(isPrivate: true), sources))
    #expect(menu.standardName == "local" && !menu.isMain)
    // A paid model of its own does not answer while it is private.
    #expect(chatModelMenu(chat(own: "paid", isPrivate: true), sources)?.own == nil)
    let own = chatModelMenu(chat(own: "other", isPrivate: true), sources)?.own
    #expect(own == RecordText("Made-Up Other 4B"))
}

@Test func theMenuIsDrawnOnlyWhereThereIsAChoice() {
    let one = ModelsMadeUp.sources(ModelsMadeUp.models([paid], main: "paid"))
    #expect(chatModelMenu(chat(), one) == nil)
    #expect(chatModelMenu(chat(["session_kind": .string("job")]), sources) == nil)
    #expect(chatModelMenu(chat(["state": .string("working")]), sources)?.canChange == false)
}

private func chat(_ more: [String: Json]) -> Session { chat(own: nil, isPrivate: false, more) }

@Test func theListTicksTheModelThatAnswersInTheChat() {
    let list = modelPickList(for: .main, from: sources.used(by: chat(own: "other")), typed: "")
    let ticked = list.groups.flatMap(\.rows).filter(\.isChosen).map(\.pick)
    #expect(ticked == [.named("other")])
}

@Test func theChatsOwnModelTakesTheMainOnesPlace() {
    let used = sources.used(by: chat(own: "other")).models
    #expect(used.main == "other" && used.backup == "local" && used.private == "other")
    let asBackup = sources.used(by: chat(own: "local")).models
    #expect(asBackup.main == "local" && asBackup.backup == nil)
    let isPaid = sources.used(by: chat(own: "paid")).models
    #expect(isPaid.private == "local")
}

@Test func theSwitchFollowsTheChatsOwnModel() {
    #expect(chatPrivateSwitch(chat(own: "other"), sources)?.isOn == false)
    let on = chat(own: "other", isPrivate: true)
    #expect(
        chatPrivateSwitch(on, sources)
            == ChatPrivateSwitch(
                isOn: true, canTurn: true, using: RecordText("Made-Up Other 4B"), isOwn: true))
}

@Test func aNewChatNamesTheModelItWillUse() throws {
    let main = try #require(
        startModel(own: nil, isPrivate: false, keptHere: false, typed: "", sources))
    #expect(main.model == RecordText("Made-Up Paid 2") && !main.onThisMac)
    #expect(main.standardName == "paid")
    let picked = try #require(
        startModel(own: "other", isPrivate: false, keptHere: false, typed: "", sources))
    #expect(picked.model == RecordText("Made-Up Other 4B") && picked.onThisMac)
    #expect(picked.standardName == "paid")
    #expect(ticked(picked) == [.named("other")])
}

@Test func aNewPrivateChatNamesAModelOnThisMac() throws {
    // A paid model that was picked before Private went on does not answer.
    let start = try #require(
        startModel(own: "paid", isPrivate: true, keptHere: false, typed: "", sources))
    #expect(start.model == RecordText("Made-Up Local 9B") && start.onThisMac)
    #expect(start.standardName == "local" && ticked(start) == [.named("local")])
    #expect(!start.list.groups.flatMap(\.rows).map(\.pick).contains(.named("paid")))
}

@Test func aNewChatNamesTheModelThatStandsInForOneAway() throws {
    let away = Model(
        name: "away", onThisMac: true, priced: false, up: false,
        downSince: Time(Date(timeIntervalSince1970: 1_796_824_320)))
    func start(own: String? = nil, isPrivate: Bool = false, keptHere: Bool = false) -> StartModel? {
        let models = ModelListReturns(
            models: [paid, away, other], routes: [:], main: "away", backup: "paid",
            private: "away", answersNow: "paid", privateNow: "other", movedUp: 0,
            rev: Rev(rawValue: "a"), atPos: 3)
        return startModel(
            own: own, isPrivate: isPrivate, keptHere: keptHere, typed: "",
            ModelsMadeUp.sources(models))
    }
    let plain = try #require(start())
    #expect(plain.model == RecordText("Made-Up Paid 2") && !plain.onThisMac)
    // The settings are as they were: the main model answers once it is back.
    #expect(plain.standardName == "away" && ticked(plain) == [.named("away")])
    // Work that stays on this Mac never names the paid one.
    for start in [start(isPrivate: true), start(keptHere: true)] {
        #expect(start?.model == RecordText("Made-Up Other 4B") && start?.onThisMac == true)
    }
    #expect(start(own: "other")?.model == RecordText("Made-Up Other 4B"))
}

private func ticked(_ start: StartModel) -> [ModelPick] {
    start.list.groups.flatMap(\.rows).filter(\.isChosen).map(\.pick)
}

@Test func aNewChatWithOneModelNamesNone() {
    let one = ModelsMadeUp.sources(ModelsMadeUp.models([paid], main: "paid"))
    #expect(startModel(own: nil, isPrivate: false, keptHere: false, typed: "", one) == nil)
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
        session: SessionId(rawValue: "s1"), acts: acts.runner, loader: acts.link.loader)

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

@MainActor @Test(.timeLimit(.minutes(1)), arguments: [true, false])
func theMainModelLeavesTheChatWithNoneOfItsOwn(fromList: Bool) async {
    let rig = ModelRig()
    let farEnd = await rig.connect()
    async let pressed: Void =
        fromList
        ? rig.model.pick(.named("paid"), standard: "paid") : rig.model.own.useStandard()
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

@MainActor @Test(.timeLimit(.minutes(1)))
func theMainModelIsAskedOnceTheChatHasNoneOfItsOwn() async {
    let rig = ModelRig()
    let farEnd = await rig.connect()
    let privacy = ChatPrivacy(
        session: SessionId(rawValue: "s1"), acts: rig.acts.runner,
        loader: rig.acts.link.loader, offer: { nil })
    let run = RunId(rawValue: "r1")
    async let refused: Void = privacy.useStandardModel(of: rig.model, for: run)
    let busy = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(busy), madeUpRefusal("run_open", kind: .conflict)))
    await refused
    #expect(privacy.again?.state == .ready)
    async let pressed: Void = privacy.useStandardModel(of: rig.model, for: run)
    let set = await sentCall(farEnd)
    #expect(set["method"] == .string("session.set_model"))
    await farEnd.write(resultLine(callNumber(set), isSet))
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("run.again"))
    #expect(params(again)["run"] == .string("r1"))
    await farEnd.write(
        resultLine(
            callNumber(again), RunAgainReturns(session: SessionId(rawValue: "s1"), atPos: 6)))
    await pressed
}
