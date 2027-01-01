// The checks every `AppSettings` passes: the app's defaults and the table
// alike.

import Ports
import Testing

/// Runs every check of `AppSettings`. `open` opens the same empty store each
/// time it is called, as the app does when it starts again.
public func checkAppSettings(open: () -> any AppSettings) {
    let settings = open()
    for setting in AppSetting.allCases {
        #expect(settings.value(of: setting) == setting.startingValue, "\(setting)")
    }
    for setting in AppSetting.allCases {
        settings.set(setting, to: !setting.startingValue)
        let again = open()
        for other in AppSetting.allCases {
            let expected = other == setting ? !other.startingValue : other.startingValue
            #expect(again.value(of: other) == expected, "\(other) after setting \(setting)")
        }
        settings.set(setting, to: setting.startingValue)
        #expect(open().value(of: setting) == setting.startingValue, "\(setting)")
    }
    #expect(settings.look() == .sameAsTheMac)
    for look in AppLook.allCases {
        settings.set(look: look)
        #expect(open().look() == look)
    }
}
