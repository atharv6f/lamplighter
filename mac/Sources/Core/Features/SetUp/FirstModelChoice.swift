// The step that asks for a model: the one that fits this Mac's memory, the
// owner's ChatGPT plan, or an API key. A download goes on while the owner does
// the rest of the set-up.

import LinkRecords
import Observation
import Words

/// The ways to a model that the step offers beside a download.
public struct ModelWays: Sendable, Equatable {
    /// Whether a press can be sent now.
    public let isReady: Bool
    /// Whether "Continue with ChatGPT" is drawn.
    public let offersPlan: Bool
    /// The companies whose key is not there yet; "Use an API key" is drawn
    /// where any key can be saved.
    public let companies: [SettingsSecret]
    /// Whether "Use an API key" is drawn.
    public let offersKey: Bool
    /// Whether what they are built from could not be read, so the step offers
    /// to read it again.
    public let couldNotRead: Bool
    /// Why nothing can be pressed, when that needs saying.
    public let waiting: AppWords?
}

/// The ways from the models page's own state, so an account reads the same in
/// both places.
public func modelWays(_ models: SetModelsState, state: WatcherState) -> ModelWays {
    var listed: SetModelsListed?
    if case .listed(let read) = models { listed = read }
    let isReady = listed?.choose.sends == true
    return ModelWays(
        isReady: isReady,
        // Drawn while the service is on its way, so the page does not jump.
        offersPlan: !isReady || listed?.offersPlan == true,
        companies: listed?.canAdd ?? [],
        offersKey: !isReady || listed?.addAccount == true,
        couldNotRead: models == .couldNotRead && !state.isOnItsWay,
        // Once linked, what is missing is only the first answer.
        waiting: isReady || state == .serving ? nil : state.controlsOffWords)
}

/// The step's presses, kept while it is open.
@MainActor @Observable public final class FirstModelChoice {
    /// The presses that give the main use its model, as on the models page.
    public let uses: SetModelsPresses
    /// The sign-in to the owner's ChatGPT plan.
    public let plan: PlanSignInPresses
    /// The form that takes a key, while it is open.
    public private(set) var account: AccountAddPresses?
    /// The account that is there and gave no model yet, since the last try did
    /// not work. The step offers to try again.
    public private(set) var unused: String?
    /// Whether a press is on its way, so no other can be made.
    public var isBusy: Bool {
        isWorking || uses.isGiving || account?.stage == .checking || plan.stage == .checking
            || download?.state == .sending || download?.state == .proving
    }
    /// The act that starts the download. None on a source that takes no act.
    public let download: ActControl<ModelDownloadParams, ModelDownloadReturns>?

    /// Whether the owner signs in, or the plan is about to give its model.
    public var isSigningIn: Bool {
        plan.stage.isWaiting || (plan.stage == .added && isWorking)
    }

    private var isWorking = false
    /// Whether the owner left the step, so nothing here may change the main
    /// model or move the window.
    @ObservationIgnored private var hasLeft = false
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner?
    @ObservationIgnored private let steps: StepRunner?
    @ObservationIgnored private let source: StepSource
    /// Goes on to the step after this one.
    @ObservationIgnored private let goOn: @MainActor () -> Void

    /// The presses of a page drawn from a source with this loader, this act
    /// runner and this step runner. `goOn` opens the step after this one, once
    /// the main use has its model.
    public init(
        acts: ActRunner?, steps: StepRunner?, source: StepSource, loader: ReadLoader,
        switches: AppSwitches, planStage: PlanSignInStage = .ready,
        goOn: @escaping @MainActor () -> Void
    ) {
        uses = SetModelsPresses(acts: acts, steps: steps, source: source)
        plan = PlanSignInPresses(
            acts: acts, steps: steps, source: source, switches: switches, stage: planStage)
        download = acts?.control(for: Calls.modelDownload)
        self.acts = acts
        self.steps = steps
        self.source = source
        self.loader = loader
        self.goOn = goOn
    }

    /// "Download", or "Use" for a model that is here from an earlier download.
    /// The model is given to the main use at once: the service holds the use
    /// until the file is here.
    public func take(_ model: SuggestedModel) async {
        isWorking = true
        defer { isWorking = false }
        if !model.here {
            await download?.press(ModelDownloadParams(repo: model.repo, file: model.file))
            guard download?.state == .done else { return }
        }
        await useOnce(.onThisMac(.lamplighter, download?.result?.name ?? model.name))
    }

    /// "Use an API key": the form opens, for these companies.
    public func openKey(_ choices: [SettingsSecret]) {
        account = AccountAddPresses(choices: choices, acts: acts, steps: steps, source: source)
    }

    /// The form closes with no key saved.
    public func closeKey() {
        account = nil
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

    /// The account is there: its newest model becomes the main one, also in
    /// place of another, since the owner chose the account here.
    public func accountAdded(_ name: String) async {
        guard !hasLeft else { return }
        isWorking = true
        defer { isWorking = false }
        account = nil
        unused = name
        // What the page holds was read before there was an account.
        await loader.tryAgain(Calls.modelList, ModelListParams())
        await loader.tryAgain(Calls.modelProviders, ModelProvidersParams())
        guard let models = loader.state(Calls.modelList, ModelListParams()).answer,
            let providers = loader.state(Calls.modelProviders, ModelProvidersParams()).answer,
            let newest = newestModel(
                of: name,
                ModelSources(
                    models: models, providers: providers.providers, apps: nil, downloads: [],
                    tests: []))
        else { return }
        await give(newest.pick)
    }

    /// Makes a model the main one, and goes on once it is.
    public func use(_ pick: ModelPick) async {
        isWorking = true
        defer { isWorking = false }
        await useOnce(pick)
    }

    /// The models are read again first: a download that has just started
    /// changed them.
    private func useOnce(_ pick: ModelPick) async {
        await loader.tryAgain(Calls.modelList, ModelListParams())
        if case .named(let name) = pick,
            loader.state(Calls.modelList, ModelListParams()).answer?.main == name
        {
            moveOn()
            return
        }
        await give(pick)
    }

    private func give(_ pick: ModelPick) async {
        // An owner who left gave up on it, so nothing is changed behind them.
        guard !hasLeft, let mark = ModelsMark(loader) else { return }
        await uses.give(.main, pick, mark.rev, mark.stillAsShown)
        if uses.isGiven { given() }
    }

    /// The main use has its model. The step calls it too, for a model given
    /// after a card asked, when the press itself had ended.
    public func given() {
        unused = nil
        moveOn()
    }

    private func moveOn() {
        if !hasLeft { goOn() }
    }

    /// The owner left the page. A sign-in that waits in the browser is given
    /// up; a download goes on.
    public func leave() async {
        hasLeft = true
        uses.leave()
        await plan.cancel()
    }
}
