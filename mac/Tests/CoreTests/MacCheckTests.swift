// The step that looks for a model: nothing is looked at before the owner says
// yes, and what is found is the model Lamplighter would use here.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let gigabyte = 1024 * 1024 * 1024
private let absent = Model(name: "local", onThisMac: true, priced: false, here: false, thinking: [])

private func model(_ name: String, _ bytes: Int? = 20_000_000_000, unfit: UnfitReason? = nil)
    -> AppModel
{
    AppModel(name: name, label: name, sizeBytes: bytes, unfit: unfit, canDelete: false)
}

private func looked(
    _ apps: [AppOnThisMac], memory: Int = 64,
    models: ModelListReturns = ModelsMadeUp.models([absent], main: "local"), asked: Bool = true
) -> MacCheckState {
    macCheckState(
        asked: asked, state: .serving,
        apps: .loaded(ModelOnAppsReturns(apps: apps, rev: ModelsMadeUp.rev, atPos: 2)),
        memory: .loaded(
            ModelSuggestReturns(
                memoryBytes: memory * gigabyte, leastMemoryBytes: 16 * gigabyte, suggested: nil,
                atPos: 2)),
        models: .loaded(models))
}

private func found(_ state: MacCheckState) -> FoundModel? {
    if case .found(let model) = state.stage { model } else { nil }
}

@Test func nothingIsSaidOfThisMacBeforeTheOwnerAsks() {
    let state = looked(
        [AppOnThisMac(app: .ollama, state: .ready, models: [model("Qwen4 35B")])], asked: false)
    #expect(state.stage == .asking)
    #expect(state.houses.map(\.app) == [.ollama, .lmStudio, .llamaCpp])
    #expect(state.houses.allSatisfy { $0.line == nil && !$0.isLit })
    #expect(state.foot == SetUpWords.whatIsChecked)
}

@Test func theModelThatIsHereIsNamedAndItsHouseLit() {
    let state = looked([AppOnThisMac(app: .ollama, state: .ready, models: [model("Qwen4 35B")])])
    #expect(
        state.stage
            == .found(
                FoundModel(short: RecordText("Qwen4"), pick: .onThisMac(.ollama, "Qwen4 35B"))))
    #expect(state.houses.map(\.isLit) == [true, false, false])
    #expect(
        state.houses.map(\.line) == [
            .model(RecordText("Qwen4 35B")), .words(SetUpWords.notInstalled),
            .words(SetUpWords.notInstalled),
        ])
    #expect(state.foot.text == "This Mac has 64 GB of memory, which is enough to run it.")
}

@Test func qwen4IsPickedBeforeALargerModelAndThenTheLargestThatFits() {
    func picked(_ models: [AppModel], memory: Int = 64) -> ModelPick? {
        found(
            looked([AppOnThisMac(app: .lmStudio, state: .ready, models: models)], memory: memory)
        )?.pick
    }
    let (small, large) = (model("Small 9B", 6_000_000_000), model("Large 70B", 45_000_000_000))
    let qwen = model("Qwen4 35B", 36_000_000_000)
    #expect(picked([large, qwen, small]) == .onThisMac(.lmStudio, "Qwen4 35B"))
    #expect(picked([small, large]) == .onThisMac(.lmStudio, "Large 70B"))
    // Neither the large one nor Qwen4 runs in 32 GB.
    #expect(picked([large, qwen, small], memory: 32) == .onThisMac(.lmStudio, "Small 9B"))
}

@Test func aModelTooWeakOrUnfitIsNotSuggestedAndIsStillNamed() {
    for poor in [model("Tiny 1B", 900_000_000), model("Plain 20B", unfit: .noTools)] {
        let state = looked([AppOnThisMac(app: .ollama, state: .ready, models: [poor])])
        #expect(state.stage == .nothing)
        #expect(state.houses[0].line == .model(RecordText(poor.name)))
        #expect(state.foot.text == "This Mac has 64 GB of memory.")
    }
}

@Test func anAppThatIsClosedIsAskedToBeOpened() {
    let closed = AppOnThisMac(app: .lmStudio, state: .closed, models: [])
    #expect(looked([closed]).stage == .unseen(.lmStudio, .closed))
    #expect(looked([closed]).houses[1].line == .words("Not open"))
    // Not once another app has a model to use.
    let open = AppOnThisMac(app: .ollama, state: .ready, models: [model("Qwen4 35B")])
    #expect(found(looked([closed, open])) != nil)
    #expect(looked([AppOnThisMac(app: .ollama, state: .ready, models: [])]).stage == .nothing)
}

@Test func aMainModelOnThisMacIsTheOneFound() {
    let main = Model(
        name: "mine", label: "Made-Up 9B", onThisMac: true, priced: false, here: true, up: true,
        thinking: [])
    let state = looked([], models: ModelsMadeUp.models([main], main: "mine"))
    #expect(
        state.stage == .found(FoundModel(short: RecordText("Made-Up"), pick: .named("mine"))))
}

@Test func whileItLooksAndWhenItCannotItSaysSo() {
    let list = ReadState<ModelListReturns>.loaded(ModelsMadeUp.models([absent]))
    func stage(_ apps: ReadState<ModelOnAppsReturns>, _ state: WatcherState = .serving)
        -> MacCheckStage
    {
        macCheckState(asked: true, state: state, apps: apps, memory: .loading, models: list).stage
    }
    #expect(stage(.loading) == .looking)
    #expect(stage(.failed(.noAnswer)) == .couldNotRead)
    // Right after "Get started" the service is still on its way, which is no
    // failure.
    #expect(stage(.failed(.notLinked), .starting) == .looking)
    #expect(stage(.failed(.notLinked), .notRunning(since: memoryDaysAgo(1))) == .couldNotRead)
}

@Test func aModelsNameIsShortenedToWhatComesBeforeItsSize() {
    #expect(shortModelName("Qwen4 35B") == "Qwen4")
    #expect(shortModelName("Muse Glimmer 1.5 30B Q4") == "Muse Glimmer 1.5")
    #expect(shortModelName("Made Up") == "Made Up")
    // A size alone is all the name it has.
    #expect(shortModelName("35B") == "35B")
}

@Test func anAppThatDoesNotSayWhatItHasIsNeverCalledClosedOrEmpty() {
    func looks(_ state: ModelAppState) -> MacCheckState {
        looked([AppOnThisMac(app: .llamaCpp, state: state, models: [])])
    }
    #expect(looks(.loading).stage == .unseen(.llamaCpp, .starting))
    #expect(looks(.needsToken).stage == .unseen(.llamaCpp, .needsToken))
    #expect(looks(.unreadable).stage == .unseen(.llamaCpp, .notReadable))
    #expect(looks(.needsToken).houses[2].line == .words("Needs a token"))
    #expect(WhyUnseen.starting.mayPass && !WhyUnseen.needsToken.mayPass)
    // The one that may still say it is spoken of first.
    let both = looked([
        AppOnThisMac(app: .ollama, state: .needsToken, models: []),
        AppOnThisMac(app: .lmStudio, state: .closed, models: []),
    ])
    #expect(both.stage == .unseen(.lmStudio, .closed))
}
