// The general settings page as one value, row by row as the canvas draws it.
// Two rows are left out while the owner has no use for them: opening at login
// where macOS can't do it, and the time zone while it is this Mac's.

import LinkRecords
import Ports
import Words

/// The general settings page.
public struct SetGeneralState: Sendable, Equatable {
    /// Whether the app opens at login. None until macOS said, and where it
    /// can't do it.
    public let opensAtLogin: SetGeneralOpensAtLogin?
    /// The switch that keeps this Mac from sleeping on power. None until the
    /// settings are read, and from a service that has no such setting.
    public let stayAwake: SetGeneralStayAwake?
    /// The app's switch for the lamp in the menu bar.
    public let showInMenuBar: Bool
    /// Whether Option-Space opens the app from any other app.
    public let openFromAnyApp: Bool
    /// The time zone's row. None while the zone is the one this Mac is in,
    /// when there is nothing to say or to pick.
    public let zone: SetGeneralZone?
    /// The version this copy was built from: the checkout's short revision.
    public let version: RecordText
    /// "Check now", which updates Lamplighter from the checkout.
    public let update: SettingsStepControl
    /// Why "Check now" and its card's control can't be pressed now: the
    /// update restarts Lamplighter, which would cut off the work it does.
    /// None while nothing runs.
    public let updateWaits: AppWords?
    /// What an installed app says of new versions. None in one built from a
    /// checkout, which has `update`.
    public let newVersion: SetGeneralNewVersion?
    /// "Uninstall".
    public let uninstall: SettingsStepControl
}

/// "Open at login", as macOS has it.
public enum SetGeneralOpensAtLogin: Sendable, Equatable {
    case on
    case off
    /// It is asked for, and the owner has yet to allow it in System Settings.
    case waitsForSystemSettings
}

/// What the version's row says of new versions, in an installed app.
public struct SetGeneralNewVersion: Sendable, Equatable {
    /// Under the version: where the app is with a new one. None when there is
    /// nothing to say.
    public let says: AppWords?
    /// The row's control. None while one is being looked for or put in, and in
    /// an app with no list of versions.
    public let press: Press?
    /// Whether new versions go in by themselves. None in an app with no list.
    public let byItself: Bool?

    /// What the row's control does.
    public enum Press: Sendable, Equatable {
        /// "Check now".
        case look
        /// "Update now".
        case install
    }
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
    /// Another zone, by its name.
    case named(RecordText)
    /// No zone is set: times are drawn in UTC.
    case notSet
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

/// The general page from its inputs, the app's switches, the page's own
/// presses, and an installed app's new versions and its uninstalling.
@MainActor public func setGeneralState(
    _ inputs: SetGeneralInputs, switches: AppSwitches, presses: SetGeneralPresses,
    updates: AppUpdates? = nil, uninstalling: Uninstalling? = nil
) -> SetGeneralState {
    SetGeneralState(
        opensAtLogin: opensAtLogin(presses.opensAtLogin),
        stayAwake: stayAwake(inputs),
        showInMenuBar: switches.value(of: .showInMenuBar),
        openFromAnyApp: switches.value(of: .openFromAnyApp),
        zone: zoneRow(inputs, act: presses.zone?.state ?? .ready),
        version: RecordText(inputs.version, look: .mono),
        update: presses.update.control(inputs.state),
        updateWaits: updateWaits(inputs.working),
        newVersion: updates.map { newVersion($0, switches: switches, working: inputs.working) },
        uninstall: uninstalling.map { .drawn($0.stage) } ?? presses.uninstall.control(inputs.state)
    )
}

private func opensAtLogin(_ said: LoginItemState?) -> SetGeneralOpensAtLogin? {
    switch said {
    case .opens: .on
    case .doesNotOpen: .off
    case .waitsForSystemSettings: .waitsForSystemSettings
    case .notPossible, nil: nil
    }
}

@MainActor private func newVersion(
    _ updates: AppUpdates, switches: AppSwitches, working: [Working]
) -> SetGeneralNewVersion {
    let (says, press): (AppWords?, SetGeneralNewVersion.Press?) =
        switch updates.stage {
        case .none: (updates.wentBack ? SetGeneralWords.wentBack : nil, .look)
        case .looking: (SetGeneralWords.looking, nil)
        case .newest:
            (updates.wentBack ? SetGeneralWords.wentBack : SetGeneralWords.newest, .look)
        case .didNotLook: (SetGeneralWords.didNotLook, .look)
        case .ready(let version):
            (updateWaits(working) ?? SetGeneralWords.ready(version), .install)
        case .installing: (SetGeneralWords.installing, nil)
        case .didNotInstall(let version): (SetGeneralWords.didNotInstall(version), .look)
        }
    return SetGeneralNewVersion(
        says: says, press: updates.canLook ? press : nil,
        byItself: updates.canLook ? switches.value(of: .updatesByItself) : nil)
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

private func zoneRow(_ inputs: SetGeneralInputs, act: ActState) -> SetGeneralZone? {
    let shown: SetGeneralZoneShown
    switch inputs.settings {
    case .notAsked, .loading: return nil
    case .failed: shown = .couldNotRead
    case .loaded(let answer):
        switch answer.settings.zone {
        case nil: shown = .notSet
        case let zone? where zone == inputs.macZone: return nil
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
