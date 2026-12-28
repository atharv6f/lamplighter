// The set-up's fixtures drawn into their steps' state, as the gallery draws
// them.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let screensFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

@MainActor private func frame(_ screen: String) throws -> ShellFrame {
    try Fixture(contentsOf: screensFolder.appendingPathComponent(screen + ".json"))
        .pictureFrame()
}

@MainActor private func check(_ screen: String) throws -> MacCheckState {
    let frame = try frame(screen)
    #expect(frame.navigation.current == .setUp(.checkMac))
    let loader = frame.source.loader
    return macCheckState(
        asked: frame.local["setUp.asked"] == .bool(true), state: frame.state,
        apps: loader.state(Calls.modelOnApps, ModelOnAppsParams()),
        memory: loader.state(Calls.modelSuggest, ModelSuggestParams()),
        models: loader.state(Calls.modelList, ModelListParams()))
}

@MainActor @Test func theCheckIsDrawnBeforeAndAfter() throws {
    #expect(try check("FirstCheck").stage == .asking)
    guard case .found(let model) = try check("FirstCheck.found").stage else {
        Issue.record("no model was found")
        return
    }
    #expect(model.short == RecordText("Qwen4"))
    #expect(try check("FirstCheck.closed").stage == .unseen(.lmStudio, .closed))
}

@MainActor @Test func theModelStepIsDrawnForThreeSizesOfMac() throws {
    func suggestion(_ screen: String) throws -> ModelSuggestion {
        let frame = try frame(screen)
        #expect(frame.navigation.current == .setUp(.chooseModel))
        let loader = frame.source.loader
        let ways = modelWays(
            setModelsState(
                SetModelsInputs(
                    state: frame.state, facts: frame.source.store.facts, loader: loader),
                presses: SetModelsPresses(acts: nil, steps: nil, source: .main)),
            state: frame.state)
        #expect(ways.isReady && ways.offersPlan && ways.offersKey)
        return modelSuggestion(
            loader.state(Calls.modelSuggest, ModelSuggestParams()), state: frame.state)
    }
    for screen in ["FirstModel", "FirstModel.enteringKey", "FirstModel.signingIn"] {
        guard case .large = try suggestion(screen) else {
            Issue.record("\(screen) is not of a large Mac")
            return
        }
    }
    guard case .small = try suggestion("FirstModel.small"),
        case .none = try suggestion("FirstModel.none")
    else {
        Issue.record("the smaller Macs have another suggestion")
        return
    }
}

@MainActor @Test func theAppsStepIsDrawnWithAndWithoutGmail() throws {
    func connected(_ screen: String) throws -> Set<SetUpApp> {
        setUpAppsState(
            try frame(screen).source.loader.state(Calls.connectorList, ConnectorListParams())
        ).connected
    }
    #expect(try connected("FirstApps").isEmpty)
    #expect(try connected("FirstApps.connected") == [.gmail])
}

@MainActor @Test func theTourIsDrawnAtEachStop() throws {
    let stops = try ["Tour", "Tour.jobs", "Tour.memory", "Tour.skills"].map {
        try frame($0).navigation.current
    }
    #expect(stops == TourStop.allCases.map(Route.tour))
}
