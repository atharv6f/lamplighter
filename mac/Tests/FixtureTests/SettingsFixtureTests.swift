// The settings pages' fixtures drawn into their pages' state, as the gallery
// draws them: each page reads its fixture's answers, and the "Local" screens
// are the same pages when only the model on this Mac is chosen. A fixture
// whose answer is not the record its call gives would draw "could not be
// read" here before it did in a picture.

import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing
import Words

private let screensFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

@MainActor private func frame(_ screen: String) throws -> ShellFrame {
    try Fixture(contentsOf: screensFolder.appendingPathComponent(screen + ".json")).pictureFrame()
}

@MainActor @Test func thePhoneIsPairedAndSendsWhatNeedsTheOwner() throws {
    let frame = try frame("SetPhone")
    let loader = frame.source.loader
    let state = setPhoneState(
        SetPhoneInputs(
            state: frame.state, phone: loader.state(Calls.phoneGet, .init()),
            settings: loader.state(Calls.settingsGet, .init()), facts: frame.source.store.facts,
            now: frame.now()),
        presses: SetPhonePresses(acts: nil))
    #expect(state.pairing == .paired)
    #expect(state.sendsNotices == true)
}

@MainActor @Test func generalShowsTheOwnersZoneAndTheTwoSwitches() throws {
    let frame = try frame("SetGeneral")
    let services = frame.services
    let presses = SetGeneralPresses(
        acts: nil, steps: services.steps, source: services.stepSource,
        switches: services.switches, alerting: services.alerting)
    let state = setGeneralState(
        SetGeneralInputs(
            state: frame.state, settings: frame.source.loader.state(Calls.settingsGet, .init()),
            facts: frame.source.store.facts, macZone: frame.macZone(),
            version: services.appVersion, setUpOpens: true),
        switches: services.switches, presses: presses)
    #expect(state.zone.shown == .named(RecordText("Europe/London")))
    #expect(state.showInMenuBar)
    #expect(!state.notifyMe)
}

@MainActor @Test func developerShowsTheViewerAnsweringAndOpensNothingInAPicture() throws {
    let frame = try frame("SetDeveloper")
    let services = frame.services
    let state = setDeveloperState(
        state: frame.state, settings: frame.source.loader.state(Calls.settingsGet, .init()),
        facts: frame.source.store.facts, developerOpens: true, switches: services.switches,
        presses: SetDeveloperPresses(
            acts: nil, switches: services.switches, opener: services.opener))
    #expect(state.viewer == .answering(TraceAddress(port: 6006, path: "/")))
    #expect(state.port.saved == 6006)
    #expect(!state.opens)
}
