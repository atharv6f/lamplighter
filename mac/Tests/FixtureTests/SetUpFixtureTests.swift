// The set-up's fixtures drawn into their pages' state, as the gallery draws
// them: a new Mac with nothing on it, one with models to pick from, and the
// last page with one account.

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

@MainActor private func drawn(_ screen: String) throws -> (SetModelsState, ShellFrame) {
    let frame = try Fixture(
        contentsOf: screensFolder.appendingPathComponent(screen + ".json")
    ).pictureFrame()
    let state = setModelsState(
        SetModelsInputs(
            state: frame.state, facts: frame.source.store.facts, loader: frame.source.loader),
        presses: SetModelsPresses(acts: nil, steps: nil, source: .main))
    return (state, frame)
}

@MainActor private func onThisMac(_ screen: String) throws -> SetUpThisMacState {
    let (models, frame) = try drawn(screen)
    let loader = frame.source.loader
    return setUpThisMacState(
        models, apps: loader.state(Calls.modelOnApps, ModelOnAppsParams()),
        downloads: loader.state(Calls.modelDownloads, ModelDownloadsParams()), picked: nil)
}

@MainActor @Test func theFirstModelPageOffersBothWays() throws {
    for screen in ["FirstModel", "FirstModel.enteringKey", "FirstModel.signingIn"] {
        let (models, frame) = try drawn(screen)
        #expect(frame.navigation.current == .setUp(.model))
        let page = setUpModelState(models, state: frame.state)
        #expect(page.isReady && page.offersPlan && page.offersKey && page.offersThisMac)
        #expect(page.companies == SettingsSecret.modelKeys)
        #expect(page.wayOut == .notNow)
    }
}

@MainActor @Test func theModelsOnThisMacPageHasThreeToPickFrom() throws {
    guard case .found(let rows, let picked) = try onThisMac("FirstOnThisMac") else {
        Issue.record("no model was found")
        return
    }
    #expect(
        rows.map(\.name) == [
            RecordText("Gemma 4 31B"), RecordText("Example Embed 1B"), RecordText("Example 9B"),
        ])
    #expect(rows.map { $0.pick != nil } == [true, false, true])
    #expect(picked == .onThisMac(.ollama, "gemma4:31b"))
    #expect(try onThisMac("FirstOnThisMac.noneFound") == .noneFound)
}

@MainActor @Test func theLastPageHasTheAccountsModelAndRoomForMore() throws {
    let (models, frame) = try drawn("FirstReady")
    #expect(frame.navigation.current == .setUp(.ready))
    guard case .listed(let listed) = models else {
        Issue.record("the page drew \(models)")
        return
    }
    #expect(listed.main.name == RecordText("Claude Opus 5.6"))
    #expect(listed.backup != nil && listed.backup?.name == nil)
    #expect(listed.canAdd == [.openai, .google, .openrouter])
}
