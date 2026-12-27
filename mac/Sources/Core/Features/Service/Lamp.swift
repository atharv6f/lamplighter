// The lamp: one table decides it everywhere it is drawn, the side menu, the
// home screen, the menu bar and the panel's foot. The rows are the canvas's,
// tried from the top, and the first that fits is used. The lamp in the menu
// bar adds one more reason to need the owner, which its own code adds.

import LinkRecords
import Words

/// How the lamp is lit.
public enum LampLight: Sendable, Equatable {
    /// An unlit ring: the service is not up, or the app does not know yet.
    case ring
    /// Lit: the service runs well.
    case lit
    /// The lamp that needs the owner.
    case needs
    /// Lit, with a closed ring: all work is kept on this Mac.
    case held
}

/// The ink of the lamp's line.
public enum LampTone: Sendable, Equatable {
    /// The quiet ink.
    case quiet
    /// The second ink, a step less quiet.
    case second
    /// Amber ink: the service needs the owner.
    case amber
    /// The canvas's colour for a failure.
    case failure
}

/// The lamp, and the line beside it.
public struct Lamp: Sendable, Equatable {
    /// How it is lit.
    public let light: LampLight
    /// The line, as the side menu writes it under the app's name.
    public let line: AppWords
    /// The line's ink.
    public let tone: LampTone

    /// The lamp.
    public init(light: LampLight, line: AppWords, tone: LampTone) {
        self.light = light
        self.line = line
        self.tone = tone
    }
}

/// What the lamp reads besides the watcher's state.
public struct LampFacts: Sendable, Equatable {
    /// The main store's status, when it holds one.
    public let status: Status?
    /// Whether the store's `model.list` answer gives the choice
    /// `this_mac_only`. False until that base read has answered.
    public let onlyThisMac: Bool
    /// The zone times are drawn in.
    public let zone: DrawingZone

    /// The facts.
    public init(status: Status?, onlyThisMac: Bool, zone: DrawingZone) {
        self.status = status
        self.onlyThisMac = onlyThisMac
        self.zone = zone
    }
}

/// The lamp for the service's state.
public func lamp(_ state: WatcherState, _ facts: LampFacts) -> Lamp {
    switch state {
    case .notSetUp: Lamp(light: .ring, line: "Not set up yet", tone: .quiet)
    case .starting: Lamp(light: .ring, line: "Starting", tone: .quiet)
    case .notRunning(let since):
        Lamp(
            light: .ring, line: "Not running since " + clockTime(since.date, in: facts.zone),
            tone: .failure)
    case .safeMode: Lamp(light: .needs, line: "Safe mode", tone: .amber)
    case .reading: Lamp(light: .lit, line: "Checking open runs", tone: .quiet)
    case .serving: servingLamp(facts)
    case .connecting: Lamp(light: .ring, line: "Connecting", tone: .quiet)
    case .reconnecting: Lamp(light: .ring, line: "Reconnecting", tone: .quiet)
    case .catchingUp: Lamp(light: .ring, line: "Catching up", tone: .quiet)
    case .cannotTalk:
        Lamp(light: .ring, line: "This app cannot talk to this Lamplighter", tone: .quiet)
    case .notKnown:
        Lamp(light: .ring, line: "Lamplighter is in a state this app does not know", tone: .quiet)
    }
}

/// The rows for a service that serves: a part down, then everything paused,
/// which the owner should not forget, then all work kept on
/// this Mac, then only the model on this Mac, which has no spend to show,
/// then the day's spend.
private func servingLamp(_ facts: LampFacts) -> Lamp {
    guard let status = facts.status else { return Lamp(light: .lit, line: "Running", tone: .quiet) }
    if status.programs.contains(where: { $0.downSince != nil }) {
        return Lamp(light: .needs, line: "One part is down", tone: .amber)
    }
    if status.pausedSince != nil {
        return Lamp(light: .held, line: "Paused", tone: .second)
    }
    if status.keepHere {
        return Lamp(light: .held, line: "Running. Kept on this Mac", tone: .second)
    }
    if facts.onlyThisMac {
        return Lamp(light: .lit, line: "Running", tone: .quiet)
    }
    return Lamp(
        light: .lit, line: "Running, " + moneyWords(status.today.spent) + " today", tone: .quiet)
}

/// The lamp in the menu bar: the table's lamp, which also needs the owner
/// while something on the list of what needs the owner is open, as the
/// canvas's note on the menu bar says. Only a lit lamp changes, held or not:
/// an unlit ring says the app cannot tell, and a lamp that already needs the
/// owner stays as it is. The line stays the table's; the panel says which
/// reason holds.
public func menuBarLamp(_ state: WatcherState, _ facts: LampFacts, needsYou: Int) -> Lamp {
    let table = lamp(state, facts)
    guard needsYou > 0, table.light == .lit || table.light == .held else { return table }
    return Lamp(light: .needs, line: table.line, tone: table.tone)
}
