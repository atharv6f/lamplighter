// The owner's app put together from the ports its `main` built: the main
// source and its watcher, the reader it starts while the service is not
// running, the trial copy the owner may open, the step runner, an act runner
// for each source that may send acts, the receipts of the rows seen, the
// app's switches, its notifications, the shell's place in the window, and
// the services each screen is handed.

import LinkRecords
import Observation
import Ports

/// The adapters a running app hands the core, one for each port it uses.
public struct AppPorts {
    /// Opens the link's socket.
    public let transport: any LineTransport
    /// The time, and waits on it.
    public let clock: any Clock
    /// New ids.
    public let ids: any IdSource
    /// The app's log of fixed events.
    public let log: any EventLog
    /// Starts the steps' programs.
    public let commands: any CommandRunner
    /// Facts about paths, and the owner's home folder.
    public let files: any FileFacts
    /// Touch ID or the Mac's password.
    public let presence: any PresenceCheck
    /// This Mac's signing keys.
    public let signer: any KeySigner
    /// The Mac's sleep and waking, and the window's.
    public let events: any MacEvents
    /// The app's own switches.
    public let settings: any AppSettings
    /// The Mac's notifications.
    public let notifier: any Notifier
    /// Opens a trace address in the browser and the settings file in Finder.
    public let opener: any Opener
    /// The icons of the apps on this Mac.
    public let icons: any AppIcons
    /// The copies of a chat's files that the Mac's preview opens.
    public let copies: any PreviewCopies
    /// Word and Pages, for a copy of a document.
    public let documents: any DocumentApps
    /// Whether macOS opens the app at login.
    public let loginItem: any LoginItem
    /// The key that opens the app from any other app.
    public let anywhereKey: any AnywhereKey
    /// What an installed app has besides. Nil in one built from a checkout.
    public let installed: InstalledPorts?

    /// Gathers the adapters.
    public init(
        transport: any LineTransport, clock: any Clock, ids: any IdSource, log: any EventLog,
        commands: any CommandRunner, files: any FileFacts, presence: any PresenceCheck,
        signer: any KeySigner, events: any MacEvents,
        settings: any AppSettings,
        notifier: any Notifier, opener: any Opener, icons: any AppIcons,
        copies: any PreviewCopies, documents: any DocumentApps, loginItem: any LoginItem,
        anywhereKey: any AnywhereKey, installed: InstalledPorts?
    ) {
        self.transport = transport
        self.clock = clock
        self.ids = ids
        self.log = log
        self.commands = commands
        self.files = files
        self.presence = presence
        self.signer = signer
        self.events = events
        self.settings = settings
        self.notifier = notifier
        self.opener = opener
        self.icons = icons
        self.copies = copies
        self.documents = documents
        self.loginItem = loginItem
        self.anywhereKey = anywhereKey
        self.installed = installed
    }
}

/// The adapters of an installed app, which carries the service and is replaced
/// by its own new versions.
public struct InstalledPorts {
    /// The number of this version.
    public let number: Int
    /// The service inside the app.
    public let agent: any BackgroundService
    /// Finds new versions. Nil in an app built with no list of them.
    public let updater: (any AppUpdater)?
    /// The last version that worked.
    public let kept: any KeptVersion
    /// Where the app lies.
    public let place: any AppPlace

    /// Gathers them.
    public init(
        number: Int, agent: any BackgroundService, updater: (any AppUpdater)?,
        kept: any KeptVersion, place: any AppPlace
    ) {
        self.number = number
        self.agent = agent
        self.updater = updater
        self.kept = kept
        self.place = place
    }
}

/// What the app was built with. It is written into the app when it is
/// built, never read from a launch argument, the environment or a setting.
public struct BuiltWith: Sendable, Equatable {
    /// Where the service's code is.
    public let code: ServiceCode
    /// The app's version, as it says it in its hello.
    public let appVersion: String

    /// The facts of one build.
    public init(code: ServiceCode, appVersion: String) {
        self.code = code
        self.appVersion = appVersion
    }

    /// The `lamplighter` command: in a checkout where `uv sync` puts it, and in
    /// an installed app its own program.
    public var commandPath: String {
        switch code {
        case .checkout(let folder): folder + "/.venv/bin/lamplighter"
        case .app(let app): app + "/Contents/Helpers/lamplighter"
        }
    }

    /// The folder the steps run in, with the files the service reads.
    public var checkoutFolder: String {
        switch code {
        case .checkout(let folder): folder
        case .app(let app): app + "/Contents/Resources/service/files"
        }
    }

    /// The settings file the opener may show: the checkout's, or with an
    /// installed app the owner's own, which lies over the one in the app.
    public func settingsFile(home: String) -> String {
        switch code {
        case .checkout(let folder): folder + "/lamplighter.toml"
        case .app: home + "/.config/lamplighter/settings.toml"
        }
    }
}

/// Where the code of the service is that the app starts.
public enum ServiceCode: Sendable, Equatable {
    /// In the checkout with this folder.
    case checkout(String)
    /// In the app itself, at this path.
    case app(String)
}

/// The owner's app's core.
@MainActor public final class OwnersApp {
    /// The owner's own service.
    public let main: Source
    /// Watches the main source for the app's whole run.
    public let watcher: Watcher
    /// The reader, while the service is not running.
    public let reader: ReaderKeeper
    /// The trial copy, while the owner has it open.
    public let trial: TrialKeeper
    /// The one code that starts a program.
    public let steps: StepRunner
    /// The service inside the app. Nil in one built from a checkout.
    public let installed: InstalledService?
    /// The move of an installed app that was opened outside the Applications
    /// folder. Until it is made, the app does nothing else.
    public let movingIn: MovingIn?
    /// The main source's act runner.
    public let acts: ActRunner
    /// Where the shell is in the window.
    public let navigation: Navigation
    /// The app's own switches, which the views read.
    public let switches: AppSwitches
    /// When each reply or notice row drawn counts as seen, which sends its
    /// receipt to the source that drew it.
    public private(set) lazy var seen = SeenTracker(clock: ports.clock) {
        [weak self] outId, source in
        self?.receipts(for: source)?.seen(outId)
    }
    /// The welcome's press, one for the run: the step it runs goes on while
    /// the page is drawn again.
    public private(set) lazy var setUp = SetUpFlow(
        steps: steps, way: SetUpWay(navigation: navigation, switches: switches),
        clock: ports.clock,
        setUpDone: { [watcher] in watcher.setUpDone() })
    /// Whether the window shows the first-time set-up, which has a size of its
    /// own. The same step offered later, to an owner with no model, has not.
    public var isSettingUp: Bool {
        navigation.current == .setUp(.welcome)
            || (navigation.isInSetUp && setUp.way.isUnderWay)
    }
    /// The main source's keep-here switch, one for the run, so the panel
    /// and the pages share its act and its card.
    public private(set) lazy var keepHere = KeepHereSwitch(acts: acts, loader: main.loader)
    /// The main source's key set-up, one for the run, so leaving the page
    /// part way never loses the key being set up.
    public private(set) lazy var keySetUp = KeySetUp(acts: acts, loader: main.loader)
    /// The update of Lamplighter, one for the run: it takes minutes, so a page
    /// that is left and opened again shows it where it is, and starts no
    /// second one beside it.
    public private(set) lazy var update = SettingsStepPress(
        .serviceUpdate, steps: steps, from: .main)
    /// New versions of an installed app, one for the run.
    public private(set) lazy var updates: AppUpdates? = {
        guard let parts = ports.installed, let installed else { return nil }
        return AppUpdates(
            number: parts.number, updater: parts.updater, kept: parts.kept, service: installed,
            switches: switches, clock: ports.clock,
            moment: { [weak self] in self?.updateMoment ?? .never })
    }()
    /// "Uninstall" in an installed app, one for the run.
    public private(set) lazy var uninstalling: Uninstalling? = ports.installed.map {
        Uninstalling(
            steps: steps, watcher: watcher, presence: ports.presence,
            loginItem: ports.loginItem, settings: ports.settings, place: $0.place)
    }
    /// The main source's notifications. A click brings the window forward
    /// at the place it points to.
    public private(set) lazy var alerting = Alerting(
        loader: main.loader, notifier: ports.notifier, switches: switches,
        settings: { [loader = main.loader] in
            loader.state(Calls.settingsGet, SettingsGetParams())
        },
        ids: ports.ids,
        open: { [weak self] route in
            self?.navigation.openTop(route)
            self?.bringWindowForward()
        })
    /// Brings the window to the front, opening it if it is closed. The
    /// window hands it in when it first opens.
    public var bringWindowForward: @MainActor () -> Void = {}

    /// How many things need the owner today, for the menu bar's lamp.
    public var needsYouToday: Int {
        needsYouRows(main.store, now: ports.clock.now()).count
    }

    /// The ports `main` built; the frame reads the clock.
    let ports: AppPorts
    /// What the app was built with; the screens read its version.
    let built: BuiltWith
    /// The owner's home folder, read once from the user's record; the
    /// screens read it.
    let homeFolder: String?
    /// The trial copy's act runner, made for the source it was opened with.
    private var trialActs: (source: Source, runner: ActRunner)?
    /// The main source's receipts.
    private lazy var mainReceipts = Receipts(runner: acts) { [weak self] outId in
        guard let self else { return false }
        return seen.isSeen(outId, from: main)
    }
    /// The trial copy's receipts, made for the runner it was opened with.
    private var trialReceipts: (runner: ActRunner, receipts: Receipts)?
    /// Whether the window is the front window, as macOS last said.
    private var windowInFront = false {
        didSet { leftFront = windowInFront ? nil : ports.clock.elapsed() }
    }
    /// When the window left the front, on the clock's count, or the app opened
    /// behind another. Nil while it is in front.
    private var leftFront: Double?

    /// Puts the app together. The main socket is in the owner's home folder,
    /// as the user's record gives it.
    public init(ports: AppPorts, built: BuiltWith) {
        self.ports = ports
        self.built = built
        homeFolder = ports.files.homeFolder()
        // Only a guess until the watcher answers, but one that saves a new
        // owner from seeing the whole app flash by before the welcome.
        let navigation = Navigation(
            top: Self.serviceHasRun(files: ports.files) ? .home : .setUp(.welcome))
        self.navigation = navigation
        let main = Self.source(.service, ports: ports, built: built, navigation: navigation)
        // The steps ask the watcher's state at each press; the watcher is made
        // after them, so they reach it through this box.
        let watching = WatcherBox()
        let installed = ports.installed.map {
            InstalledService(agent: $0.agent, settings: ports.settings, clock: ports.clock)
        }
        self.installed = installed
        movingIn = ports.installed.flatMap { MovingIn(place: $0.place) }
        let steps = StepRunner(
            commandPath: built.commandPath, checkoutFolder: built.checkoutFolder,
            commands: ports.commands, files: ports.files, log: ports.log, installed: installed,
            notSetUp: { watching.isNotSetUp })
        let reader = ReaderKeeper(
            steps: steps, files: ports.files, ids: ports.ids, clock: ports.clock,
            makeSource: { Self.source(.reader, ports: ports, built: built, navigation: navigation) }
        )
        let watcher = Watcher(
            source: main, steps: steps, files: ports.files, clock: ports.clock,
            socketPath: Self.mainSocket(files: ports.files), reader: reader)
        watching.watcher = watcher
        self.main = main
        self.steps = steps
        self.reader = reader
        self.watcher = watcher
        trial = TrialKeeper(
            steps: steps, files: ports.files, clock: ports.clock,
            makeSource: { Self.source(.trial, ports: ports, built: built, navigation: navigation) })
        acts = ActRunner(
            client: main.client, ids: ports.ids, clock: ports.clock, log: ports.log,
            presence: ports.presence, signer: ports.signer,
            maySend: { [watcher, main] act in
                watcher.state.maySend(act, offered: main.store.facts).sends
            })
        switches = AppSwitches(settings: ports.settings)
        leftFront = ports.clock.elapsed()
    }

    /// What tells whether an update now would cut the owner or a job off.
    private var updateMoment: UpdateMoment {
        let status = main.store.status
        let now = ports.clock.now()
        return UpdateMoment(
            awaySeconds: leftFront.map { ports.clock.elapsed() - $0 },
            working: status.map { !$0.working.isEmpty } ?? false,
            hasUnsent: acts.holdsUnsent,
            nextJobSeconds: status?.nextJobs.map { $0.at.date.timeIntervalSince(now) }.min())
    }

    /// The source the shell draws now, and which it is: the trial copy while
    /// it is open, the reader while the service is not running and the
    /// reader is linked, and the owner's own service otherwise.
    public var drawn: (source: Source, shell: ShellSource) {
        Self.drawn(
            main: main, trial: (trial.state, trial.source), watcher: watcher.state,
            reader: (reader.state, reader.source))
    }

    /// The rule of `drawn`, from the states it reads.
    static func drawn(
        main: Source, trial: (state: TrialState, source: Source?), watcher: WatcherState,
        reader: (state: ReaderState, source: Source?)
    ) -> (source: Source, shell: ShellSource) {
        if trial.state == .linked, let source = trial.source { return (source, .trial) }
        if case .notRunning(let since) = watcher, reader.state == .linked,
            let source = reader.source
        {
            return (source, .reader(lastAlive: since))
        }
        return (main, .main)
    }

    /// The path of the owner's service's socket. With no home folder in the
    /// user's record the path is one no service listens on, so the app
    /// stays not connected rather than guessing another folder.
    public static func mainSocket(files: any FileFacts) -> String {
        storeFolder(files: files) + "/service.sock"
    }

    /// The folder the owner's service keeps its data in.
    private static func storeFolder(files: any FileFacts) -> String {
        (files.homeFolder() ?? "") + "/.lamplighter"
    }

    /// Whether the owner's service ever ran on this Mac. It writes this file
    /// at its first tick, and `service_state` tells from the same file.
    private static func serviceHasRun(files: any FileFacts) -> Bool {
        files.facts(of: storeFolder(files: files) + "/heartbeat").first?.kind == .file
    }

    /// Passes the Mac's events on until they end: sleep and waking to the
    /// watcher, every event to the tracker of rows seen, the window coming to
    /// the front or leaving it to the notifications, and sleep to the act
    /// runners, which drop any proof they hold.
    public func followMacEvents() async {
        while let event = await ports.events.next() {
            watcher.macEvent(event)
            seen.macEvent(event)
            switch event {
            case .windowCameToFront:
                windowInFront = true
                Task { [installed] in await installed?.look() }
            case .windowLeftFront: windowInFront = false
            case .willSleep:
                acts.macWillSleep()
                trialActs?.runner.macWillSleep()
            default: break
            }
            alerting.front = front
        }
    }

    /// Keeps the notifications told of the place in front as the shell
    /// moves, until the task is cancelled.
    public func followFront() async {
        while !Task.isCancelled {
            let moved = OnceSignal()
            alerting.front = withObservationTracking {
                front
            } onChange: {
                Task { @MainActor in moved.fire() }
            }
            await moved.wait()
        }
    }

    /// Opens the first set-up page each time the watcher finds the app not
    /// set up, until the task is cancelled. A set-up page already open stays.
    /// A set-up left part way in an earlier run goes on where it was, once the
    /// service answers. A welcome the app opened with before the watcher's first
    /// answer gives way to the home page when that answer is another. A service
    /// that does not start after it was installed leads back to the welcome, and
    /// on again if it starts later.
    public func followSetUp() async {
        var goesOn = setUp.way.isUnderWay
        var welcomeIsAGuess = navigation.current == .setUp(.welcome)
        var mayStartLate = false
        while !Task.isCancelled {
            let changed = OnceSignal()
            let (state, cannotTell) = withObservationTracking {
                (watcher.state, watcher.stateStepFailure != nil)
            } onChange: {
                Task { @MainActor in changed.fire() }
            }
            if state.isSetUp || cannotTell, welcomeIsAGuess {
                welcomeIsAGuess = false
                if navigation.current == .setUp(.welcome) { navigation.openTop(.home) }
            }
            switch state {
            case .connecting: break
            case .notSetUp:
                welcomeIsAGuess = false
                goesOn = false
                if !navigation.isInSetUp {
                    navigation.openTop(.setUp(.welcome))
                } else if setUp.way.isUnderWay {
                    // Past the welcome's press, so the service was installed.
                    // No later step can work without it.
                    setUp.didNotStart()
                    mayStartLate = true
                }
            // The set-up's pages have no "Start Lamplighter" and no word of
            // safe mode or of what needs the owner, so it opens over none of
            // them. What needs the owner now comes before it in this run.
            case .serving:
                if goesOn, !navigation.isInSetUp, needsYouToday == 0 { setUp.way.goOn() }
                goesOn = false
                if mayStartLate, navigation.current == .setUp(.welcome) { setUp.startedLate() }
                mayStartLate = false
            default: break
            }
            await changed.wait()
        }
    }

    /// Listens for the key that opens the app from any other app while the
    /// owner has it on, until the task is cancelled.
    public func followAnywhereSwitch() async {
        while !Task.isCancelled {
            let changed = OnceSignal()
            let on = withObservationTracking {
                switches.value(of: .openFromAnyApp)
            } onChange: {
                Task { @MainActor in changed.fire() }
            }
            await ports.anywhereKey.listen(on)
            await changed.wait()
        }
    }

    /// Brings the window forward at a new chat each time that key is pressed,
    /// until the task is cancelled. A set-up page stays: there is nothing to
    /// chat with before it is done.
    public func openOnAnywhereKey() async {
        while await ports.anywhereKey.nextPress() {
            if !navigation.current.isSetUpPage {
                navigation.openTop(.home)
            }
            bringWindowForward()
        }
    }

    /// Asks for a model once in a run of the app, when the service first says
    /// that no main model can answer: the home page would take a message that
    /// nothing answers. Any other page the owner opened meanwhile stays. A main
    /// model that is on its way is not asked about again, nor is an owner who
    /// skipped it before.
    public func offerModels() async {
        let loader = main.loader
        let held = Task {
            async let models: Void = loader.holdUntilCancelled(Calls.modelList, ModelListParams())
            async let downloads: Void = loader.holdUntilCancelled(
                Calls.modelDownloads, ModelDownloadsParams())
            _ = await (models, downloads)
        }
        defer { held.cancel() }
        while !Task.isCancelled {
            let changed = OnceSignal()
            let (models, downloads) = withObservationTracking {
                (
                    loader.state(Calls.modelList, ModelListParams()),
                    loader.state(Calls.modelDownloads, ModelDownloadsParams())
                )
            } onChange: {
                Task { @MainActor in changed.fire() }
            }
            if let models = models.answer {
                if models.mainModel != nil {
                    switches.set(.skippedModel, to: false)
                    return
                }
                if switches.value(of: .skippedModel) { return }
                if downloads.hasFailed || downloads.answer != nil {
                    let isComing = downloads.answer?.downloads.contains {
                        $0.model != nil && $0.model == models.main && $0.state != .failed
                    }
                    if isComing != true, navigation.current == .home {
                        navigation.openTop(.setUp(.checkMac))
                    }
                    return
                }
            }
            await changed.wait()
        }
    }

    /// The place the window shows while it is the front window, which raises
    /// no notification of its own; nil when it is not in front.
    private var front: Route? {
        // Read whether in front or not, so a move while the window is behind
        // is followed too.
        let here = navigation.current
        return windowInFront ? here : nil
    }

    /// The receipts of a source: the main one's, the trial copy's while it
    /// is open, and none for the reader, which takes no act.
    public func receipts(for source: Source) -> Receipts? {
        if source === main { return mainReceipts }
        guard let runner = acts(for: source) else { return nil }
        if let trialReceipts, trialReceipts.runner === runner { return trialReceipts.receipts }
        let receipts = Receipts(runner: runner) { [weak self, weak source] outId in
            guard let self, let source else { return false }
            return seen.isSeen(outId, from: source)
        }
        trialReceipts = (runner, receipts)
        return receipts
    }

    /// The act runner of a source: the main one's, the trial copy's while it
    /// is open, and none for the reader, which takes no act.
    public func acts(for source: Source) -> ActRunner? {
        if source === main { return acts }
        guard source === trial.source else { return nil }
        if let trialActs, trialActs.source === source { return trialActs.runner }
        let runner = ActRunner(
            client: source.client, ids: ports.ids, clock: ports.clock, log: ports.log,
            presence: ports.presence, signer: ports.signer,
            maySend: { [source] act in
                WatcherState.linkedState(of: source.store).maySend(
                    act, offered: source.store.facts
                ).sends
            })
        trialActs = (source, runner)
        return runner
    }

    /// A source of the role. A session it says was deleted takes the
    /// shell home when the shell shows it, whichever source the shell draws.
    private static func source(
        _ role: LinkRole, ports: AppPorts, built: BuiltWith, navigation: Navigation
    ) -> Source {
        let source = Source(
            role: role, transport: ports.transport, clock: ports.clock, log: ports.log,
            appVersion: built.appVersion)
        source.sessionDeleted = { session in navigation.sessionDeleted(session) }
        return source
    }
}

/// Holds the watcher for the step runner, which is made first.
@MainActor private final class WatcherBox {
    weak var watcher: Watcher?

    var isNotSetUp: Bool {
        if case .notSetUp = watcher?.state { return true }
        return false
    }
}
