// The app's own switches as the views read them. Each is read from the Mac
// once, at start, and kept here; a switch the owner sets is written to the
// Mac and kept here at once, so every view that reads it is drawn again.

import Observation
import Ports

/// The app's own switches, for the views and for what the switches turn on.
@MainActor @Observable public final class AppSwitches {
    @ObservationIgnored private let settings: any AppSettings
    private var values: [AppSetting: Bool]

    /// The switches as the Mac keeps them now.
    public init(settings: any AppSettings) {
        self.settings = settings
        values = Dictionary(
            uniqueKeysWithValues: AppSetting.allCases.map { ($0, settings.value(of: $0)) })
    }

    /// The switch's value.
    public func value(of setting: AppSetting) -> Bool {
        values[setting] ?? setting.startingValue
    }

    /// Sets the switch, on the Mac and for every view.
    public func set(_ setting: AppSetting, to value: Bool) {
        settings.set(setting, to: value)
        values[setting] = value
    }
}
