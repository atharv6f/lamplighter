// A picture of the settings' frame, with both kinds of page: an entry's own
// page, and a page reached from another one with its "Back" link. The
// window holds the main page's made-up records, on a service that lists the
// settings.

import Core
import Foundation
import Screens
import SwiftUI
import TestKit
import Testing

/// The main page's fixture, beside the gallery's folder.
private let mainFixture = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // GalleryTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()  // Gallery
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens/Main.json")

/// The window at the end of the trail of pages given.
@MainActor private func window(after trail: [Route]) throws -> some View {
    let fixture = try Fixture(contentsOf: mainFixture)
    let clock = HandClock(startingAt: fixture.now.date)
    let source = Source(
        role: .service, transport: PipeTransport(listeningOn: []), clock: clock, log: LogList(),
        appVersion: "fixture")
    fixture.records.fill(
        source.store, hello: MadeUp.hello(["link", "watch", "sessions", "folders", "settings"]),
        caughtUp: true)
    let navigation = Navigation(top: trail[0])
    for route in trail.dropFirst() {
        navigation.open(route)
    }
    let frame = ShellFrame(
        source: source, shell: .main, state: .serving, main: source, acts: nil,
        navigation: navigation, clock: clock)
    return ShellWindow.picture(of: frame).frame(height: 900)
}

@MainActor @Test func theSettingsFrameOnAnEntrysOwnPage() throws {
    expectPicture(
        of: try window(after: [.settings(.models)]), width: 1440, named: "Settings, an entry",
        in: "frames")
}

@MainActor @Test func theSettingsFrameOnAPageReachedFromAnother() throws {
    expectPicture(
        of: try window(after: [.settings(.models), .settings(.modelTest)]), width: 1440,
        named: "Settings, a page reached from another", in: "frames")
}
