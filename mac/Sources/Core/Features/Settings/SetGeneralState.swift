// The general settings page as one value, row by row as the canvas draws it,
// with the four rows the owner's build changes: "Keep Lamplighter running"
// is drawn and disabled, the version is the checkout's, "Check now" updates
// from the checkout after a card, and the switch for checking by itself is
// drawn off and disabled. The app's two switches are its own; the zone is
// the service's.

import LinkRecords
import Ports
import Words

/// The general settings page.
public struct SetGeneralState: Sendable, Equatable {
    /// "Keep Lamplighter running": drawn on unless Lamplighter is not set
    /// up, and never pressable. No step installs from this page.
    public let keepsRunning: Bool
    /// The app's switch for the lamp in the menu bar.
    public let showInMenuBar: Bool
    /// The app's switch for notifications.
    public let notifyMe: Bool
    /// What macOS said when the owner turned notifications on, when it did
    /// not allow them.
    public let notifyRefused: AppWords?
    /// The time zone's row.
    public let zone: SetGeneralZone
    /// The version this copy was built from: the checkout's short revision.
    public let version: RecordText
    /// "Check now", which updates Lamplighter from the checkout.
    public let update: SetGeneralStep
    /// Whether "Set it up again" is drawn: the set-up opens in this build.
    public let setUpAgain: Bool
    /// "Uninstall".
    public let uninstall: SetGeneralStep
}

/// The time zone's row: what it shows, and its one choice.
public struct SetGeneralZone: Sendable, Equatable {
    /// What the row shows.
    public let shown: SetGeneralZoneShown
    /// Whether "Same as this Mac" may be picked now. Left out when this Mac
    /// gave no zone name, or the zone could not be read.
    public let pick: MaySend
    /// Where the act of the last pick is.
    public let act: ActState
}

/// What the time zone's row shows.
public enum SetGeneralZoneShown: Sendable, Equatable {
    /// The zone is the one this Mac is in now.
    case sameAsThisMac
    /// Another zone, by its name.
    case named(RecordText)
    /// No zone is set: times are drawn in UTC.
    case notSet
    /// The settings are on their way.
    case loading
    /// The settings could not be read.
    case couldNotRead
}

/// A row's control that runs a step.
public enum SetGeneralStep: Sendable, Equatable {
    /// Not drawn: the source that drew the page may not run the step.
    case leftOut
    /// Drawn, at this stage.
    case drawn(SettingsStepStage)
}

/// What the general page is built from beyond the store.
public struct SetGeneralInputs: Sendable {
    /// The main source's state.
    public let state: WatcherState
    /// The owner's settings, as the base read holds them.
    public let settings: ReadState<SettingsGetReturns>
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?
    /// The zone this Mac is in now, by its name, when it gave one.
    public let macZone: String?
    /// The checkout's short revision the app was built from.
    public let version: String
    /// The source the page was drawn from, for its steps.
    public let source: StepSource
    /// Whether the gate opens the set-up.
    public let setUpOpens: Bool

    /// Gathers the inputs.
    public init(
        state: WatcherState, settings: ReadState<SettingsGetReturns>, facts: LinkFacts?,
        macZone: String?, version: String, source: StepSource, setUpOpens: Bool
    ) {
        self.state = state
        self.settings = settings
        self.facts = facts
        self.macZone = macZone
        self.version = version
        self.source = source
        self.setUpOpens = setUpOpens
    }
}

/// The general page from its inputs, the app's switches and the page's own
/// presses.
@MainActor public func setGeneralState(
    _ inputs: SetGeneralInputs, switches: any AppSettings, presses: SetGeneralPresses
) -> SetGeneralState {
    let notSetUp = isNotSetUp(inputs.state)
    return SetGeneralState(
        keepsRunning: !notSetUp,
        showInMenuBar: switches.value(of: .showInMenuBar),
        notifyMe: switches.value(of: .notifyMe),
        notifyRefused: presses.notifyAnswer.flatMap(SetGeneralWords.notifyRefused),
        zone: zoneRow(inputs, act: presses.zone?.state ?? .ready),
        version: RecordText(inputs.version, look: .mono),
        update: stepRow(.serviceUpdate, presses.update, inputs.source, notSetUp: notSetUp),
        setUpAgain: inputs.setUpOpens,
        uninstall: stepRow(.serviceUninstall, presses.uninstall, inputs.source, notSetUp: notSetUp)
    )
}

private func isNotSetUp(_ state: WatcherState) -> Bool {
    if case .notSetUp = state { return true }
    return false
}

private func zoneRow(_ inputs: SetGeneralInputs, act: ActState) -> SetGeneralZone {
    let shown: SetGeneralZoneShown
    switch inputs.settings {
    case .notAsked, .loading: shown = .loading
    case .failed: shown = .couldNotRead
    case .loaded(let answer):
        switch answer.settings.zone {
        case nil: shown = .notSet
        case let zone? where zone == inputs.macZone: shown = .sameAsThisMac
        case let zone?: shown = .named(RecordText(zone))
        }
    }
    // The one choice sends this Mac's zone, so with no name, or with no
    // settings mark to send it with, there is nothing to pick.
    let picks: Bool
    if case .loaded = inputs.settings, inputs.macZone != nil {
        picks = true
    } else {
        picks = false
    }
    let pick = picks ? inputs.state.maySend(Calls.settingsSet.row, offered: inputs.facts) : .leftOut
    return SetGeneralZone(shown: shown, pick: pick, act: act)
}

@MainActor private func stepRow(
    _ step: Step, _ press: SettingsStepPress, _ source: StepSource, notSetUp: Bool
) -> SetGeneralStep {
    step.mayRun(from: source, notSetUp: notSetUp) ? .drawn(press.stage) : .leftOut
}
