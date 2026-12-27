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
    /// The switch that keeps this Mac from sleeping on power. None until the
    /// settings are read, and from a service that has no such setting.
    public let stayAwake: SetGeneralStayAwake?
    /// The app's switch for the lamp in the menu bar.
    public let showInMenuBar: Bool
    /// The app's switch for notifications.
    public let notifyMe: Bool
    /// The note under the notifications switch: where macOS asks while it
    /// asks, then what it said when it did not allow them.
    public let notifyNote: AppWords?
    /// The time zone's row.
    public let zone: SetGeneralZone
    /// The version this copy was built from: the checkout's short revision.
    public let version: RecordText
    /// "Check now", which updates Lamplighter from the checkout.
    public let update: SettingsStepControl
    /// Why "Check now" and its card's control can't be pressed now: the
    /// update restarts Lamplighter, which would cut off the work it does.
    /// None while nothing runs.
    public let updateWaits: AppWords?
    /// "Uninstall".
    public let uninstall: SettingsStepControl
}

/// "Keep working while plugged in", as the settings have it.
public struct SetGeneralStayAwake: Sendable, Equatable {
    /// Whether it is on.
    public let on: Bool
    /// Whether it may be flipped now.
    public let flip: MaySend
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
    /// The sessions the service works on now, as its status says.
    public let working: [Working]

    /// Gathers the inputs.
    public init(
        state: WatcherState, settings: ReadState<SettingsGetReturns>, facts: LinkFacts?,
        macZone: String?, version: String, working: [Working]
    ) {
        self.state = state
        self.settings = settings
        self.facts = facts
        self.macZone = macZone
        self.version = version
        self.working = working
    }
}

/// The general page from its inputs, the app's switches and the page's own
/// presses.
@MainActor public func setGeneralState(
    _ inputs: SetGeneralInputs, switches: AppSwitches, presses: SetGeneralPresses
) -> SetGeneralState {
    SetGeneralState(
        keepsRunning: !inputs.state.isNotSetUp,
        stayAwake: stayAwake(inputs),
        showInMenuBar: switches.value(of: .showInMenuBar),
        notifyMe: switches.value(of: .notifyMe),
        notifyNote: presses.askingMacOS
            ? SetGeneralWords.notifyAsking
            : presses.notifyAnswer.flatMap(SetGeneralWords.notifyRefused),
        zone: zoneRow(inputs, act: presses.zone?.state ?? .ready),
        version: RecordText(inputs.version, look: .mono),
        update: presses.update.control(inputs.state),
        updateWaits: updateWaits(inputs.working),
        uninstall: presses.uninstall.control(inputs.state)
    )
}

private func stayAwake(_ inputs: SetGeneralInputs) -> SetGeneralStayAwake? {
    guard case .loaded(let answer) = inputs.settings, let on = answer.settings.stayAwake
    else { return nil }
    return SetGeneralStayAwake(
        on: on, flip: inputs.state.maySend(Calls.settingsSet.row, offered: inputs.facts))
}

private func updateWaits(_ working: [Working]) -> AppWords? {
    let jobs = working.filter { $0.job != nil }.count
    return SetGeneralWords.updateWaits(chats: working.count - jobs, jobs: jobs)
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
