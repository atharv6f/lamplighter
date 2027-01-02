// The login item kept in memory, with the owner's part in System Settings
// played by a test.

import Ports

/// A fake `LoginItem`. macOS may be made to wait for the owner, or to have no
/// login items at all.
public actor LoginItemInMemory: LoginItem {
    private var now: LoginItemState
    private let asksInSystemSettings: Bool

    /// An item in this state. When macOS asks the owner in System Settings,
    /// turning it on waits there until a test calls `allow`.
    public init(_ state: LoginItemState = .doesNotOpen, asksInSystemSettings: Bool = false) {
        now = state
        self.asksInSystemSettings = asksInSystemSettings
    }

    /// The state as it is.
    public func state() -> LoginItemState { now }

    /// Changes it as macOS would.
    public func set(_ opens: Bool) -> LoginItemState {
        guard now != .notPossible else { return now }
        if opens {
            now = asksInSystemSettings ? .waitsForSystemSettings : .opens
        } else {
            now = .doesNotOpen
        }
        return now
    }

    /// The owner allows it in System Settings.
    public func allow() {
        now = .opens
    }
}
