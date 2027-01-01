// The app's own switches, kept in a table in memory.

import Foundation
import Ports

/// A fake `AppSettings`: a table, empty until a switch is set.
public final class SettingsTable: AppSettings, @unchecked Sendable {
    private let lock = NSLock()
    private var values: [AppSetting: Bool] = [:]
    private var kept = AppLook.sameAsTheMac

    /// Makes a table with no switch set.
    public init() {}

    /// The switch as it was set last, or its starting value.
    public func value(of setting: AppSetting) -> Bool {
        lock.withLock { values[setting] ?? setting.startingValue }
    }

    /// Sets the switch.
    public func set(_ setting: AppSetting, to value: Bool) {
        lock.withLock { values[setting] = value }
    }

    /// The look as it was set last.
    public func look() -> AppLook {
        lock.withLock { kept }
    }

    /// Sets the look.
    public func set(look: AppLook) {
        lock.withLock { kept = look }
    }
}
