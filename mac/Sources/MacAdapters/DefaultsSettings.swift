// The app's own switches and the owner's text size, kept in the app's
// defaults, and the default that keeps the Mac from putting back windows:
// the only place in the app that reads or writes them.

import Foundation
import Ports
import SwiftUI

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
        defaults.object(forKey: Self.key(of: setting)) as? Bool ?? setting.startingValue
    }

    /// Sets the switch.
    public func set(_ setting: AppSetting, to value: Bool) {
        defaults.set(value, forKey: Self.key(of: setting))
    }

    /// The look as it was set last. A name the app doesn't know, as another
    /// program could write, reads as the Mac's.
    public func look() -> AppLook {
        defaults.string(forKey: Self.lookKey).flatMap(AppLook.init(rawValue:)) ?? .sameAsTheMac
    }

    /// Sets the look.
    public func set(look: AppLook) {
        defaults.set(look.rawValue, forKey: Self.lookKey)
    }

    /// Where the look is kept.
    static let lookKey = "look"

    /// The name each switch is kept under. A name is never changed once
    /// shipped, or the owner's choice would be lost.
    static func key(of setting: AppSetting) -> String {
        switch setting {
        case .showInMenuBar: "showInMenuBar"
        case .openFromAnyApp: "openFromAnyApp"
        case .notifyMe: "notifyMe"
        case .tellQuestions: "tellQuestions"
        case .tellJobTrouble: "tellJobTrouble"
        case .tellJobNews: "tellJobNews"
        case .tellLongAnswers: "tellLongAnswers"
        case .showDeveloper: "showDeveloper"
        case .sawPlanWelcome: "sawPlanWelcome"
        case .memoryByDate: "memoryByDate"
        case .settingUp: "settingUp"
        case .setUpPastCheck: "setUpPastCheck"
        case .setUpPastModel: "setUpPastModel"
        case .setUpPastApps: "setUpPastApps"
        case .skippedModel: "skippedModel"
        }
    }
}

/// The owner's text size from the View menu, kept in the app's defaults
/// between runs, as a share of the canvas's sizes. Another program running as
/// the owner can write it, so the screens keep it within the menu's sizes.
@MainActor @propertyWrapper
public struct KeptTextScale: DynamicProperty {
    /// The name the size is kept under. Never changed once shipped, or the
    /// owner's size would be lost.
    @AppStorage("textScale") private var scale = 1.0

    /// The size as kept, or the canvas's own at first.
    public init() {}

    /// The size as kept.
    public var wrappedValue: Double {
        get { scale }
        nonmutating set { scale = newValue }
    }

    /// The size for the View menu to change.
    public var projectedValue: Binding<Double> { $scale }
}

/// Tells the Mac to put back no window it kept from an earlier run, before
/// the app's first window opens. After the app was ended by a signal, as by
/// Force Quit, the Mac held windows to put back and put back none, so the
/// app started with no window and never linked to the service. Given on the
/// command line, the same default made that start open its window. It goes
/// in the defaults' lowest layer, so a value given on the command line still
/// wins.
@MainActor public func putBackNoKeptWindows() {
    UserDefaults.standard.register(defaults: ["ApplePersistenceIgnoreState": true])
}
