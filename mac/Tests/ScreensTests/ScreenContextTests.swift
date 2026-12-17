// What every screen of the window is handed beside its source: what only the
// views hold, from a picture's fixture, and whether the gate opens a route,
// with the lines and capabilities the shell itself uses.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Screens

private let mainFixture = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // ScreensTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens/Main.json")

/// The home's frame for a picture, with what only the views hold.
@MainActor private func frame(local: [String: Json]) throws -> ShellFrame {
    let data = try Data(contentsOf: mainFixture)
    guard case .object(var fields) = try JSONDecoder().decode(Json.self, from: data) else {
        throw CocoaError(.fileReadCorruptFile)
    }
    fields["local"] = .object(local)
    let fixture = try JSONDecoder().decode(
        Fixture.self, from: JSONEncoder().encode(Json.object(fields)))
    return fixture.pictureFrame()
}

@MainActor @Test func eachScreenIsHandedWhatOnlyTheViewsHold() throws {
    let local: [String: Json] = ["chat.typed": .string("Plan the made-up trip")]
    let window = ShellWindow.picture(of: try frame(local: local))
    #expect(window.context.local == local)
}

@MainActor @Test func aPictureShowsTheDevelopersPlaceOnlyWhenItsFixtureSaysSo() throws {
    #expect(!ShellWindow.picture(of: try frame(local: [:])).showsDeveloper)
    let shown = try frame(local: ["shell.shows_developer": .bool(true)])
    #expect(ShellWindow.picture(of: shown).showsDeveloper)
}

@MainActor @Test func aScreenAsksTheGateAsTheShellDoes() throws {
    let lines = RouteLines(
        routes: [
            RouteLine(route: .home, screens: ["Main"], needs: ["link"]),
            RouteLine(route: .jobs, screens: ["Jobs"], needs: ["made_up_capability"]),
        ], parts: [])
    let window = ShellWindow(
        picturing: try frame(local: [:]), lines: lines, views: [], partViews: [])
    #expect(window.context.opens(.home))
    #expect(!window.context.opens(.jobs))
    #expect(!window.context.opens(.memory))
}
