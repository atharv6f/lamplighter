// The home's fixtures drawn into their state, as the gallery draws them:
// "Main" asks what to do, with what needs the owner in the side menu beside
// it, "Starting" waits, and "Reading" stands under the band that counts the
// cut-off runs.

import Core
import Foundation
import TestKit
import Testing

private let screensFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

@MainActor private func home(_ screen: String) throws -> (HomeState, ShellFrame) {
    let fixture = try Fixture(contentsOf: screensFolder.appendingPathComponent(screen + ".json"))
    let frame = fixture.pictureFrame()
    let state = homeState(
        state: frame.state, store: frame.source.store)
    return (state, frame)
}

/// The names of the rows of what needs the owner.
@MainActor private func needsYou(_ frame: ShellFrame) -> [SideChatName] {
    needsYouRows(frame.main.store, now: frame.now()).map(\.name)
}

@MainActor @Test func mainListsWhatNeedsTheOwnerByItsOwnName() throws {
    let (main, frame) = try home("Main")
    #expect(frame.navigation.current == .home)
    // What waits on a page of its own, such as a fact, is not among them.
    #expect(
        needsYou(frame)
            == [
                "Larkspur release", "Fix the failing date test", "Morning notes",
                "Made up connector", "Release watch",
            ].map { .named(RecordText($0)) })
    #expect(main.prompt == "Ask for anything")
    #expect(main.composer == .yes)
    #expect(frame.lamp.line == "Running, $0.40 today")
}

@MainActor @Test func startingWaits() throws {
    let (starting, frame) = try home("Starting")
    #expect(starting.prompt == "Waiting for Lamplighter to start")
    #expect(frame.lamp.line == "Starting")
    #expect(
        shellBands(state: frame.state, source: frame.shell, store: frame.source.store)
            == [.starting])
}

@MainActor @Test func readingKeepsTheRowsUnderTheBandOfCutOffRuns() throws {
    let (reading, frame) = try home("Reading")
    #expect(!needsYou(frame).isEmpty)
    #expect(reading.composer == .yes)
    let bands = shellBands(state: frame.state, source: frame.shell, store: frame.source.store)
    #expect(
        bands.map { $0.words(in: frame.zone).text } == [
            "Lamplighter is back. It is checking 2 runs that were cut off, so that nothing is"
                + " done twice. Your messages are kept and answered after that."
        ])
}
