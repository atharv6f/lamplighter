// Every fixture reads into the contract's records and names a screen the app
// knows, under a file of the same name; and a screen a line names with no
// fixture is found, as is none among every area's lines.

import Core
import Foundation
import TestKit
import Testing

/// The folder of fixtures, found from this file's own place in the package.
private let fixturesFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

/// Every fixture file, by its path inside the folder.
private func fixtureFiles() -> [String] {
    let found = FileManager.default.enumerator(atPath: fixturesFolder.path)?.allObjects ?? []
    return found.compactMap { $0 as? String }.filter { $0.hasSuffix(".json") }.sorted()
}

@Test func everyFixtureReadsAndNamesAScreenTheAppKnows() {
    for file in fixtureFiles() {
        let url = fixturesFolder.appendingPathComponent(file)
        do {
            let fixture = try Fixture(contentsOf: url)
            #expect(isKnownScreen(fixture.screen), "\(file) names \(fixture.screen)")
            #expect(
                url.deletingPathExtension().lastPathComponent == fixture.screen,
                "\(file) holds \(fixture.screen)")
        } catch {
            Issue.record("\(file) does not read: \(error)")
        }
    }
}

@Test func aScreenOrAStateIsKnownByItsName() {
    #expect(isKnownScreen("Notices"))
    #expect(isKnownScreen("needs_newer"))
    #expect(isKnownScreen("Nowhere") == false)
}

@Test func aScreenALineNamesWithNoFixtureIsFound() {
    let lines = RouteLines(
        routes: [RouteLine(route: .notices, screens: ["Notices"], needs: ["notices"])],
        parts: [
            PartLine(into: .home, kind: .homeAttention, screens: ["MainAttention"], needs: "link")
        ])
    #expect(screensWithoutFixtures(lines, fixtures: ["Notices"]) == ["MainAttention"])
    #expect(screensWithoutFixtures(lines, fixtures: ["Notices", "MainAttention"]).isEmpty)
}

@Test func everyScreenTheAreasLinesNameHasAFixture() {
    let screens = Set(
        fixtureFiles().filter { $0.hasPrefix("screens/") }.map {
            URL(fileURLWithPath: $0).deletingPathExtension().lastPathComponent
        })
    #expect(screensWithoutFixtures(areaLines, fixtures: screens).isEmpty)
}
