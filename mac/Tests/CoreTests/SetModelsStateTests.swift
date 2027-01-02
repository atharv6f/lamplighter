// The models page as one value: the main model and when a backup is worth a
// row, the accounts and what a refused key says, and each model on this Mac
// with what can be done with it.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let account = Secret(name: "anthropic", set: true, works: true)

@MainActor private func state(
    _ models: ModelListReturns, secrets: [Secret] = [], providers: [ModelProvider] = [],
    apps: ReadState<ModelOnAppsReturns> = .loading, downloads: [ModelDownload] = [],
    tests: [LocalModelTest] = [], watcher: WatcherState = .serving,
    presses: SetModelsPresses? = nil
) -> SetModelsState {
    setModelsState(
        SetModelsInputs(
            state: watcher, facts: ModelsMadeUp.facts, models: .loaded(models),
            providers: .loaded(
                ModelProvidersReturns(providers: providers, rev: ModelsMadeUp.rev, atPos: 2)),
            secrets: .loaded(
                SecretListReturns(secrets: secrets, rev: ModelsMadeUp.rev, atPos: 2)),
            apps: apps,
            downloads: .loaded(
                ModelDownloadsReturns(downloads: downloads, rev: ModelsMadeUp.rev, atPos: 2)),
            tests: ModelsMadeUp.tests(tests)),
        presses: presses ?? SetModelsPresses(acts: nil, steps: nil, source: .main))
}

private func listed(_ state: SetModelsState) throws -> SetModelsListed {
    guard case .listed(let listed) = state else {
        throw NotListed(state: state)
    }
    return listed
}

private struct NotListed: Error {
    let state: SetModelsState
}

private func onApps(_ models: [AppModel], _ app: ModelApp = .lamplighter)
    -> ReadState<ModelOnAppsReturns>
{
    .loaded(
        ModelOnAppsReturns(
            apps: [AppOnThisMac(app: app, state: .ready, models: models)], rev: ModelsMadeUp.rev,
            atPos: 2))
}

@MainActor @Test func aBackupHasARowOnlyWithAnAccountOrWhenOneIsSet() throws {
    let models = ModelsMadeUp.models([ModelsMadeUp.local], main: "local")
    let alone = try listed(state(models))
    #expect(alone.main == SetModelsUse(name: RecordText("Made-Up Local 9B"), progress: nil))
    #expect(alone.backup == nil)
    #expect(alone.accounts.isEmpty)
    #expect(alone.canAdd == SettingsSecret.modelKeys)
    let withAccount = try listed(state(models, secrets: [account]))
    #expect(withAccount.backup == SetModelsUse(name: nil, progress: nil))
    #expect(withAccount.canAdd == [.openai, .google, .openrouter])
    let kept = try listed(
        state(ModelsMadeUp.models([ModelsMadeUp.local], main: nil, backup: "local")))
    #expect(kept.backup?.name == RecordText("Made-Up Local 9B"))
}

@MainActor @Test func aModelWhoseAccountHasNoKeyReadsAsNone() throws {
    let noKey = Model(
        name: "paid", label: "Made-Up Paid 2", onThisMac: false, priced: true, keySet: false,
        thinking: [])
    #expect(try listed(state(ModelsMadeUp.models([noKey], main: "paid"))).main.name == nil)
    #expect(
        try listed(state(ModelsMadeUp.models([ModelsMadeUp.paid], main: "paid"))).main.name
            == RecordText("Made-Up Paid 2"))
}

@MainActor @Test func aModelThatWasNeverDownloadedIsNotOnThisMac() throws {
    let absent = Model(name: "local", onThisMac: true, priced: false, here: false, thinking: [])
    let page = try listed(state(ModelsMadeUp.models([absent], main: "local")))
    #expect(page.main.name == nil)
    #expect(page.onThisMac.isEmpty)
}

@MainActor @Test func anAccountIsAKeyInTheKeychainAndSaysWhenItWasRefused() throws {
    let page = try listed(
        state(
            ModelsMadeUp.models([ModelsMadeUp.local], main: "local"),
            secrets: [
                Secret(name: "openai", set: true, works: false),
                Secret(name: "anthropic", set: true), Secret(name: "openrouter", set: false),
                Secret(name: "telegram", set: true),
            ]))
    #expect(page.accounts.map(\.name) == ["anthropic", "openai"])
    #expect(page.accounts.map(\.title) == [.words("Anthropic"), .words("OpenAI")])
    #expect(page.accounts.map(\.isRejected) == [false, true])
    #expect(page.accounts.map(\.remove) == [.drawn(.atRest), .drawn(.atRest)])
}

@MainActor @Test func anAccountTheAppHasNoNameForIsNamedByTheService() throws {
    let every = SettingsSecret.modelKeys.map { Secret(name: $0.rawValue, set: true) }
    let added = Secret(name: "made_up_models", set: true, works: false)
    let page = try listed(
        state(
            ModelsMadeUp.models([ModelsMadeUp.local], main: "local"),
            secrets: every + [added],
            providers: [ModelsMadeUp.provider("made_up_models", ModelsMadeUp.priced(1))]))
    #expect(page.accounts.last?.name == "made_up_models")
    #expect(page.accounts.last?.title == .record(RecordText("made_up_models")))
    #expect(page.accounts.last?.isRejected == true)
    // The search is there after every company was added.
    #expect(page.canAdd.isEmpty && page.addAccount)
}

@MainActor @Test func aChatGptPlanIsAnAccountOnceSignedInAndOfferedUntilThen() throws {
    let models = ModelsMadeUp.models([ModelsMadeUp.local], main: "local")
    let kept = Secret(name: "chatgpt", set: true, works: true)
    let before = try listed(
        state(
            models, secrets: [Secret(name: "chatgpt", set: false)],
            providers: [ModelsMadeUp.plan(isSignedIn: false)]))
    #expect(before.accounts.isEmpty && before.offersPlan)
    let signedIn = try listed(
        state(models, secrets: [kept, account], providers: [ModelsMadeUp.plan()]))
    #expect(!signedIn.offersPlan)
    #expect(signedIn.accounts.map(\.name) == ["anthropic", "chatgpt"])
    #expect(signedIn.accounts.map(\.isPlan) == [false, true])
    #expect(signedIn.accounts[1].title == .words("OpenAI"))
    #expect(!signedIn.accounts[1].isRejected)
    // The sign-in is still in the Keychain, and OpenAI has ended it.
    let ended = try listed(
        state(models, secrets: [kept], providers: [ModelsMadeUp.plan(isSignedIn: false)]))
    #expect(ended.accounts.map(\.isRejected) == [true])
    #expect(ended.offersPlan)
}

@MainActor @Test func aServiceThatKnowsNoPlanOffersNone() throws {
    let models = ModelsMadeUp.models([ModelsMadeUp.local], main: "local")
    let page = try listed(state(models, secrets: [Secret(name: "chatgpt", set: true)]))
    #expect(!page.offersPlan && page.accounts.isEmpty)
    let trial = try listed(
        state(
            models, providers: [ModelsMadeUp.plan(isSignedIn: false)],
            presses: SetModelsPresses(acts: nil, steps: nil, source: .trial)))
    #expect(!trial.offersPlan)
}

@MainActor @Test func theTrialCopyAddsNoAccount() throws {
    let trial = SetModelsPresses(acts: nil, steps: nil, source: .trial)
    let page = try listed(
        state(
            ModelsMadeUp.models([ModelsMadeUp.local], main: "local"), secrets: [account],
            presses: trial))
    #expect(!page.addAccount)
    #expect(page.accounts.map(\.remove) == [.leftOut])
}

@MainActor @Test func aModelOnThisMacSaysWhatRunsItOrWhyItCannotBeUsed() throws {
    let page = try listed(
        state(
            ModelsMadeUp.models([ModelsMadeUp.local], main: "local"),
            apps: onApps(
                [
                    AppModel(name: "a", label: "Fits 7B", canDelete: false),
                    AppModel(name: "b", label: "Tiny 2B", unfit: .noTools, canDelete: false),
                ], .ollama)))
    #expect(
        page.onThisMac == [
            SetModelsLocal(
                name: RecordText("Fits 7B"),
                names: ModelNames(model: .onThisMac(.ollama, "a"), own: "Fits 7B", given: nil),
                place: "Ollama", why: nil, act: nil,
                pick: .onThisMac(.ollama, "a"),
                test: LocalModelTestLine(
                    model: ModelOnThisMac(app: .ollama, name: "a"), progress: nil, note: nil,
                    hasResults: false, mayPress: true)),
            SetModelsLocal(
                name: RecordText("Tiny 2B"), names: nil, place: "Ollama", why: "Can't use tools",
                act: nil,
                pick: nil),
            SetModelsLocal(
                name: RecordText("Made-Up Local 9B"),
                names: ModelNames(model: .named("local"), own: "Made-Up Local 9B", given: nil),
                place: nil, why: nil, act: nil,
                pick: .named("local"),
                test: LocalModelTestLine(
                    model: ModelOnThisMac(app: .lamplighter, name: "local"), progress: nil,
                    note: nil, hasResults: false, mayPress: true)),
        ])
}

@MainActor @Test func aModelOnThisMacSaysHowBigItIsWhenItsAppDoes() throws {
    let page = try listed(
        state(
            ModelsMadeUp.models([], main: nil),
            apps: onApps(
                [
                    AppModel(
                        name: "a", label: "Fits 7B", sizeBytes: 4_700_000_000, canDelete: false),
                    AppModel(name: "b", label: "Small 2B", canDelete: false),
                ], .ollama)))
    #expect(page.onThisMac.map(\.place) == ["5 GB", "Ollama"])
}

@MainActor @Test func aRenamedModelKeepsItsOwnNameToGoBackTo() throws {
    let local = Model(
        name: "local", label: "Made-Up Local 9B", shownAs: "Work", onThisMac: true, priced: false,
        thinking: [])
    let file = AppModel(
        name: "a", label: "Fits 7B", shownAs: "Home", model: "home", canDelete: true)
    let models = ModelsMadeUp.models([local], main: "local")
    let page = try listed(state(models, apps: onApps([file])))
    #expect(page.main.name == RecordText("Work"))
    #expect(page.onThisMac.map(\.name) == [RecordText("Home"), RecordText("Work")])
    #expect(
        page.onThisMac.map(\.names) == [
            ModelNames(model: .named("home"), own: "Fits 7B", given: "Home"),
            ModelNames(model: .named("local"), own: "Made-Up Local 9B", given: "Work"),
        ])
}

@MainActor @Test func noModelIsRenamedWhileTheServiceTakesNoAct() throws {
    let page = try listed(
        state(ModelsMadeUp.models([ModelsMadeUp.local], main: "local"), watcher: .catchingUp))
    #expect(page.onThisMac.map(\.names) == [nil])
}

@MainActor @Test func aModelOnlyTheSettingsNameIsToldFromAFileOfItsName() throws {
    let file = AppModel(name: "a", label: "Made-Up Local 9B", canDelete: true)
    let page = try listed(
        state(ModelsMadeUp.models([ModelsMadeUp.local], main: "local"), apps: onApps([file])))
    #expect(
        page.onThisMac.map(\.name) == [
            RecordText("Made-Up Local 9B"), RecordText("Made-Up Local 9B (local)"),
        ])
    #expect(page.onThisMac.map { $0.place?.text } == ["Downloaded", nil])
}

@MainActor @Test func onlyAModelNotInUseCanBeDeleted() throws {
    let downloaded = AppModel(name: "a", label: "Fits 7B", model: "local", canDelete: true)
    func act(main: String?, backup: String? = nil) throws -> SetModelsLocalAct? {
        try listed(
            state(
                ModelsMadeUp.models([ModelsMadeUp.local], main: main, backup: backup),
                apps: onApps([downloaded]))
        ).onThisMac[0].act
    }
    #expect(try act(main: nil) == .delete("a"))
    #expect(try act(main: "local") == nil)
    #expect(try act(main: nil, backup: "local") == nil)
}

@MainActor @Test func aModelThatDoesNotAnswerSaysSo() throws {
    let down = Model(name: "down", onThisMac: true, priced: false, up: false, thinking: [])
    let page = try listed(state(ModelsMadeUp.models([down], main: "down")))
    #expect(
        page.onThisMac == [
            SetModelsLocal(
                name: RecordText("down"),
                names: ModelNames(model: .named("down"), own: "down", given: nil),
                place: "Not running", why: nil, act: nil,
                pick: .named("down"),
                test: LocalModelTestLine(
                    model: ModelOnThisMac(app: .lamplighter, name: "down"), progress: nil,
                    note: nil, hasResults: false, mayPress: false))
        ])
}

@MainActor @Test func aModelWhoseAppIsClosedOrNoLongerHasItSaysSo() throws {
    let kept = Model(
        name: "kept", onThisMac: true, priced: false, up: true, thinking: [], app: .llamaCpp)
    func place(_ apps: ReadState<ModelOnAppsReturns>) throws -> [String?] {
        try listed(state(ModelsMadeUp.models([kept], main: "kept"), apps: apps))
            .onThisMac.map { $0.place?.text }
    }
    func only(_ app: ModelApp, _ state: ModelAppState) -> ReadState<ModelOnAppsReturns> {
        .loaded(
            ModelOnAppsReturns(
                apps: [AppOnThisMac(app: app, state: state, models: [])], rev: ModelsMadeUp.rev,
                atPos: 2))
    }
    // Nothing is said until the apps were asked.
    #expect(try place(.loading) == [nil])
    #expect(try place(only(.ollama, .ready)) == ["Not running"])
    #expect(try place(only(.llamaCpp, .closed)) == ["Not running"])
    #expect(try place(only(.llamaCpp, .ready)) == ["Not found"])
}

@MainActor @Test func anAccountSaysWhetherItHasAnApiKey() throws {
    let open = ModelProvider(
        name: "made_up_server", label: "models.example.com", models: [], keyless: true)
    let page = try listed(
        state(
            ModelsMadeUp.models([ModelsMadeUp.local], main: "local"),
            secrets: [account, Secret(name: "made_up_server", set: true)],
            providers: [ModelsMadeUp.provider("anthropic", []), open]))
    #expect(page.accounts.map(\.use.text) == ["API key", "No API key"])
}

@MainActor @Test func aDownloadSaysHowMuchIsHereAndAFailedOneWhyAndCanStartAgain() throws {
    let coming = Model(
        name: "coming", label: "Coming", onThisMac: true, priced: false, thinking: [])
    func page(_ download: ModelDownload) throws -> SetModelsListed {
        try listed(
            state(ModelsMadeUp.models([coming], main: "coming"), downloads: [download]))
    }
    let running = try page(ModelsMadeUp.download(.downloading, model: "coming"))
    #expect(running.main == SetModelsUse(name: RecordText("Coming"), progress: "6 of 20 GB"))
    let name = RecordText("Made-Up Coming 35B")
    #expect(
        running.onThisMac == [
            SetModelsLocal(
                name: name, names: nil, place: "6 of 20 GB", why: nil,
                act: .cancel("made-up/coming.gguf"),
                pick: .named("coming"))
        ])
    let waiting = try page(ModelsMadeUp.download(.waiting, model: "coming"))
    #expect(waiting.onThisMac[0].why == "Waiting for the network")
    let failed = try page(ModelsMadeUp.download(.failed, problem: .noSpace, model: "coming"))
    #expect(failed.main.progress == nil)
    #expect(
        failed.onThisMac == [
            SetModelsLocal(
                name: name, names: nil, place: nil, why: "Not enough disk space",
                act: .again(
                    repo: "made-up/coming", file: "coming.gguf", name: "made-up/coming.gguf"),
                pick: nil)
        ])
    let unknown = ModelsMadeUp.download(.failed, problem: DownloadProblem(rawValue: "made_up"))
    #expect(try page(unknown).onThisMac.last?.why == "Couldn't download")
}

@MainActor @Test func theOpenListIsTheUsesOwn() throws {
    let presses = SetModelsPresses(acts: nil, steps: nil, source: .main)
    let models = ModelsMadeUp.models([ModelsMadeUp.local], main: "local")
    #expect(try listed(state(models, presses: presses)).list == nil)
    presses.flipList(of: .backup)
    let list = try #require(try listed(state(models, secrets: [account], presses: presses)).list)
    #expect(names(list) == [["None"]])
}

@MainActor @Test func theAddedAccountsNewestModelIsAskedAbout() throws {
    let presses = SetModelsPresses(acts: nil, steps: nil, source: .main)
    let models = ModelsMadeUp.models([ModelsMadeUp.local], main: "local")
    let providers = [ModelsMadeUp.provider("anthropic", ModelsMadeUp.priced(2))]
    #expect(try listed(state(models, providers: providers, presses: presses)).newest == nil)
    presses.accountAdded("anthropic")
    #expect(
        try listed(state(models, providers: providers, presses: presses)).newest?.name
            == RecordText("Made-Up 1"))
}

@MainActor @Test func noModelOfAServerAtAnAddressIsPutForward() throws {
    let presses = SetModelsPresses(acts: nil, steps: nil, source: .main)
    let models = ModelsMadeUp.models([ModelsMadeUp.local], main: "local")
    let server = ModelProvider(
        name: "at_made_up", label: "models.example", keyPage: nil, creditPage: nil,
        models: ModelsMadeUp.priced(2), keyless: true)
    presses.accountAdded("at_made_up")
    let page = try listed(state(models, providers: [server], presses: presses))
    #expect(page.newest == nil)
    let account = try #require(page.accounts.first)
    #expect(
        SetModelsWords.removeCard(account.title, isKeyless: account.isKeyless)
            == "Remove this server?")
}

@MainActor @Test func nothingCanBeChangedWhileTheServiceIsAway() throws {
    let page = try listed(
        state(
            ModelsMadeUp.models([ModelsMadeUp.local], main: "local"), secrets: [account],
            watcher: .catchingUp))
    #expect(page.choose == .disabled(.catchingUp))
    #expect(!page.addAccount)
    #expect(!page.addModel)
}

@MainActor @Test func thePageWaitsForWhatItNeedsAndSaysWhatItCouldNotRead() throws {
    let presses = SetModelsPresses(acts: nil, steps: nil, source: .main)
    let models: ReadState<ModelListReturns> = .loaded(ModelsMadeUp.models([]))
    let providers: ReadState<ModelProvidersReturns> = .loaded(
        ModelProvidersReturns(providers: [], rev: ModelsMadeUp.rev, atPos: 2))
    let secrets: ReadState<SecretListReturns> = .loaded(
        SecretListReturns(secrets: [], rev: ModelsMadeUp.rev, atPos: 2))
    func page(
        _ models: ReadState<ModelListReturns>, _ providers: ReadState<ModelProvidersReturns>,
        _ secrets: ReadState<SecretListReturns>,
        apps: ReadState<ModelOnAppsReturns> = .loading,
        downloads: ReadState<ModelDownloadsReturns> = .loading
    ) -> SetModelsState {
        setModelsState(
            SetModelsInputs(
                state: .serving, facts: ModelsMadeUp.facts, models: models, providers: providers,
                secrets: secrets, apps: apps, downloads: downloads, tests: .loading),
            presses: presses)
    }
    #expect(page(.loading, providers, secrets) == .loading)
    #expect(page(models, .loading, secrets) == .loading)
    #expect(page(models, providers, .loading) == .loading)
    #expect(page(.failed(.noAnswer), .loading, secrets) == .couldNotRead)
    #expect(page(models, .failed(.noAnswer), secrets) == .couldNotRead)
    #expect(page(models, providers, .failed(.noAnswer)) == .couldNotRead)
    // The rest of the page stands without the models on this Mac.
    #expect(try !listed(page(models, providers, secrets)).macNotRead)
    #expect(try listed(page(models, providers, secrets, apps: .failed(.noAnswer))).macNotRead)
    #expect(
        try listed(page(models, providers, secrets, downloads: .failed(.noAnswer))).macNotRead)
}
