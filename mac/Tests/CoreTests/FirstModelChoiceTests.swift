// The step of the set-up that asks for a model: the ways it offers, a download
// that starts and is used at once, and an account whose newest model becomes the
// main one.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let absent = Model(
    name: "local", label: "Made-Up Local 9B", onThisMac: true, priced: false, here: false,
    thinking: [])

private let suggested = SuggestedModel(
    short: "Made-Up", label: "Made-Up 9B", repo: "made-up/coming", file: "coming.gguf",
    name: "made-up/coming.gguf", sizeBytes: 6_000_000_000, here: false)

@MainActor private func ways(
    secrets: [Secret] = [], source: StepSource = .main, watcher: WatcherState = .serving
) -> ModelWays {
    modelWays(
        setModelsState(
            SetModelsInputs(
                state: watcher, facts: ModelsMadeUp.facts,
                models: .loaded(ModelsMadeUp.models([absent], main: "local")),
                providers: .loaded(
                    ModelProvidersReturns(
                        providers: [
                            ModelsMadeUp.plan(isSignedIn: secrets.contains { $0.name == "chatgpt" })
                        ], rev: ModelsMadeUp.rev, atPos: 2)),
                secrets: .loaded(
                    SecretListReturns(secrets: secrets, rev: ModelsMadeUp.rev, atPos: 2)),
                apps: .loading,
                downloads: .loaded(
                    ModelDownloadsReturns(downloads: [], rev: ModelsMadeUp.rev, atPos: 2)),
                tests: .loading),
            presses: SetModelsPresses(acts: nil, steps: nil, source: source)),
        state: watcher)
}

@MainActor @Test func aNewMacIsOfferedThePlanAndAKey() {
    #expect(
        ways()
            == ModelWays(
                isReady: true, offersPlan: true, companies: SettingsSecret.modelKeys,
                offersKey: true, couldNotRead: false, waiting: nil))
}

@MainActor @Test func whatIsThereAlreadyIsNotOffered() {
    let signedIn = ways(secrets: [
        Secret(name: "chatgpt", set: true), Secret(name: "openai", set: true),
    ])
    #expect(!signedIn.offersPlan)
    #expect(signedIn.companies == [.anthropic, .google, .openrouter])
}

@MainActor @Test func theTrialCopyIsOfferedNoKey() {
    #expect(!ways(source: .trial).offersKey)
}

@MainActor @Test func whileTheServiceStartsTheWaysAreDrawnAndWait() {
    let starting = modelWays(.loading, state: .starting)
    #expect(!starting.isReady)
    #expect(starting.offersPlan && starting.offersKey)
    #expect(starting.waiting == WatcherState.starting.controlsOffWords)
    // Linked, only the first answer is on its way.
    #expect(modelWays(.loading, state: .serving).waiting == nil)
    // What could not be read is said, but not while the service comes up.
    #expect(modelWays(.couldNotRead, state: .serving).couldNotRead)
    #expect(!modelWays(.couldNotRead, state: .starting).couldNotRead)
}

@MainActor private final class ChoiceRig {
    let acts = ActRig(capabilities: ["link", "models", "secrets"])
    /// How many times the step went on to the next one.
    var goneOn = 0
    let switches = AppSwitches(settings: SettingsTable())
    let steps: SettingsStepRig?
    lazy var presses = FirstModelChoice(
        acts: acts.runner, steps: steps?.runner, source: .main, loader: acts.link.loader,
        switches: switches, goOn: { [unowned self] in self.goneOn += 1 })

    init(steps: SettingsStepRig? = nil) { self.steps = steps }

    /// Holds a read as an open page does.
    func shows<Params: Codable & Sendable, Returns: Codable & Sendable>(
        _ call: Call<Params, Returns>, _ params: Params, _ answer: Returns, on farEnd: PipeFarEnd
    ) async {
        async let opened: Void = acts.link.loader.open(call, params)
        await answers(answer, on: farEnd)
        await opened
    }

    /// Answers the next call, and gives its method.
    @discardableResult
    func answers(_ answer: some Encodable, on farEnd: PipeFarEnd) async -> Json? {
        let line = await sentCall(farEnd)
        await farEnd.write(resultLine(callNumber(line), answer))
        return line["method"]
    }
}

private let before = ModelsMadeUp.models([absent], main: "local")

private func offering(_ models: [ProviderModel]) -> ModelProvidersReturns {
    ModelProvidersReturns(
        providers: [ModelsMadeUp.provider("openai", models)], rev: ModelsMadeUp.rev, atPos: 2)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theFirstAccountsNewestModelBecomesTheMainOne()
    async
{
    let rig = ChoiceRig()
    let farEnd = await rig.acts.link.connect()
    await rig.shows(Calls.modelList, ModelListParams(), before, on: farEnd)
    await rig.shows(Calls.modelProviders, ModelProvidersParams(), offering([]), on: farEnd)
    rig.presses.openKey([.openai])
    #expect(rig.presses.account?.choices == [.openai])
    async let added: Void = rig.presses.accountAdded("openai")
    // Read before there was a key, so both are read again.
    await rig.answers(before, on: farEnd)
    await rig.answers(offering(ModelsMadeUp.priced(2)), on: farEnd)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("model.assign_from_provider"))
    guard case .object(let params) = line["params"] else { return }
    #expect(params["use"] == .string("main"))
    #expect(params["name"] == .string("made-up-1"))
    #expect(rig.goneOn == 0)
    await farEnd.write(
        resultLine(callNumber(line), ModelAssignFromProviderReturns(model: "new", atPos: 4)))
    await added
    #expect(rig.presses.account == nil)
    #expect(rig.goneOn == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func thePlansNewestModelIsUsedOnceItIsAdded() async {
    let rig = ChoiceRig(steps: SettingsStepRig(output(#"{"ok": true}"# + "\n")))
    let farEnd = await rig.acts.link.connect()
    rig.presses.openKey([.openai])
    async let signedIn: Void = rig.presses.signInToPlan()
    let told = SecretTookReturns(
        secret: Secret(name: "chatgpt", set: true, works: true), atPos: 3)
    #expect(await rig.answers(told, on: farEnd) == .string("secret.took"))
    await signedIn
    // The key's form is closed, and the note about the plan is read first.
    #expect(rig.presses.account == nil)
    #expect(rig.presses.plan.stage == .welcome)
    #expect(rig.goneOn == 0)
    await rig.shows(Calls.modelList, ModelListParams(), before, on: farEnd)
    await rig.shows(
        Calls.modelProviders, ModelProvidersParams(),
        ModelProvidersReturns(
            providers: [ModelsMadeUp.plan()], rev: ModelsMadeUp.rev, atPos: 3), on: farEnd)
    rig.presses.plan.gotIt()
    async let added: Void = rig.presses.planAdded()
    await rig.answers(before, on: farEnd)
    await rig.answers(
        ModelProvidersReturns(
            providers: [ModelsMadeUp.plan()], rev: ModelsMadeUp.rev, atPos: 3), on: farEnd)
    let line = await sentCall(farEnd)
    guard case .object(let params) = line["params"] else { return }
    #expect(params["provider"] == .string("chatgpt"))
    #expect(params["name"] == .string("plan-1"))
    await farEnd.write(
        resultLine(callNumber(line), ModelAssignFromProviderReturns(model: "new", atPos: 4)))
    await added
    #expect(rig.goneOn == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAccountChosenHereTakesThePlaceOfAnotherModel()
    async
{
    let rig = ChoiceRig()
    let farEnd = await rig.acts.link.connect()
    let now = ModelsMadeUp.models([ModelsMadeUp.local], main: "local")
    await rig.shows(Calls.modelList, ModelListParams(), now, on: farEnd)
    await rig.shows(Calls.modelProviders, ModelProvidersParams(), offering([]), on: farEnd)
    async let added: Void = rig.presses.accountAdded("openai")
    await rig.answers(now, on: farEnd)
    await rig.answers(offering(ModelsMadeUp.priced(2)), on: farEnd)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("model.assign_from_provider"))
    await farEnd.write(
        resultLine(callNumber(line), ModelAssignFromProviderReturns(model: "new", atPos: 4)))
    await added
    #expect(rig.goneOn == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAccountWhoseModelWasRefusedCanBeTriedAgain() async
{
    let rig = ChoiceRig()
    let farEnd = await rig.acts.link.connect()
    await rig.shows(Calls.modelList, ModelListParams(), before, on: farEnd)
    await rig.shows(Calls.modelProviders, ModelProvidersParams(), offering([]), on: farEnd)
    async let added: Void = rig.presses.accountAdded("openai")
    await rig.answers(before, on: farEnd)
    await rig.answers(offering(ModelsMadeUp.priced(2)), on: farEnd)
    let line = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(line), madeUpRefusal("failed_try", kind: .conflict)))
    await added
    #expect(rig.goneOn == 0)
    #expect(!rig.presses.isBusy && !rig.presses.isSigningIn)
    #expect(rig.presses.unused == "openai")
    rig.presses.given()
    #expect(rig.presses.unused == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStepThatWasLeftMovesTheWindowNoMore() async {
    let rig = ChoiceRig()
    let farEnd = await rig.acts.link.connect()
    await rig.shows(Calls.modelList, ModelListParams(), before, on: farEnd)
    await rig.presses.leave()
    // The key's check ends after the owner left: no model is changed.
    await rig.presses.accountAdded("openai")
    async let used: Void = rig.presses.use(.named("paid"))
    await rig.answers(before, on: farEnd)
    await used
    rig.presses.given()
    #expect(rig.presses.uses.last == nil)
    #expect(rig.goneOn == 0)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aModelThatStartsToDownloadIsUsedAtOnce() async {
    let rig = ChoiceRig()
    let farEnd = await rig.acts.link.connect()
    await rig.shows(Calls.modelList, ModelListParams(), before, on: farEnd)
    async let taken: Void = rig.presses.take(suggested)
    let get = await sentCall(farEnd)
    #expect(get["method"] == .string("model.download"))
    #expect(rig.presses.isBusy)
    await farEnd.write(
        resultLine(callNumber(get), ModelDownloadReturns(name: "made-up/coming.gguf", atPos: 4)))
    // The download changed the settings, so they are read again first.
    #expect(await rig.answers(before, on: farEnd) == .string("model.list"))
    let use = await sentCall(farEnd)
    #expect(use["method"] == .string("model.assign_from_app"))
    guard case .object(let params) = use["params"] else { return }
    #expect(params["app"] == .string("lamplighter"))
    #expect(params["name"] == .string("made-up/coming.gguf"))
    await farEnd.write(
        resultLine(callNumber(use), ModelAssignFromAppReturns(model: "new", atPos: 5)))
    await taken
    #expect(rig.goneOn == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aDownloadTheServiceRefusedStaysOnThePage() async {
    let rig = ChoiceRig()
    let farEnd = await rig.acts.link.connect()
    async let taken: Void = rig.presses.take(suggested)
    let get = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(get), madeUpRefusal("not_enough_room", kind: .conflict)))
    await taken
    #expect(rig.goneOn == 0)
    #expect(rig.presses.uses.last == nil)
    #expect(!rig.presses.isBusy)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theModelThatIsTheMainOneAlreadyIsNotGivenAgain()
    async
{
    let rig = ChoiceRig()
    let farEnd = await rig.acts.link.connect()
    let now = ModelsMadeUp.models([ModelsMadeUp.local], main: "local")
    await rig.shows(Calls.modelList, ModelListParams(), now, on: farEnd)
    async let used: Void = rig.presses.use(.named("local"))
    await rig.answers(now, on: farEnd)
    await used
    #expect(rig.presses.uses.last == nil)
    #expect(rig.goneOn == 1)
}
