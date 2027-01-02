// The menu beside the send button: what it shows for a chat and for one not
// yet started, and the acts its presses send.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let paid = ModelsMadeUp.paid
private let local = ModelsMadeUp.local
private let other = ModelsMadeUp.other
private let normal = HowAnswered(thinking: .normal, answers: .normal)

private let sources = ModelsMadeUp.sources(
    ModelsMadeUp.models([paid, local, other], main: "paid", backup: "local", forPrivate: "local"))

private func menu(
    own: String? = nil, how: HowAnswered = normal, defaults: HowAnswered? = normal,
    from sources: ModelSources = sources, typed: String = ""
) -> AnswerMenu? {
    answerMenu(
        AnswerMenuInputs(
            sources: sources, used: sources.used(own: own), how: how, defaults: defaults,
            typed: typed))
}

private func picks(_ menu: AnswerMenu?) -> [ModelPick] {
    menu?.list?.groups.flatMap(\.rows).map(\.pick) ?? []
}

@Test func theMenuNamesTheModelThatAnswers() throws {
    let main = try #require(menu())
    #expect(main.model == RecordText("Made-Up Paid 2") && main.standardName == "paid")
    let own = try #require(menu(own: "other"))
    #expect(own.model == RecordText("Made-Up Other 4B") && own.standardName == "paid")
    let chosen = own.list?.groups.flatMap(\.rows).filter(\.isChosen).map(\.pick)
    #expect(chosen == [.named("other")])
    // One the settings no longer name: the main model answers.
    #expect(menu(own: "gone")?.model == RecordText("Made-Up Paid 2"))
    // With no model there is nothing to say.
    #expect(menu(from: ModelsMadeUp.sources(ModelsMadeUp.models([]))) == nil)
}

@Test func aModelThatIsNotThereIsNotNamed() throws {
    // As set-up leaves the settings when the owner skips the choice.
    let absent = Model(
        name: "absent", onThisMac: true, priced: false, here: false, thinking: [])
    func menu(_ models: [Model], coming: DownloadState? = nil) -> AnswerMenu? {
        let sources = ModelsMadeUp.sources(
            ModelsMadeUp.models(models, main: "absent"),
            downloads: coming.map { [ModelsMadeUp.download($0, model: "absent")] } ?? [])
        return CoreTests.menu(from: sources)
    }
    #expect(menu([absent]) == nil)
    // Another can be picked in its place.
    let choosing = try #require(menu([absent, other]))
    #expect(choosing.model == nil && picks(choosing).contains(.named("other")))
    // One on its way is named, and one whose download failed is not.
    #expect(menu([absent], coming: .downloading)?.model == modelShown(absent))
    #expect(menu([absent], coming: .failed) == nil)
}

@Test func aNewChatNamesTheModelThatStandsInForOneAway() throws {
    let away = Model(
        name: "away", onThisMac: true, priced: false, up: false,
        downSince: Time(Date(timeIntervalSince1970: 1_796_824_320)), thinking: [])
    let sources = ModelsMadeUp.sources(
        ModelListReturns(
            models: [paid, away, local, other], routes: [:], main: "away", backup: "paid",
            private: "away", answersNow: "other", privateNow: "local", movedUp: 0,
            rev: Rev(rawValue: "a"), atPos: 3))
    func start(own: String? = nil, keptHere: Bool = false) -> AnswerMenu? {
        let used = sources.used(own: own)
        return answerMenu(
            AnswerMenuInputs(
                sources: sources, used: used,
                standIn: sources.standIn(for: used.models.main, keptHere: keptHere),
                how: normal, defaults: normal))
    }
    let plain = try #require(start())
    #expect(plain.model == RecordText("Made-Up Other 4B"))
    // The settings are as they were: the main model answers once it is back.
    let ticked = plain.list?.groups.flatMap(\.rows).filter(\.isChosen).map(\.pick)
    #expect(plain.standardName == "away" && ticked == [.named("away")])
    #expect(plain.forNewChats == nil)
    #expect(start(keptHere: true)?.model == modelShown(local))
    #expect(start(own: "paid")?.model == RecordText("Made-Up Paid 2"))
}

@Test func theModelsMostUsedComeFirstAndSayWhichAreOnThisMac() throws {
    #expect(picks(menu()) == [.named("paid"), .named("local"), .named("other")])
    let groups = try #require(menu()?.list?.groups)
    let here = AccountTitle.words(ModelPickWords.onThisMac)
    #expect(groups.map(\.title) == [nil, here])
    #expect(groups[0].rows.map(\.place) == [nil, here])
    #expect(picks(menu(typed: "other")) == [.named("other")])
}

/// Eight models of one account, which the settings name "m1" to "m8", and
/// eight more of another, which they do not name.
private let sixteen = ModelsMadeUp.sources(
    ModelsMadeUp.models(
        (1...8).map {
            Model(
                name: "m\($0)", label: "Made-Up \($0)", onThisMac: false, priced: true,
                keySet: $0 != 5, thinking: [])
        }, main: "m1", backup: "m2"),
    providers: [
        ModelsMadeUp.provider(
            "anthropic",
            (1...8).map {
                ProviderModel(
                    name: "made-up-\($0)", label: "Made-Up \($0)", window: 200_000, model: "m\($0)")
            }),
        ModelsMadeUp.provider("openai", ModelsMadeUp.priced(8)),
    ])

@Test func everyModelOfEachAccountIsUnderTheOnesMostUsed() {
    func menu(_ mostUsed: [String], chosen: String = "m1") -> [[ModelPick]] {
        answerModels(chosen: chosen, mostUsed: mostUsed, sixteen).groups
            .map { $0.rows.map(\.pick) }
    }
    func named(_ numbers: [Int]) -> [ModelPick] { numbers.map { .named("m\($0)") } }
    let openAi = (1...8).map { ModelPick.ofAccount("openai", "made-up-\($0)") }
    // With no chats yet, the main model and its backup are on top.
    #expect(menu([]) == [named([1, 2]), named([3, 4, 5, 6, 7, 8]), openAi])
    // Five at most, and none is there twice.
    #expect(
        menu(["m8", "m7", "m1", "m6", "m4", "m3"])
            == [named([8, 7, 1, 6, 4]), named([2, 3, 5]), openAi])
    // One with no key would not answer, and one that is gone is no model.
    #expect(menu(["m5", "gone"]) == menu([]))
    // The one in use is ticked where it stands.
    let rows = answerModels(chosen: "m7", mostUsed: [], sixteen).groups[1].rows
    #expect(rows.filter(\.isChosen).map(\.pick) == named([7]))
}

@Test func aModelThatNoAccountOffersIsStillThere() {
    let sources = ModelsMadeUp.sources(
        sixteen.models, providers: [ModelsMadeUp.provider("openai", ModelsMadeUp.priced(1))])
    let groups = answerModels(chosen: "m5", mostUsed: ["m1"], sources).groups
    #expect(
        groups[0].rows.map(\.pick)
            == ["m1", "m2", "m3", "m4", "m5", "m6", "m7", "m8"].map(ModelPick.named))
    #expect(groups.count == 2)
}

@Test func theMostUsedModelIsTheOneThatAnswersMostChats() {
    func chat(_ id: String, _ model: String?, kind: String = "chat") -> Session {
        MadeUp.session(
            id, with: ["session_kind": .string(kind), "model": model.map(Json.string) ?? .null])
    }
    let chats = [
        chat("a", "other"), chat("b", "other"), chat("c", nil), chat("d", nil), chat("e", nil),
        chat("f", "local"),
        // One the settings no longer name: the main model answers there.
        chat("g", "gone"),
        chat("h", "local", kind: "job"), chat("i", "local", kind: "job"),
    ]
    #expect(mostUsedModels(chats, sources) == ["paid", "other", "local"])
    // The chat whose menu is open is not counted.
    #expect(
        mostUsedModels(chats, sources, besides: SessionId(rawValue: "f")) == ["paid", "other"])
    #expect(mostUsedModels([], sources).isEmpty)
}

@Test func twoModelsOfOneNameSayWhoseTheyAre() {
    let twin = Model(
        name: "twin", label: "Made-Up Paid 2", onThisMac: false, priced: true, keySet: true,
        thinking: [])
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models([paid, twin], main: "paid"),
        providers: [("openai", "paid"), ("anthropic", "twin")].map { account, name in
            ModelsMadeUp.provider(
                account,
                [ProviderModel(name: name, label: "Made-Up Paid 2", window: 200_000, model: name)])
        })
    let rows = answerModels(chosen: "paid", mostUsed: ["paid", "twin"], sources).groups.flatMap(
        \.rows)
    #expect(rows.map(\.place) == [.words("OpenAI"), .words("Anthropic")])
}

@Test func aModelOffersTheLevelsItHas() {
    #expect(menu()?.levels == [.quick, .normal, .deep, .max])
    #expect(menu(own: "local")?.levels == [])
    // A level a newer service has is not drawn: there are no words for it.
    let newer = Model(
        name: "newer", onThisMac: false, priced: true, keySet: true,
        thinking: [.normal, Thinking(rawValue: "made-up")])
    let sources = ModelsMadeUp.sources(ModelsMadeUp.models([newer], main: "newer"))
    #expect(menu(from: sources)?.levels == [.normal])
}

@Test(arguments: [
    (Thinking.max, [Thinking.normal, .deep], Thinking.deep),
    (.max, [.quick, .normal], .normal),
    (.quick, [.normal, .deep], .normal),
    (.deep, [.quick, .normal], .normal),
    (.deep, [.normal, .deep], .deep),
])
func theNearestLevelUnderStandsInForAMissingOne(
    asked: Thinking, levels: [Thinking], used: Thinking
) {
    #expect(thinkingUsed(asked, by: levels) == used)
}

@Test func newChatsAreGivenOnlyWhatIsNotSoAlready() {
    #expect(menu()?.forNewChats == nil)
    #expect(
        menu(own: "other")?.forNewChats == ForNewChats(model: "other", thinking: nil, answers: nil))
    // What the owner asked for, also where this model has no such level.
    let deep = HowAnswered(thinking: .deep, answers: .short)
    #expect(
        menu(own: "local", how: deep)?.forNewChats
            == ForNewChats(model: "local", thinking: .deep, answers: .short))
    #expect(menu(how: deep, defaults: deep)?.forNewChats == nil)
    // Before the settings came there is nothing to compare with.
    #expect(menu(how: deep, defaults: nil)?.forNewChats == nil)
}

@Test func aSessionThatTakesNoModelHasNoList() {
    var inputs = AnswerMenuInputs(sources: sources, used: sources, how: normal, defaults: normal)
    inputs.takesModel = false
    #expect(answerMenu(inputs)?.list == nil)
    #expect(answerMenu(inputs)?.levels.isEmpty == false)
}

@MainActor private final class AnsweringRig {
    let acts = ActRig(capabilities: ["link", "models", "sessions", "chat_model", "settings"])
    lazy var answering = ChatAnswering(session: SessionId(rawValue: "s1"), acts: acts.runner)
}

private let isSet = SessionSetAnsweringReturns(session: MadeUp.session("s1"), atPos: 5)

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLevelShowsAtOnceAndIsSent() async {
    let rig = AnsweringRig()
    let farEnd = await rig.acts.link.connect()
    async let pressed: Void = rig.answering.think(.deep)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.set_answering"))
    #expect(params(line)["thinking"] == .string("deep"))
    #expect((params(line)["answers"] ?? .null) == .null)
    #expect(rig.answering.picked == HowPicked(thinking: .deep))
    await farEnd.write(resultLine(callNumber(line), isSet))
    await pressed
    // It is held until the chat's record says the same.
    rig.answering.recorded(normal)
    #expect(rig.answering.picked.thinking == .deep)
    rig.answering.recorded(HowAnswered(thinking: .deep, answers: .normal))
    #expect(rig.answering.picked == HowPicked())
}

@MainActor @Test(.timeLimit(.minutes(1))) func quickPressesGoInOrderAndTheLastOneHolds() async {
    let rig = AnsweringRig()
    let farEnd = await rig.acts.link.connect()
    async let first: Void = rig.answering.think(.deep)
    let one = await sentCall(farEnd)
    // Both are pressed before the first has its answer.
    await rig.answering.think(.max)
    await rig.answering.answer(.short)
    await farEnd.write(resultLine(callNumber(one), isSet))
    let two = await sentCall(farEnd)
    #expect(params(two)["thinking"] == .string("max"))
    #expect(params(two)["answers"] == .string("short"))
    await farEnd.write(resultLine(callNumber(two), isSet))
    await first
    #expect(rig.answering.set?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRecordBeforeTheAnswerSendsNoMore() async {
    let rig = AnsweringRig()
    let farEnd = await rig.acts.link.connect()
    async let pressed: Void = rig.answering.think(.deep)
    let line = await sentCall(farEnd)
    rig.answering.recorded(HowAnswered(thinking: .deep, answers: .normal))
    await farEnd.write(resultLine(callNumber(line), isSet))
    // Another call would wait here for an answer.
    await pressed
    #expect(rig.answering.set?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedLevelIsTakenBack() async {
    let rig = AnsweringRig()
    let farEnd = await rig.acts.link.connect()
    async let pressed: Void = rig.answering.think(.deep)
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("no_such", kind: .conflict)))
    await pressed
    #expect(rig.answering.picked == HowPicked())
}

@MainActor @Test(.timeLimit(.minutes(1))) func newChatsGetTheModelThenHowItAnswers() async {
    let rig = AnsweringRig()
    let loader = rig.acts.link.loader
    let farEnd = await rig.acts.link.connect()
    async let models: Void = loader.open(Calls.modelList, ModelListParams())
    let list = ModelsMadeUp.models([paid, local], main: "paid")
    await farEnd.write(resultLine(callNumber(await sentCall(farEnd)), list))
    await models
    async let settings: Void = loader.open(Calls.settingsGet, SettingsGetParams())
    let held = OwnerSettings(
        defaultMode: .auto, defaultThinking: .normal, defaultAnswers: .normal,
        noticesToPhone: false, traceViewerUp: false, dayFollowsZone: true)
    let rev = Rev(rawValue: "made-up-settings-rev")
    await farEnd.write(
        resultLine(
            callNumber(await sentCall(farEnd)),
            SettingsGetReturns(settings: held, rev: rev, atPos: 2)))
    await settings
    #expect(loader.newChatsAnswered == normal)
    let presses = NewChatsPresses(acts: rig.acts.runner, loader: loader)
    async let pressed: Void = presses.use(
        ForNewChats(model: "local", thinking: .deep, answers: nil))
    let first = await sentCall(farEnd)
    #expect(first["method"] == .string("model.assign"))
    #expect(params(first)["use"] == .string("main"))
    #expect(params(first)["model"] == .string("local"))
    await farEnd.write(resultLine(callNumber(first), ModelAssignReturns(atPos: 3)))
    let second = await sentCall(farEnd)
    #expect(second["method"] == .string("settings.set"))
    #expect(params(second)["default_thinking"] == .string("deep"))
    #expect((params(second)["default_answers"] ?? .null) == .null)
    #expect(params(second)["rev"] == .string("made-up-settings-rev"))
    await farEnd.write(
        resultLine(callNumber(second), SettingsSetReturns(settings: held, atPos: 4)))
    await pressed
    #expect(presses.how?.state == .done)
}

@MainActor @Test func aNewChatHoldsWhatWasPickedForIt() {
    let rig = AnsweringRig()
    let start = HomeStart(acts: rig.acts.runner, navigation: Navigation())
    let answering = NewChatAnswering(
        start: start, acts: rig.acts.runner, loader: rig.acts.link.loader)
    answering.think(.quick)
    answering.answer(.explain)
    #expect(start.how == HowPicked(thinking: .quick, answers: .explain))
}
