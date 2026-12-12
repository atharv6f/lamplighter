// A picture's screens are handed services that reach nothing on the Mac, and
// the trial copy's entry as the owner first sees it.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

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
    #expect(!services.switches.value(of: .showDeveloper))
    #expect(frame.macZone() == "UTC")
}
