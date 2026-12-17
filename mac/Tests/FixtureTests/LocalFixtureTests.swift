// A picture's frame carries what only the views hold from its fixture, and
// a home page opens with the start it names chosen.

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

/// The home's fixture, with what only the views hold and the route given.
private func fixture(local: [String: Json], route: String = "home") throws -> Fixture {
    let data = try Data(contentsOf: mainFixture)
    guard case .object(var fields) = try JSONDecoder().decode(Json.self, from: data) else {
        throw CocoaError(.fileReadCorruptFile)
    }
    fields["local"] = .object(local)
    fields["route"] = .string(route)
    return try JSONDecoder().decode(Fixture.self, from: JSONEncoder().encode(Json.object(fields)))
}

@MainActor @Test func aPictureCarriesWhatOnlyTheViewsHold() throws {
    let local: [String: Json] = ["questions.mode_menu_open": .bool(true)]
    #expect(try fixture(local: local).pictureFrame().local == local)
}

@MainActor @Test func aHomePictureOpensWithTheStartItNamesChosen() throws {
    let chosen = try fixture(local: ["home.start": .string("code")]).pictureFrame()
    #expect(HomeStart(acts: nil, navigation: chosen.navigation).chosen == "code")
    let plain = try fixture(local: [:]).pictureFrame()
    #expect(HomeStart(acts: nil, navigation: plain.navigation).chosen == nil)
    // Only the home page takes a start.
    let jobs = try fixture(local: ["home.start": .string("code")], route: "jobs").pictureFrame()
    #expect(jobs.navigation.current == .jobs)
    #expect(HomeStart(acts: nil, navigation: jobs.navigation).chosen == nil)
}
