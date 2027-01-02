// The service as macOS runs it, kept in memory, with the owner's part in
// System Settings played by a test.

import Ports

/// A fake `BackgroundService`. It may refuse the first times it is turned on,
/// as macOS does just after an app was replaced, and always, or refuse to let
/// go of it.
public actor AgentInMemory: BackgroundService {
    private var now: BackgroundServiceState
    private var refusals: Int
    private let staysOn: Bool
    /// How many times it was asked to turn on, and to turn off.
    public private(set) var asked = (on: 0, off: 0)
    /// How many times System Settings was opened.
    public private(set) var settingsOpened = 0

    /// An agent in this state that refuses to turn on this many times, and
    /// never turns off when it `staysOn`.
    public init(
        _ state: BackgroundServiceState = .off, refusals: Int = 0, staysOn: Bool = false
    ) {
        now = state
        self.refusals = refusals
        self.staysOn = staysOn
    }

    /// The state as it is.
    public func state() -> BackgroundServiceState { now }

    /// Turns it on, unless the owner turned it off or a refusal is left.
    public func turnOn() -> BackgroundServiceState {
        asked.on += 1
        guard now == .off else { return now }
        if refusals > 0 {
            refusals -= 1
        } else {
            now = .on
        }
        return now
    }

    /// Turns it off. What the owner turned off stays so.
    public func turnOff() -> BackgroundServiceState {
        asked.off += 1
        if now == .on || now == .ofAnotherVersion, !staysOn { now = .off }
        return now
    }

    /// Counts it.
    public func openSystemSettings() {
        settingsOpened += 1
    }

    /// The owner turns it off in System Settings, or on again.
    public func ownerTurns(on: Bool) {
        now = on ? .on : .turnedOffInSettings
    }
}
