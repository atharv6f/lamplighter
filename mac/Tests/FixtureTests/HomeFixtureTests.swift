// The home's fixtures drawn into their state, as the gallery draws them:
// "Main" says what needs the owner as the canvas does, "Starting" says
// nothing and waits, and "Reading" keeps the line under the band that
// counts the cut-off runs.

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
        state: frame.state, store: frame.source.store, now: frame.now(), zone: frame.zone)
    return (state, frame)
}

/// The line's words, with each place by its name.
private func said(_ pieces: [NeedsYouPiece]?) -> String {
    (pieces ?? []).map { piece in
        switch piece {
        case .words(let words): words.text
        case .place(.activity): "Activity"
        case .place(.memory): "Memory"
        case .place(.connections): "Connections"
        case .place(let other): "\(other)"
        }
    }.joined()
}

@MainActor @Test func mainSaysWhatNeedsTheOwnerAsTheCanvasDoes() throws {
    let (main, frame) = try home("Main")
    #expect(frame.navigation.current == .home)
    #expect(main.greeting == "Good afternoon")
    #expect(
        said(main.needsYou)
            == "Eight things need you: six in Activity, and one each in Memory and Connections.")
    #expect(main.prompt == "What should I take care of?")
    #expect(main.composer == .yes)
    #expect(frame.lamp.line == "Running, $0.40 today")
}

@MainActor @Test func startingSaysNothingAndWaits() throws {
    let (starting, frame) = try home("Starting")
    #expect(starting.needsYou == nil)
    #expect(starting.prompt == "Waiting for Lamplighter to start")
    #expect(frame.lamp.line == "Starting")
    #expect(
        shellBands(state: frame.state, source: frame.shell, store: frame.source.store)
            == [.starting])
}

@MainActor @Test func readingKeepsTheLineUnderTheBandOfCutOffRuns() throws {
    let (reading, frame) = try home("Reading")
    #expect(reading.needsYou != nil)
    #expect(reading.composer == .yes)
    let bands = shellBands(state: frame.state, source: frame.shell, store: frame.source.store)
    #expect(
        bands.map { $0.words(in: frame.zone).text } == [
            "Lamplighter is back. It is checking 2 runs that were cut off, so that nothing is"
                + " done twice. Your messages are kept and answered after that."
        ])
}
