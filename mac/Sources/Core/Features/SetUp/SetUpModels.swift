// The set-up's pages about models, press by press: an API key or a model on
// this Mac, and then what each is used for. They ask the running service, as
// the models page of the settings does, and use that page's own presses.
//
// The first account added gives its newest model to the main use at once: it
// is the only thing that can answer, so there is nothing to ask the owner.

import LinkRecords
import Observation

/// The presses of the set-up's pages about models, kept while they are open.
@MainActor @Observable public final class SetUpModels {
    /// The presses that give a use its model, as on the models page.
    public let uses: SetModelsPresses
    /// The sign-in to the owner's ChatGPT plan.
    public let plan: PlanSignInPresses
    /// The form that takes a key, while it is open.
    public private(set) var account: AccountAddPresses?
    /// The search that finds a model to download.
    public let search: ModelAddPresses
    /// Whether that search is open in a sheet, over the models found.
    public private(set) var isSearching = false
    /// The model on this Mac the owner picked. None until they pick one.
    public private(set) var picked: ModelPick?

    /// Whether the owner asked for one more account, with a model there
    /// already.
    @ObservationIgnored private var isAddingAnother = false
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let navigation: Navigation
    @ObservationIgnored private let acts: ActRunner?
    @ObservationIgnored private let steps: StepRunner?
    @ObservationIgnored private let source: StepSource

    /// The presses of pages drawn from a source with this loader, this act
    /// runner and this step runner.
    public init(
        acts: ActRunner?, steps: StepRunner?, source: StepSource, loader: ReadLoader,
        navigation: Navigation, switches: AppSwitches, planStage: PlanSignInStage = .ready
    ) {
        plan = PlanSignInPresses(
            acts: acts, steps: steps, source: source, switches: switches, stage: planStage)
        uses = SetModelsPresses(acts: acts, steps: steps, source: source)
        search = ModelAddPresses(acts: acts, steps: steps, source: source)
        self.acts = acts
        self.steps = steps
        self.source = source
        self.loader = loader
        self.navigation = navigation
    }

    /// "Enter an API key": the form opens, for these companies.
    public func openKey(_ choices: [SettingsSecret]) {
        account = AccountAddPresses(choices: choices, acts: acts, steps: steps, source: source)
    }

    /// "Continue with ChatGPT", and what follows once the owner is signed in.
    public func signInToPlan() async {
        account = nil
        await plan.signIn()
        await planAdded()
    }

    /// The plan's account may be there now: it is used as any other is.
    public func planAdded() async {
        if plan.stage == .added { await accountAdded(ChatGptPlan.name) }
    }

    /// The account is there. With no main model yet, its newest model becomes
    /// it.
    public func accountAdded(_ name: String) async {
        account = nil
        // What the page holds was read before there was a key.
        await loader.tryAgain(Calls.modelList, ModelListParams())
        await loader.tryAgain(Calls.modelProviders, ModelProvidersParams())
        guard let models = loader.state(Calls.modelList, ModelListParams()).answer,
            models.mainModel == nil,
            let providers = loader.state(Calls.modelProviders, ModelProvidersParams()).answer,
            let newest = newestModel(
                of: name,
                ModelSources(
                    models: models, providers: providers.providers, apps: nil, downloads: [],
                    tests: []))
        else {
            open(.ready)
            return
        }
        await use(newest.pick)
    }

    /// "Use a model on this Mac".
    public func openThisMac() {
        account = nil
        open(.onThisMac)
    }

    /// The owner picked a model on this Mac.
    public func pick(_ pick: ModelPick) {
        picked = pick
    }

    /// "Add a model", over the models found.
    public func openSearch() {
        isSearching = true
    }

    /// The search closes with nothing downloaded.
    public func closeSearch() {
        isSearching = false
    }

    /// A download started: its model is the one picked, and the list shows
    /// it.
    public func downloadStarted() {
        isSearching = false
        if let name = search.download?.result?.name { picked = .onThisMac(.lamplighter, name) }
    }

    /// A file the owner picked is among the models now: it is the one picked,
    /// once the list is read again.
    public func fileAdded() async {
        isSearching = false
        if let name = search.added { picked = .onThisMac(.lamplighter, name) }
        await loader.tryAgain(Calls.modelOnApps, ModelOnAppsParams())
    }

    /// Makes a model the main one, and goes on once it is.
    public func use(_ pick: ModelPick) async {
        guard let mark = ModelsMark(loader) else { return }
        await uses.give(.main, pick, mark.rev, mark.stillAsShown)
        if uses.isGiven { given() }
    }

    /// A use got its model, perhaps after a card asked: the set-up goes on.
    public func given() {
        open(.ready)
    }

    /// A model can answer, though nothing was picked on this page, as when one
    /// runs on this Mac: there is nothing left to choose, so the last page says
    /// which it is. What the owner has begun stays open.
    public func modelFound() {
        guard !isAddingAnother, account == nil, plan.stage == .ready else { return }
        open(.ready)
    }

    /// The owner took the way out of the page that asks for a model.
    public func leave(_ way: SetUpWayOut) {
        account = nil
        switch way {
        case .back(let page): open(page)
        case .notNow: navigation.openTop(.home)
        }
    }

    /// "Back" from the models on this Mac.
    public func leaveThisMac() {
        open(.model)
    }

    /// "Add another account".
    public func addAnother() {
        isAddingAnother = true
        open(.model)
    }

    /// "Start a chat".
    public func startChat() {
        navigation.openTop(.home)
    }

    private func open(_ page: SetUpPage) {
        if page == .ready { isAddingAnother = false }
        guard navigation.current != .setUp(page) else { return }
        navigation.openTop(.setUp(page))
    }
}
