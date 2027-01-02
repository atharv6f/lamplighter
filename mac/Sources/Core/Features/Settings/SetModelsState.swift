// The models page as one value: the main model and its backup, the accounts
// whose models can be used, and the models on this Mac. Nothing here says how
// good a model is, or who should use which.

import LinkRecords
import Words

/// The models page.
public enum SetModelsState: Sendable, Equatable {
    /// The models are on their way.
    case loading
    /// The models could not be read.
    case couldNotRead
    /// The models, and what the owner can change.
    case listed(SetModelsListed)
}

/// The page once the models are read.
public struct SetModelsListed: Sendable, Equatable {
    /// The main model.
    public let main: SetModelsUse
    /// The backup model. Nil with no account and no backup: one more model on
    /// this Mac would fail where the first did.
    public let backup: SetModelsUse?
    /// Whether the owner is asked before the backup answers: what the main model
    /// read is on this Mac, and the backup isn't.
    public let asksBeforeBackup: Bool
    /// The list of the use the owner opened, while it is open.
    public let list: ModelPickList?
    /// The accounts, one for each key in the Keychain, then those at another
    /// provider or address.
    public let accounts: [SetModelsAccount]
    /// The companies whose account is not there yet. Any other provider can
    /// always be added.
    public let canAdd: [SettingsSecret]
    /// Whether the owner's ChatGPT plan can be signed in to: it is not there
    /// yet, or its sign-in has ended.
    public let offersPlan: Bool
    /// Whether "Add an account" is drawn.
    public let addAccount: Bool
    /// The newest model of the account just added, to make the main one.
    public let newest: ModelPickRow?
    /// The models on this Mac, and those on their way to it.
    public let onThisMac: [SetModelsLocal]
    /// The results of the test the owner opened, while they are open.
    public let testResults: LocalModelTestResults?
    /// Whether the models on this Mac could not be read.
    public let macNotRead: Bool
    /// Whether "Add a model" is drawn.
    public let addModel: Bool
    /// Whether what a model is used for may be changed now.
    public let choose: MaySend
}

/// The main model or the backup.
public struct SetModelsUse: Sendable, Equatable {
    /// The model's name, or nil for none that can answer.
    public let name: RecordText?
    /// How much of it is here, while it downloads.
    public let progress: AppWords?
}

/// One account.
public struct SetModelsAccount: Sendable, Equatable {
    /// Which account, by its name in the Keychain.
    public let name: String
    /// What it is called.
    public let title: AccountTitle
    /// Whether it is the owner's ChatGPT plan, with a sign-in and no key.
    public let isPlan: Bool
    /// Whether it was added without a key.
    public let isKeyless: Bool
    /// Whether the company refused the key when it was last checked, or the
    /// sign-in has ended.
    public let isRejected: Bool
    /// "Remove", after its card.
    public let remove: SettingsStepControl
    /// Whether the service has not been told that the key is gone.
    public let notTold: Bool
}

extension SetModelsAccount {
    /// What it is used with.
    public var use: AppWords {
        if isPlan { return SetModelsWords.plan }
        return isKeyless ? SetModelsWords.noKey : SetModelsWords.apiKey
    }
}

/// One model on this Mac, or on its way to it.
public struct SetModelsLocal: Sendable, Equatable {
    /// Its name.
    public let name: RecordText
    /// What its "Rename" starts from. None for one that cannot have another
    /// name now.
    public let names: ModelNames?
    /// How big its file is, or how much of it is here. What runs it, when
    /// that says no size.
    public let place: AppWords?
    /// Why it cannot be used, when it cannot.
    public let why: AppWords?
    /// What can be done with it.
    public let act: SetModelsLocalAct?
    /// What picking it for a use does. None for one that cannot be used.
    public let pick: ModelPick?
    /// Its test. None for one that cannot be tested: it cannot be used, is
    /// not here yet, or its app does not have it now.
    public var test: LocalModelTestLine?
}

/// What can be done with a model on this Mac.
public enum SetModelsLocalAct: Sendable, Equatable {
    /// Stop its download, and remove what is here of it.
    case cancel(String)
    /// Start its failed download again, or remove what is here of it.
    case again(repo: String, file: String, name: String)
    /// Delete its file, which Lamplighter downloaded.
    case delete(String)
}

/// What the models page is built from beyond its presses.
public struct SetModelsInputs: Sendable {
    /// The main source's state.
    public let state: WatcherState
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?
    /// The models of the settings, and what each is used for.
    public let models: ReadState<ModelListReturns>
    /// The accounts' models.
    public let providers: ReadState<ModelProvidersReturns>
    /// Which keys are in the Keychain.
    public let secrets: ReadState<SecretListReturns>
    /// The models on this Mac.
    public let apps: ReadState<ModelOnAppsReturns>
    /// The models on their way.
    public let downloads: ReadState<ModelDownloadsReturns>
    /// The tests of the models on this Mac.
    public let tests: ReadState<ModelTestsReturns>
}

extension SetModelsInputs {
    /// Gathers the inputs from what the source's loader holds.
    @MainActor public init(state: WatcherState, facts: LinkFacts?, loader: ReadLoader) {
        self.init(
            state: state, facts: facts,
            models: loader.state(Calls.modelList, ModelListParams()),
            providers: loader.state(Calls.modelProviders, ModelProvidersParams()),
            secrets: loader.state(Calls.secretList, SecretListParams()),
            apps: loader.state(Calls.modelOnApps, ModelOnAppsParams()),
            downloads: loader.state(Calls.modelDownloads, ModelDownloadsParams()),
            tests: loader.state(Calls.modelTests, ModelTestsParams()))
    }
}

/// The models page from its inputs and its presses.
@MainActor public func setModelsState(_ inputs: SetModelsInputs, presses: SetModelsPresses)
    -> SetModelsState
{
    switch (inputs.models, inputs.providers, inputs.secrets) {
    case (.failed, _, _), (_, .failed, _), (_, _, .failed):
        return .couldNotRead
    case (.loaded(let models), .loaded(let providers), .loaded(let secrets)):
        let sources = ModelSources(
            models: models, providers: providers.providers,
            apps: inputs.apps.answer?.apps,
            downloads: inputs.downloads.answer?.downloads ?? [],
            tests: inputs.tests.answer?.tests ?? [])
        return .listed(listed(sources, secrets.secrets, inputs, presses))
    default:
        return .loading
    }
}

@MainActor private func listed(
    _ sources: ModelSources, _ secrets: [Secret], _ inputs: SetModelsInputs,
    _ presses: SetModelsPresses
) -> SetModelsListed {
    let kept = SettingsSecret.modelKeys.filter { key in
        secrets.contains { $0.name == key.rawValue && $0.set }
    }
    let known = kept.map { (name: $0.rawValue, title: AccountTitle.words($0.company ?? $0.words)) }
    let added = sources.providers.filter(\.isAdded).map { (name: $0.name, title: $0.title) }
    let plan = sources.providers.first(where: \.isPlan)
    let isPlanKept = plan != nil && secrets.contains { $0.name == ChatGptPlan.name && $0.set }
    let signedIn =
        isPlanKept ? [(name: ChatGptPlan.name, title: AccountTitle.words(ChatGptPlan.company))] : []
    let accounts = known + signedIn + added
    let mayPut = Step.secretPut.mayRun(from: presses.source, notSetUp: inputs.state.isNotSetUp)
    let choose = inputs.state.maySend(Calls.modelAssign.row, offered: inputs.facts)
    let onThisMac = localModels(
        sources,
        canRename: inputs.state.maySend(Calls.modelRename.row, offered: inputs.facts).sends,
        mayTest: inputs.state.maySend(Calls.modelTest.row, offered: inputs.facts).sends)
    return SetModelsListed(
        main: use(sources.models.main, sources),
        backup: accounts.isEmpty && sources.models.backup == nil
            ? nil : use(sources.models.backup, sources),
        asksBeforeBackup: asksBeforeBackup(sources),
        list: presses.picking.map { modelPickList(for: $0, from: sources, typed: presses.typed) },
        accounts: accounts.map { account in
            let row = presses.account(account.name)
            let isPlan = account.name == ChatGptPlan.name
            return SetModelsAccount(
                name: account.name, title: account.title, isPlan: isPlan,
                isKeyless: sources.providers.contains {
                    $0.name == account.name && $0.keyless == true
                },
                // The service lets go of a sign-in that has ended.
                isRejected: isPlan
                    ? plan?.keySet == false
                    : secrets.contains { $0.name == account.name && $0.works == false },
                remove: row.remove.control(inputs.state), notTold: row.tell?.notToldYet == true)
        },
        canAdd: SettingsSecret.modelKeys.filter { !kept.contains($0) },
        offersPlan: plan?.keySet == false && mayPut && choose.sends,
        addAccount: mayPut && choose.sends,
        newest: presses.added.flatMap { added in
            // Nothing says what the models of a server at an address can do, so
            // none is put forward: the first may not even be able to use tools.
            let isAtAnAddress = sources.providers.contains {
                $0.name == added && $0.keyPage == nil
            }
            return isAtAnAddress ? nil : newestModel(of: added, sources)
        },
        onThisMac: onThisMac,
        testResults: presses.testOpen.flatMap { open in
            let row = onThisMac.first { $0.test?.model == open }
            return row.flatMap {
                sources.tests.of(open)?.results(
                    name: $0.name, mayPress: $0.test?.mayPress == true)
            }
        },
        macNotRead: inputs.apps.hasFailed || inputs.downloads.hasFailed,
        addModel: inputs.state.maySend(Calls.modelDownload.row, offered: inputs.facts).sends,
        choose: choose)
}

/// A use's model. One that cannot answer reads as none.
private func use(_ name: String?, _ sources: ModelSources) -> SetModelsUse {
    let model = sources.models.models.first { $0.name == name }
    let coming = sources.downloads.first { $0.model != nil && $0.model == name }
    return SetModelsUse(
        name: model.flatMap { $0.canAnswer ? modelShown($0) : nil },
        progress: coming.flatMap { $0.state == .failed ? nil : progress($0) })
}

private func localModels(_ sources: ModelSources, canRename: Bool, mayTest: Bool)
    -> [SetModelsLocal]
{
    let used = [sources.models.main, sources.models.backup].compactMap(\.self)
    let found = sources.offered.map { app, model in
        let inUse = model.model.map(used.contains) ?? false
        return SetModelsLocal(
            name: RecordText(model.shownName),
            names: canRename && model.unfit == nil
                ? ModelNames(model: model.pick(in: app), own: model.label, given: model.shownAs)
                : nil,
            place: model.sizeBytes.map(modelSizeWords) ?? SetModelsWords.app.known(app),
            why: model.unfit.flatMap(SetModelsWords.unfit.known),
            act: model.canDelete && !inUse ? .delete(model.name) : nil,
            pick: model.unfit == nil ? model.pick(in: app) : nil,
            test: model.unfit == nil
                ? sources.tests.line(
                    of: ModelOnThisMac(app: app, name: model.name), mayPress: mayTest)
                : nil)
    }
    // The others have where they are from at the right of their row.
    let names = NamesOnThisMac(sources)
    let others = namedOnly(sources).map { model in
        SetModelsLocal(
            name: RecordText(names.ofSettings(model)),
            names: canRename
                ? ModelNames(model: .named(model.name), own: model.ownName, given: model.shownAs)
                : nil,
            place: sources.whyAway(model),
            why: nil, act: nil, pick: .named(model.name),
            test: model.servedByScripts.map {
                sources.tests.line(of: $0, mayPress: mayTest && model.up != false)
            })
    }
    return found + others + sources.downloads.map(coming)
}

private func coming(_ model: ModelDownload) -> SetModelsLocal {
    guard model.state == .failed else {
        return SetModelsLocal(
            name: RecordText(model.label), names: nil, place: progress(model),
            why: model.state == .waiting ? SetModelsWords.waiting : nil, act: .cancel(model.name),
            pick: model.pick)
    }
    return SetModelsLocal(
        name: RecordText(model.label), names: nil, place: nil,
        why: model.problem.flatMap(SetModelsWords.problem.known) ?? SetModelsWords.failed,
        act: .again(repo: model.repo, file: model.file, name: model.name), pick: nil)
}

private func progress(_ model: ModelDownload) -> AppWords {
    modelProgressWords(done: model.doneBytes, of: model.sizeBytes)
}

extension Model {
    /// Whether it can answer: a paid model with no key cannot, nor can one
    /// whose files are not on this Mac.
    var canAnswer: Bool { onThisMac ? here != false : keySet != false }
}

extension Model {
    /// How its test names a model on this Mac that no app of the owner's has:
    /// the repository's scripts serve it. Nil for any other.
    var servedByScripts: ModelOnThisMac? {
        onThisMac && app == nil ? ModelOnThisMac(app: .lamplighter, name: name) : nil
    }
}

extension ModelListReturns {
    /// The main model, when it can answer.
    var mainModel: Model? { models.first { $0.name == main && $0.canAnswer } }

    /// The model a use has, by its name in the settings.
    func model(for use: ModelUse) -> String? {
        switch use {
        case .backup: backup
        default: main
        }
    }
}

extension ReadState {
    /// The answer, once it came.
    public var answer: Answer? {
        if case .loaded(let answer) = self { answer } else { nil }
    }

    /// Whether the read failed.
    var hasFailed: Bool {
        if case .failed = self { true } else { false }
    }
}

extension WordTable {
    /// The app's words for a value, or nil for a value this app does not
    /// know: beside a name that is there to read, its code says nothing.
    func known(_ value: Value) -> AppWords? { words[value] }
}

private func asksBeforeBackup(_ sources: ModelSources) -> Bool {
    let models = sources.models
    let main = models.models.first { $0.name == models.main }
    let backup = models.models.first { $0.name == models.backup }
    return main?.onThisMac == true && backup?.onThisMac == false
}
