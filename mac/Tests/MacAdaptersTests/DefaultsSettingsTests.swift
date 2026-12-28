// The app's defaults against the settings' checks, in a set of defaults of
// their own so no test touches the app's.

import Foundation
import PortChecks
import Ports
import Testing

@testable import MacAdapters

private let suite = "io.github.atharv6f.lamplighter.tests.settings"

@Test func theDefaultsPassTheSettingsChecks() throws {
    let blank = try #require(UserDefaults(suiteName: suite))
    blank.removePersistentDomain(forName: suite)
    defer { blank.removePersistentDomain(forName: suite) }
    checkAppSettings { DefaultsSettings(suite: suite) }
}

@Test func aValueThatIsNotAYesOrANoReadsAsTheStartingValue() throws {
    let name = suite + ".written-by-another"
    let defaults = try #require(UserDefaults(suiteName: name))
    defer { defaults.removePersistentDomain(forName: name) }
    defaults.set("made-up text", forKey: DefaultsSettings.key(of: .showInMenuBar))
    defaults.set(7, forKey: DefaultsSettings.key(of: .notifyMe))
    defaults.set("sepia", forKey: DefaultsSettings.lookKey)
    let settings = DefaultsSettings(suite: name)
    #expect(settings.look() == .sameAsTheMac)
    #expect(settings.value(of: .showInMenuBar) == AppSetting.showInMenuBar.startingValue)
    #expect(settings.value(of: .notifyMe) == AppSetting.notifyMe.startingValue)
}
