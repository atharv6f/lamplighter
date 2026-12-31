// The set-up's pages about models: when the rows can be pressed and where
// the way out goes, the first account's newest model made the main one at
// once, and a model on this Mac picked, downloaded and used.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let absent = Model(
    name: "local", label: "Made-Up Local 9B", onThisMac: true, priced: false, here: false,
    thinking: [])
private let account = Secret(name: "openai", set: true, works: true)

@MainActor private func models(
    _ models: ModelListReturns, secrets: [Secret] = [],
    apps: ReadState<ModelOnAppsReturns> = .loading, watcher: WatcherState = .serving,
    providers: [ModelProvider] = [], source: StepSource = .main
) -> SetModelsState {
    setModelsState(
        SetModelsInputs(
            state: watcher, facts: ModelsMadeUp.facts, models: .loaded(models),
            providers: .loaded(
                ModelProvidersReturns(providers: providers, rev: ModelsMadeUp.rev, atPos: 2)),
            secrets: .loaded(SecretListReturns(secrets: secrets, rev: ModelsMadeUp.rev, atPos: 2)),
            apps: apps, downloads: noDownloads, tests: .loading),
        presses: SetModelsPresses(acts: nil, steps: nil, source: source))
}

private let noDownloads = ReadState<ModelDownloadsReturns>.loaded(
    ModelDownloadsReturns(downloads: [], rev: ModelsMadeUp.rev, atPos: 2))

private func onApps(_ models: [AppModel]) -> ReadState<ModelOnAppsReturns> {
    .loaded(
        ModelOnAppsReturns(
            apps: [AppOnThisMac(app: .ollama, state: .ready, models: models)],
            rev: ModelsMadeUp.rev, atPos: 2))
}

private func appModel(_ name: String, unfit: UnfitReason? = nil) -> AppModel {
    AppModel(name: name, label: name, unfit: unfit, canDelete: false)
}

// The page that asks for a model.

@MainActor @Test func aNewMacIsAskedForAKeyOrAModelOnIt() {
    let state = setUpModelState(
        models(ModelsMadeUp.models([absent], main: "local")), state: .serving)
    #expect(
        state
            == SetUpModelState(
                title: SetUpWords.model, companies: SettingsSecret.modelKeys,
                offersPlan: false, offersKey: true, offersThisMac: true, isReady: true,
                waiting: nil, isNotRead: false, hasMain: false, wayOut: .notNow))
}

@MainActor @Test func aChatGptPlanIsOfferedUntilItIsThere() {
    func page(isSignedIn: Bool) -> SetUpModelState {
        setUpModelState(
            models(
                ModelsMadeUp.models([absent], main: "local"),
                secrets: [Secret(name: "chatgpt", set: isSignedIn)],
                providers: [ModelsMadeUp.plan(isSignedIn: isSignedIn)]), state: .serving)
    }
    #expect(page(isSignedIn: false).offersPlan)
    #expect(!page(isSignedIn: true).offersPlan)
    // Its row waits with the others while the service starts.
    #expect(setUpModelState(.loading, state: .starting).offersPlan)
}

@MainActor @Test func whileTheServiceStartsTheRowsWaitAndSayWhy() {
    let starting = setUpModelState(.loading, state: .starting)
    #expect(!starting.isReady)
    #expect(starting.offersKey && starting.offersThisMac)
    #expect(starting.waiting == WatcherState.starting.controlsOffWords)
    #expect(starting.wayOut == .notNow)
    // Linked, only the first answer is on its way.
    #expect(setUpModelState(.loading, state: .serving).waiting == nil)
    // Nothing can be read before the service is there, so only the wait is said.
    #expect(!setUpModelState(.couldNotRead, state: .starting).isNotRead)
    #expect(setUpModelState(.couldNotRead, state: .serving).isNotRead)
    // The install ended well and the service never ran: back to the press.
    let never = setUpModelState(.loading, state: .notSetUp(.neverRan))
    #expect(never.wayOut == .back(.welcome))
}

@MainActor @Test func withAMainModelItAsksOnlyForOneMoreAccount() {
    let listed = ModelsMadeUp.models([ModelsMadeUp.paid], main: "paid")
    let more = setUpModelState(models(listed, secrets: [account]), state: .serving)
    #expect(more.title == AccountAddWords.title)
    #expect(more.companies == [.anthropic, .google, .openrouter])
    #expect(!more.offersThisMac)
    #expect(more.wayOut == .back(.ready))
    #expect(more.hasMain)
    let every = SettingsSecret.modelKeys.map { Secret(name: $0.rawValue, set: true, works: true) }
    let onlySearch = setUpModelState(models(listed, secrets: every), state: .serving)
    #expect(onlySearch.offersKey && onlySearch.companies.isEmpty)
}

@MainActor @Test func theTrialCopyAsksForNoKey() {
    let listed = ModelsMadeUp.models([absent], main: "local")
    let trial = setUpModelState(models(listed, source: .trial), state: .serving)
    #expect(!trial.offersKey && trial.offersThisMac)
}

@Test func theWayOutSaysWhereItGoes() {
    #expect(SetUpWayOut.back(.ready).words == SetUpWords.back)
    #expect(SetUpWayOut.notNow.words == SetUpWords.notNow)
}

// The page of the models on this Mac.

@MainActor @Test func theFirstModelThatCanBeUsedIsPickedUntilTheOwnerPicks() {
    let apps = onApps([
        appModel("no-tools", unfit: .noTools), appModel("first"), appModel("second"),
    ])
    let listed = models(ModelsMadeUp.models([absent], main: "local"), apps: apps)
    func picked(_ pick: ModelPick?) -> ModelPick? {
        guard
            case .found(let rows, let picked) = setUpThisMacState(
                listed, apps: apps, downloads: noDownloads, picked: pick)
        else { return nil }
        // The model that was never downloaded is not on this Mac.
        #expect(rows.count == 3)
        #expect(rows[0].pick == nil && rows[0].why != nil)
        return picked
    }
    #expect(picked(nil) == .onThisMac(.ollama, "first"))
    #expect(picked(.onThisMac(.ollama, "second")) == .onThisMac(.ollama, "second"))
    // One that went away since is no longer picked.
    #expect(picked(.onThisMac(.ollama, "gone")) == .onThisMac(.ollama, "first"))
}

@MainActor @Test func theSearchShowsOnlyOnceNoModelIsKnownToBeHere() {
    let none = onApps([])
    let listed = models(ModelsMadeUp.models([absent], main: "local"), apps: none)
    #expect(
        setUpThisMacState(listed, apps: none, downloads: noDownloads, picked: nil) == .noneFound)
    #expect(
        setUpThisMacState(listed, apps: .loading, downloads: noDownloads, picked: nil) == .looking)
    #expect(setUpThisMacState(listed, apps: none, downloads: .loading, picked: nil) == .looking)
    #expect(
        setUpThisMacState(.loading, apps: none, downloads: noDownloads, picked: nil) == .looking)
    #expect(
        setUpThisMacState(listed, apps: .failed(.noAnswer), downloads: noDownloads, picked: nil)
            == .couldNotRead)
    #expect(
        setUpThisMacState(listed, apps: none, downloads: .failed(.noAnswer), picked: nil)
            == .couldNotRead)
    #expect(
        setUpThisMacState(.couldNotRead, apps: none, downloads: noDownloads, picked: nil)
            == .couldNotRead)
}

// The presses.

@MainActor private final class ModelsRig {
    let acts = ActRig(capabilities: ["link", "models", "secrets"])
    let navigation = Navigation(top: .setUp(.model))
    let switches = AppSwitches(settings: SettingsTable())
    let steps: SettingsStepRig?
    lazy var presses = SetUpModels(
        acts: acts.runner, steps: steps?.runner, source: .main, loader: acts.link.loader,
        navigation: navigation, switches: switches)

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
    let rig = ModelsRig()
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
    #expect(rig.navigation.current == .setUp(.model))
    await farEnd.write(
        resultLine(callNumber(line), ModelAssignFromProviderReturns(model: "new", atPos: 4)))
    await added
    #expect(rig.presses.account == nil)
    #expect(rig.navigation.current == .setUp(.ready))
}

@MainActor @Test(.timeLimit(.minutes(1))) func thePlansNewestModelIsUsedOnceItIsAdded() async {
    let rig = ModelsRig(steps: SettingsStepRig(output(#"{"ok": true}"# + "\n")))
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
    #expect(rig.navigation.current == .setUp(.model))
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
    #expect(rig.navigation.current == .setUp(.ready))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAccountAddedLaterChangesNoModel() async {
    let rig = ModelsRig()
    let farEnd = await rig.acts.link.connect()
    let now = ModelsMadeUp.models([ModelsMadeUp.paid], main: "paid")
    await rig.shows(Calls.modelList, ModelListParams(), now, on: farEnd)
    await rig.shows(Calls.modelProviders, ModelProvidersParams(), offering([]), on: farEnd)
    async let added: Void = rig.presses.accountAdded("openai")
    await rig.answers(now, on: farEnd)
    await rig.answers(offering(ModelsMadeUp.priced(2)), on: farEnd)
    await added
    #expect(rig.presses.uses.last == nil)
    #expect(rig.navigation.current == .setUp(.ready))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aModelTheServiceRefusedStaysOnThePage() async {
    let rig = ModelsRig()
    rig.presses.openThisMac()
    #expect(rig.navigation.current == .setUp(.onThisMac))
    let farEnd = await rig.acts.link.connect()
    await rig.shows(Calls.modelList, ModelListParams(), before, on: farEnd)
    async let used: Void = rig.presses.use(.onThisMac(.ollama, "first"))
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("model.assign_from_app"))
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await used
    #expect(!rig.presses.uses.isGiven)
    #expect(rig.navigation.current == .setUp(.onThisMac))
    // A card's second press ends in the same place as a first one.
    rig.presses.given()
    #expect(rig.navigation.current == .setUp(.ready))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theModelThatStartsToDownloadIsPicked() async {
    let rig = ModelsRig()
    let farEnd = await rig.acts.link.connect()
    rig.presses.pick(.onThisMac(.ollama, "first"))
    #expect(rig.presses.picked == .onThisMac(.ollama, "first"))
    rig.presses.openSearch()
    #expect(rig.presses.isSearching)
    let row = ModelAddRow(
        name: RecordText("Made-Up 35B"), size: "20 GB", why: nil, repo: "made-up/coming",
        file: "coming.gguf")
    async let started = rig.presses.search.get(row)
    await rig.answers(ModelDownloadReturns(name: "made-up/coming.gguf", atPos: 4), on: farEnd)
    #expect(await started)
    rig.presses.downloadStarted()
    #expect(!rig.presses.isSearching)
    #expect(rig.presses.picked == .onThisMac(.lamplighter, "made-up/coming.gguf"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theFileTheOwnerAddsIsPickedOnceTheListIsReadAgain()
    async
{
    let rig = ModelsRig(
        steps: SettingsStepRig(output(#"{"ok": true, "name": "/kept/made.gguf"}"# + "\n")))
    let farEnd = await rig.acts.link.connect()
    let none = ModelOnAppsReturns(apps: [], rev: ModelsMadeUp.rev, atPos: 2)
    await rig.shows(Calls.modelOnApps, ModelOnAppsParams(), none, on: farEnd)
    rig.presses.openSearch()
    #expect(await rig.presses.search.add(file: "/made/up.gguf"))
    async let added: Void = rig.presses.fileAdded()
    #expect(await rig.answers(none, on: farEnd) == .string("model.on_apps"))
    await added
    #expect(!rig.presses.isSearching)
    #expect(rig.presses.picked == .onThisMac(.lamplighter, "/kept/made.gguf"))
}

@MainActor @Test func aModelThatAnswersAlreadyEndsTheChoice() {
    let rig = ModelsRig()
    // Not under a key the owner is typing.
    rig.presses.openKey([.openai])
    rig.presses.modelFound()
    #expect(rig.navigation.current == .setUp(.model))
    rig.presses.leaveThisMac()
    rig.presses.leave(.back(.model))
    rig.presses.modelFound()
    #expect(rig.navigation.current == .setUp(.ready))
    // Nor when one more account is what they came for.
    rig.presses.addAnother()
    rig.presses.modelFound()
    #expect(rig.navigation.current == .setUp(.model))
    rig.presses.leave(.back(.ready))
    rig.presses.leaveThisMac()
    rig.presses.modelFound()
    #expect(rig.navigation.current == .setUp(.ready))
}

@MainActor @Test func eachOtherPressOpensItsPage() {
    let rig = ModelsRig()
    rig.presses.openKey([.openai])
    rig.presses.openThisMac()
    // The form does not wait open behind another page.
    #expect(rig.presses.account == nil)
    rig.presses.openSearch()
    rig.presses.closeSearch()
    #expect(!rig.presses.isSearching)
    rig.presses.leaveThisMac()
    #expect(rig.navigation.current == .setUp(.model))
    rig.presses.openKey([.openai])
    rig.presses.leave(.back(.ready))
    #expect(rig.presses.account == nil)
    #expect(rig.navigation.current == .setUp(.ready))
    rig.presses.addAnother()
    #expect(rig.navigation.current == .setUp(.model))
    rig.presses.leave(.notNow)
    #expect(rig.navigation.current == .home)
    rig.presses.addAnother()
    rig.presses.startChat()
    #expect(rig.navigation.current == .home)
}
