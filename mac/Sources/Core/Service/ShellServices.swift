// What a screen may use beyond the records it draws: the steps, the set-up's
// presses, the keep-here switch, the key's set-up, the rows seen, the trial copy's entry, the
// app's switches and notifications, the opener, the app's version, new ids
// and the owner's home folder. The owner's app gives its own; the
// trial app and a picture give ones that reach nothing on the Mac.

import Ports

/// The trial copy as a screen offers it: where it stands, and how to open it.
@MainActor public struct TrialEntry {
    /// Whether the trial copy is off, opening, open or could not open.
    public let state: TrialState
    /// Starts the trial copy and draws the shell from it.
    public let open: @MainActor () -> Void

    /// Gathers the two.
    public init(state: TrialState, open: @escaping @MainActor () -> Void) {
        self.state = state
        self.open = open
    }
}

/// The app's services a screen may use.
@MainActor public struct ShellServices {
    /// The one code that starts a program. The trial app and a picture have
    /// none, so a screen drawn there runs no step.
    public let steps: StepRunner?
    /// The source a step pressed on this screen runs as, which says which
    /// steps it may run.
    public let stepSource: StepSource
    /// Tells the watcher the set-up screens are done.
    public let setUpDone: @MainActor () -> Void
    /// The set-up's presses, in the owner's app only: the trial app and a
    /// picture have no set-up to run.
    public let setUp: SetUpFlow?
    /// The main source's keep-here switch, one for the run, so a challenge
    /// to a press in the menu bar's panel is drawn on the keep-here page.
    /// None for another source, whose pages make their own.
    public let keepHere: KeepHereSwitch?
    /// The main source's key set-up, one for the run, so a key put into the
    /// anchor while the owner was away from the page is still the one tried
    /// when they come back. None for another source, whose page makes its
    /// own.
    public let keySetUp: KeySetUp?
    /// The update of Lamplighter, one for the run of the app. None for a
    /// source that may not run it.
    public let update: SettingsStepPress?
    /// When each reply or notice row drawn counts as seen. None on the
    /// reader, which takes no receipt, in the trial app and in a picture.
    public let seen: SeenTracker?
    /// The trial copy, in the owner's app only. A picture gives one that is
    /// off and opens nothing.
    public let trial: TrialEntry?
    /// The app's own switches.
    public let switches: AppSwitches
    /// The main source's notifications, in the owner's app only.
    public let alerting: Alerting?
    /// Opens a trace address in the browser and the settings file in Finder,
    /// in the owner's app only.
    public let opener: (any Opener)?
    /// The icons of the apps on this Mac, in the owner's app only, so a
    /// picture is the same on every Mac.
    public let icons: (any AppIcons)?
    /// The copies of a chat's files that the Mac's preview opens, in the
    /// owner's app only.
    public let copies: (any PreviewCopies)?
    /// Word and Pages, for a copy of a document, in the owner's app only.
    public let documents: (any DocumentApps)?
    /// Whether macOS opens the app at login, in the owner's app only.
    public let loginItem: (any LoginItem)?
    /// The service inside the app, in an installed app only.
    public let installed: InstalledService?
    /// Uninstalling the app, in an installed app only.
    public let uninstalling: Uninstalling?
    /// New versions of the app, in an installed app only.
    public let updates: AppUpdates?
    /// The app's version, as it says it in its hello.
    public let appVersion: String
    /// New ids.
    public let ids: any IdSource
    /// The owner's home folder, as the user's record gives it, so a screen
    /// can show a path under it the way the owner writes it. None when the
    /// record gives none, in the trial app and in a picture; a screen then
    /// shows the path as it is.
    public let homeFolder: String?

    /// Gathers the services.
    public init(
        steps: StepRunner?, stepSource: StepSource, setUpDone: @escaping @MainActor () -> Void,
        setUp: SetUpFlow?, keepHere: KeepHereSwitch?, keySetUp: KeySetUp?,
        update: SettingsStepPress?, seen: SeenTracker?, trial: TrialEntry?,
        switches: AppSwitches, alerting: Alerting?, opener: (any Opener)?,
        icons: (any AppIcons)?, copies: (any PreviewCopies)?, documents: (any DocumentApps)?,
        loginItem: (any LoginItem)?, installed: InstalledService?, uninstalling: Uninstalling?,
        updates: AppUpdates?, appVersion: String, ids: any IdSource,
        homeFolder: String?
    ) {
        self.steps = steps
        self.stepSource = stepSource
        self.setUpDone = setUpDone
        self.setUp = setUp
        self.keepHere = keepHere
        self.keySetUp = keySetUp
        self.update = update
        self.seen = seen
        self.trial = trial
        self.switches = switches
        self.alerting = alerting
        self.opener = opener
        self.icons = icons
        self.copies = copies
        self.documents = documents
        self.loginItem = loginItem
        self.installed = installed
        self.uninstalling = uninstalling
        self.updates = updates
        self.appVersion = appVersion
        self.ids = ids
        self.homeFolder = homeFolder
    }
}

extension ShellServices {
    /// What keeps the service of an installed app from running.
    public var installedFault: InstalledFault? {
        if installed?.isTurnedOff == true { return .turnedOff }
        return updates?.cannotGoBack == true ? .doesNotStart : nil
    }

    /// Opens the app an update put in this one's place, which ends this one.
    /// False when macOS did not open it.
    public func reopenApp() async -> Bool {
        await opener?.openThisAppAgain() == .opened
    }
}

extension StepSource {
    /// The source a step pressed on a route runs as, for the shell drawn: a
    /// set-up page of the main source runs as set-up.
    public static func of(_ shell: ShellSource, at route: Route) -> StepSource {
        switch shell {
        case .reader: .reader
        case .trial: .trial
        case .main:
            route.isSetUpPage ? .setUp : .main
        }
    }
}
