// The app's own switches, kept in the app's defaults: the only place in the
// app that reads or writes them.

import Foundation
import Ports

/// The app's switches in the Mac's defaults for the app.
///
/// Another program running as the owner can write these defaults, so a value
/// that is not a yes or a no reads as the switch's starting value, and no
/// switch here may matter for safety.
public struct DefaultsSettings: AppSettings {
    /// The set of defaults by its name, nil for the app's own. The newest
    /// macOS no longer marks `UserDefaults` as safe to share between tasks,
    /// and the settings are, so the set is opened by its name at each use.
    private let suite: String?

    /// The switches in a set of defaults: the app's own in the app (nil), a
    /// separate set by its name in a test.
    public init(suite: String?) {
        self.suite = suite
    }

    private var defaults: UserDefaults {
        suite.flatMap(UserDefaults.init(suiteName:)) ?? .standard
    }

    /// The switch as it was set last, or its starting value.
    public func value(of setting: AppSetting) -> Bool {
        defaults.object(forKey: Self.key(of: setting)) as? Bool ?? !setting.startingValue
    }

    /// Sets the switch.
    public func set(_ setting: AppSetting, to value: Bool) {
        defaults.set(value, forKey: Self.key(of: setting))
    }

    /// The name each switch is kept under. A name is never changed once
    /// shipped, or the owner's choice would be lost.
    static func key(of setting: AppSetting) -> String {
        switch setting {
        case .showInMenuBar: "showInMenuBar"
        case .notifyMe: "notifyMe"
        case .showDeveloper: "showDeveloper"
        }
    }
}
