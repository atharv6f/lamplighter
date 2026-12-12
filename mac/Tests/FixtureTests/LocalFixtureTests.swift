// A picture's frame carries what only the views hold from its fixture.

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

@MainActor @Test func aPictureCarriesWhatOnlyTheViewsHold() throws {
    let data = try Data(contentsOf: mainFixture)
    guard case .object(var fields) = try JSONDecoder().decode(Json.self, from: data) else {
        throw CocoaError(.fileReadCorruptFile)
    }
    let local: [String: Json] = ["questions.mode_menu_open": .bool(true)]
    fields["local"] = .object(local)
    let fixture = try JSONDecoder().decode(
        Fixture.self, from: JSONEncoder().encode(Json.object(fields)))
    #expect(fixture.pictureFrame().local == local)
}
