// Getting Lamplighter, press by press: six screens under a trail of five
// words. While the watcher says "Not set up", the presses run the Mac steps
// from the set-up source: "Let it run in the background" installs the
// service, and "Start your first chat" writes the first settings, with this
// Mac's zone and the route the owner's choices give, then installs the
// service if no process runs yet. Opened again on a service that has run,
// the same presses install nothing and write no first settings: they send
// the acts, `model.choose` and `settings.set`, which the service may
// challenge. Nothing is remembered between runs of the app: what was done
// is held only for this run, so a changed setting can neither skip nor
// replay the set-up.

import LinkRecords
import Observation
import Ports
import Words

/// The set-up's trail: five words over six screens. The first run and the
/// choice of models both stand at "Set-up".
public enum SetUpTrail {
    /// The words, in order.
    public static let words: [AppWords] = ["Welcome", "Running", "The model", "Updates", "Set-up"]

    /// Which word a screen stands at.
    public static func at(_ page: SetUpPage) -> Int {
        switch page {
        case .welcome: 0
        case .service: 1
        case .model: 2
        case .updates: 3
        case .firstRun, .models: 4
        }
    }

    /// What VoiceOver says for the trail: "Step 3 of 5: The model".
    public static func spoken(at index: Int) -> AppWords {
        "Step \(index + 1) of \(words.count): " + words[index]
    }
}

/// The reason the first settings' step gives when settings are there
/// already.
private let alreadySetUp = "already_set_up"

/// The set-up's presses and what they did in this run of the app.
@MainActor @Observable public final class SetUpFlow {
    /// Whether the service was installed in this run.
    public private(set) var installed = false
    /// Whether the model on this Mac was downloaded in this run.
    public private(set) var downloaded = false
    /// Whether a key was saved in this run.
    public private(set) var keyAdded = false
    /// The owner's choice on "Which model does the work?". It counts only
    /// when there are both a key and a model on this Mac.
    public var chosenRoute = RouteChoice.thisMacFirst
    /// Whether a step is on its way, so the screen's presses wait.
    public private(set) var working = false
    /// The last step that did not end well, for the screen to say so.
    public private(set) var failure: StepOutcome?
    /// The download of the model on this Mac.
    public let model: WeightsDownload
    /// The act that writes the choice of models on a service that has run.
    public let choose: ActControl<ModelChooseParams, ModelChooseReturns>
    /// The act that sets the zone on a service that has run.
    public let zoneSet: ActControl<SettingsSetParams, SettingsSetReturns>

    @ObservationIgnored private let steps: StepRunner
    @ObservationIgnored private let navigation: Navigation
    @ObservationIgnored private let notSetUp: @MainActor () -> Bool
    @ObservationIgnored private let clock: any Clock
    @ObservationIgnored private let setUpDone: @MainActor () -> Void
    @ObservationIgnored private let loader: ReadLoader

    /// The set-up of the main source, with its act runner and loader.
    /// `notSetUp` gives whether the watcher's state is "Not set up" at the
    /// press, `clock` the time and the zone name macOS gives this Mac, and
    /// `setUpDone` tells the watcher to look for the service again.
    public init(
        steps: StepRunner, acts: ActRunner, loader: ReadLoader, navigation: Navigation,
        notSetUp: @escaping @MainActor () -> Bool,
        clock: any Clock,
        setUpDone: @escaping @MainActor () -> Void
    ) {
        self.steps = steps
        model = WeightsDownload(steps: steps, clock: clock)
        self.setUpDone = setUpDone
        choose = acts.control(for: Calls.modelChoose)
        zoneSet = acts.control(for: Calls.settingsSet)
        self.loader = loader
        self.navigation = navigation
        self.notSetUp = notSetUp
        self.clock = clock
    }

    /// The route the first settings get: with no key, only the model on this
    /// Mac, so nothing asks for a key later; with a key and no model on this
    /// Mac, only the paid one; with both, the owner's choice.
    public var routeToWrite: RouteChoice {
        guard keyAdded else { return .thisMacOnly }
        return downloaded ? chosenRoute : .paidOnly
    }

    /// Whether the owner may leave the set-up for the rest of the app. Only
    /// on a service that has run, as "Set it up again" opens it: while not
    /// set up there is nothing else to show.
    public var canLeave: Bool {
        !notSetUp()
    }

    /// "Back to Settings", or Escape: leaves the set-up for the general
    /// settings page that opens it again. While not set up it does nothing.
    public func leave() {
        guard canLeave else { return }
        failure = nil
        navigation.openTop(.settings(.general))
    }

    /// "Continue" on the welcome.
    public func welcomed() {
        open(.service)
    }

    /// "Let it run in the background". While not set up the service is
    /// installed first, and the set-up goes on only once it is.
    public func letItRun() async {
        if notSetUp(), !installed {
            guard await runs(.serviceInstall) else { return }
            installed = true
        }
        open(.model)
    }

    /// "Download it": the set-up goes on once the model on this Mac is
    /// downloaded. A download that failed or was stopped stays.
    public func downloadModel() async {
        if await model.download() { modelDownloaded() }
    }

    /// The model on this Mac finished downloading: the set-up goes on with
    /// it.
    public func modelDownloaded() {
        downloaded = true
        open(.updates)
    }

    /// "Not now" on the model on this Mac: the set-up goes on with no model.
    public func noModelNow() {
        open(.updates)
    }

    /// "Continue" on the updates. This copy was built on this Mac and has no
    /// updater, so "No" is the only choice and nothing is written.
    public func updatesChosen() {
        open(.firstRun)
    }

    /// A key was saved from the first run's "Add a key". With a model on
    /// this Mac too, the owner chooses which does the work; with none, the
    /// first run comes back.
    public func savedAKey() {
        keyAdded = true
        open(downloaded ? .models : .firstRun)
    }

    /// The models as the service listed them, while a screen holds the
    /// read. Only a service that has run lists them.
    public var shownModels: ModelListReturns? {
        guard case .loaded(let answer) = loader.state(Calls.modelList, ModelListParams())
        else { return nil }
        return answer
    }

    /// The settings as the service gave them, while a screen holds the read.
    public var shownSettings: SettingsGetReturns? {
        guard case .loaded(let answer) = loader.state(Calls.settingsGet, SettingsGetParams())
        else { return nil }
        return answer
    }

    /// The choice of models came on screen from a service that has run: the
    /// choice starts at the service's own, when the routes amount to one.
    public func takeShownChoice() {
        if let shown = shownModels?.choice { chosenRoute = shown }
    }

    /// "Continue" on the choice of models. While not set up: back to the
    /// first run, where the choice is written at "Start your first chat".
    /// On a service that has run, a changed choice is sent as an act, with
    /// the models' mark as the screen drew it, and the set-up goes on once
    /// the service did it.
    public func modelsChosen() async {
        guard !notSetUp() else {
            open(.firstRun)
            return
        }
        guard let shown = shownModels else { return }
        guard shown.choice != chosenRoute else {
            open(.firstRun)
            return
        }
        await choose.press(
            ModelChooseParams(choice: chosenRoute, rev: shown.rev),
            stillAsShown: { [weak self] in self?.shownModels?.rev == shown.rev })
        choiceSettled()
    }

    /// The owner pressed the confirming control of the service's challenge
    /// to the choice.
    public func confirmChoice() async {
        await choose.pressConfirming()
        choiceSettled()
    }

    /// The choice's act moved on, perhaps by itself after no answer came:
    /// once the service did it, the set-up goes on.
    public func choiceSettled() {
        if choose.state == .done { open(.firstRun) }
    }

    /// "Start your first chat". While not set up: the first settings, then
    /// the service if no process runs yet, then the home screen, which the
    /// watcher links to. On a service that has run: this Mac's zone as an
    /// act if the settings hold another, then the home screen once the
    /// service did it.
    public func startFirstChat() async {
        guard notSetUp() else {
            await setThisMacsZone()
            return
        }
        guard await firstSettingsAreThere() else { return }
        if notSetUp() {
            guard await runs(.serviceInstall) else { return }
            installed = true
        }
        // The watcher stops waiting for the set-up and looks for the
        // service, so the home screen it opens shows it connecting.
        setUpDone()
        navigation.openTop(.home)
    }

    /// The owner pressed the confirming control of the service's challenge
    /// to the zone.
    public func confirmZone() async {
        await zoneSet.pressConfirming()
        zoneSettled()
    }

    /// The zone's act moved on: once the service did it, the home screen
    /// opens.
    public func zoneSettled() {
        if zoneSet.state == .done { navigation.openTop(.home) }
    }

    /// Sends this Mac's zone with the settings' mark as the screen drew it,
    /// unless the settings hold it already. Before the settings are read
    /// nothing goes: whether the zone changed is not known.
    private func setThisMacsZone() async {
        guard let shown = shownSettings else { return }
        let zone = clock.zone()
        guard shown.settings.zone != zone else {
            navigation.openTop(.home)
            return
        }
        await zoneSet.press(
            SettingsSetParams(zone: zone, rev: shown.rev),
            stillAsShown: { [weak self] in self?.shownSettings?.rev == shown.rev })
        zoneSettled()
    }

    /// Writes the first settings, and says whether they are there. The step
    /// writes nothing over settings already there, which an earlier press
    /// whose install did not end well, or an earlier run of the app, left:
    /// it refuses with `already_set_up`, and those settings stand, so the
    /// set-up goes on to the install.
    private func firstSettingsAreThere() async -> Bool {
        let route = StepArgument.choice(routeToWrite.rawValue)
        let written = await outcome(of: .setupSettings, [route, .zone(clock.zone())])
        if case .failed(let refused) = written, refused.reason == alreadySetUp {
            failure = nil
            return true
        }
        return endedWell(written)
    }

    /// Runs a step from the set-up source and says whether it ended well,
    /// keeping its outcome when it did not.
    private func runs(_ step: Step, _ arguments: [StepArgument] = []) async -> Bool {
        endedWell(await outcome(of: step, arguments))
    }

    /// Runs a step from the set-up source, the presses waiting meanwhile.
    private func outcome(of step: Step, _ arguments: [StepArgument]) async -> StepOutcome {
        working = true
        defer { working = false }
        return await steps.run(step, arguments, from: .setUp)
    }

    /// Whether the step ended well, keeping its outcome when it did not.
    private func endedWell(_ outcome: StepOutcome) -> Bool {
        if case .done = outcome {
            failure = nil
            return true
        }
        failure = outcome
        return false
    }

    private func open(_ page: SetUpPage) {
        failure = nil
        navigation.openTop(.setUp(page))
    }
}
