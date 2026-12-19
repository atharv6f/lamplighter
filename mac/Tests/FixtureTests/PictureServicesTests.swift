// A picture's screens are handed services that reach nothing on the Mac, the
// trial copy's entry as the owner first sees it, and an act runner whose link
// was never opened, so controls draw as the canvas draws them.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let mainFixture = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens/Main.json")

@MainActor @Test func aPicturesScreensReachNothingOnTheMac() throws {
    let fixture = try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: mainFixture))
    let frame = fixture.pictureFrame()
    let services = frame.services
    #expect(services.steps == nil)
    #expect(services.seen == nil)
    #expect(services.alerting == nil)
    #expect(services.opener == nil)
    #expect(services.trial?.state == .off)
    #expect(services.appVersion == "fixture")
    #expect(services.homeFolder == nil)
    #expect(!services.switches.value(of: .showDeveloper))
    #expect(frame.macZone() == "Atlantic/Reykjavik")
}

/// The home's fixture, drawn from the source given.
private func fixture(drawnFrom source: String) throws -> Fixture {
    guard
        case .object(var fields) = try JSONDecoder().decode(
            Json.self, from: Data(contentsOf: mainFixture))
    else { throw CocoaError(.fileReadCorruptFile) }
    fields["source"] = .string(source)
    return try JSONDecoder().decode(Fixture.self, from: JSONEncoder().encode(Json.object(fields)))
}

@MainActor @Test func aPicturesControlsHaveAnActRunnerThatFollowsTheState() throws {
    let frame = try fixture(drawnFrom: "main").pictureFrame()
    guard let acts = frame.acts else {
        Issue.record("The picture has no act runner, so its controls are left out")
        return
    }
    // Serving, a new chat may be sent; a capability not listed hides it.
    #expect(acts.maySend(Calls.sessionStart.row))
    #expect(!acts.maySend(Calls.memoryAdd.row))
    // The reader's pages have no acts, as in the app.
    #expect(try fixture(drawnFrom: "reader").pictureFrame().acts == nil)
}
