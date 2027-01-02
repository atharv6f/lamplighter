// What the window's shell is drawn from at one moment: the source it shows
// and which it is, the main source's state, the act runner of the source
// shown, and the shell's place. The owner's app and the trial app each make
// one; the window draws from it alone.

import Foundation
import LinkRecords
import Ports

/// The facts the window's shell is drawn from.
@MainActor public struct ShellFrame {
    /// The source the pages are drawn from.
    public let source: Source
    /// Which source that is, for the bands.
    public let shell: ShellSource
    /// The main source's state, for the lamp, the bands and the acts.
    public let state: WatcherState
    /// The main source: what needs the owner and the lamp's facts.
    public let main: Source
    /// The act runner of the source shown. The reader has none.
    public let acts: ActRunner?
    /// Where the shell is in the window.
    public let navigation: Navigation
    /// What only the views hold, such as typed text or an open menu, by
    /// names each led by its area's: `chat.typed`.
    /// A picture takes it from its fixture; in the apps it is empty, and
    /// each view starts from its own state.
    public let local: [String: Json]
    /// The app's services a screen may use.
    public let services: ShellServices
    /// The app's clock, for what a page says about the time of day and the
    /// Mac's zone.
    private let clock: any Clock

    /// Gathers the facts.
    public init(
        source: Source, shell: ShellSource, state: WatcherState, main: Source, acts: ActRunner?,
        navigation: Navigation, clock: any Clock, services: ShellServices,
        local: [String: Json] = [:]
    ) {
        self.source = source
        self.shell = shell
        self.state = state
        self.main = main
        self.acts = acts
        self.navigation = navigation
        self.clock = clock
        self.services = services
        self.local = local
    }

    /// Whether the counts and dots are current: while the service shown is
    /// up. On the reader they are what was saved when the service stopped,
    /// and are drawn in grey.
    public var live: Bool {
        switch shell {
        case .reader: false
        case .main: isUp(state)
        case .trial: isUp(.linkedState(of: source.store))
        }
    }

    /// The time now, on the app's clock.
    public func now() -> Date {
        clock.now()
    }

    /// The page of the first thing that needs the owner, as the side list
    /// has them. Nil while nothing does.
    public var needsYouFirst: Route? {
        needsYouRows(main.store, now: now()).first?.place.page
    }

    /// The Mac's time zone now, by its name.
    public func macZone() -> String {
        clock.zone()
    }

    /// The zone every time on the page is drawn in, from the source shown.
    public var zone: DrawingZone { source.loader.ownerZone }

    /// The lamp the window draws. On the trial copy it is the trial copy's
    /// own, from its store; the lamp in the menu bar stays the owner's.
    /// Otherwise it is the main source's, the reader's shell included,
    /// since the reader is drawn while the owner's service is not running.
    public var lamp: Lamp {
        switch shell {
        case .trial:
            let trialState: WatcherState =
                source.store.facts == nil ? .connecting : .linkedState(of: source.store)
            return Core.lamp(trialState, LampFacts(of: source))
        case .main, .reader:
            return Core.lamp(state, LampFacts(of: main))
        }
    }
}

extension LampFacts {
    /// What the lamp reads from a source's store: its status, whether only
    /// the model on this Mac is chosen, and the owner's zone.
    @MainActor public init(of source: Source) {
        self.init(
            status: source.store.status, onlyThisMac: source.loader.onlyThisMac,
            zone: source.loader.ownerZone)
    }
}

extension OwnersApp {
    /// The owner's app's shell now.
    public var frame: ShellFrame {
        let (source, shell) = drawn
        return ShellFrame(
            source: source, shell: shell, state: watcher.state, main: main,
            acts: acts(for: source), navigation: navigation, clock: ports.clock,
            services: services(for: shell))
    }

    /// The menu bar panel's frame: the main source's, whatever the window
    /// shows, at the panel's own place. A row in the panel gives no receipt,
    /// so its screens get no rows seen.
    public func panelFrame(navigation: Navigation) -> ShellFrame {
        ShellFrame(
            source: main, shell: .main, state: watcher.state, main: main, acts: acts,
            navigation: navigation, clock: ports.clock,
            services: services(
                stepSource: .main, seen: nil, keepHere: keepHere, keySetUp: keySetUp,
                update: update, loginItem: nil))
    }

    /// The services of the owner's app, for the shell drawn. The reader
    /// takes no receipt, so its screens get no rows seen.
    func services(for shell: ShellSource) -> ShellServices {
        services(
            stepSource: .of(shell, at: navigation.current),
            seen: shell == .main || shell == .trial ? seen : nil,
            keepHere: shell == .main ? keepHere : nil,
            keySetUp: shell == .main ? keySetUp : nil, update: shell == .main ? update : nil,
            loginItem: shell == .main ? ports.loginItem : nil)
    }

    private func services(
        stepSource: StepSource, seen: SeenTracker?, keepHere: KeepHereSwitch?,
        keySetUp: KeySetUp?, update: SettingsStepPress?, loginItem: (any LoginItem)?
    ) -> ShellServices {
        ShellServices(
            steps: steps, stepSource: stepSource,
            setUpDone: { [watcher] in watcher.setUpDone() }, setUp: setUp, keepHere: keepHere,
            keySetUp: keySetUp, update: update, seen: seen,
            trial: steps.has(.trialStart)
                ? TrialEntry(
                    state: trial.state, open: { [trial] in Task { await trial.open() } })
                : nil,
            switches: switches, alerting: alerting, opener: ports.opener, icons: ports.icons,
            copies: ports.copies, documents: ports.documents, loginItem: loginItem,
            installed: installed, uninstalling: uninstalling, updates: updates,
            appVersion: built.appVersion, ids: ports.ids,
            homeFolder: homeFolder)
    }
}

private func isUp(_ state: WatcherState) -> Bool {
    switch state {
    case .reading, .serving, .safeMode: true
    default: false
    }
}
