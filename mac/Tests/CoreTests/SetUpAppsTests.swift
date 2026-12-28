// The step that connects a first app: which lamps are lit, and what is said of
// the app connected last.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private func state(_ connectors: [Connector]) -> SetUpAppsState {
    setUpAppsState(accountList(connectors, offered: []))
}

private func approved(_ hour: Int) -> Time {
    Time(Date(timeIntervalSince1970: 1_796_800_000 + Double(hour) * 3600))
}

@Test func withNothingConnectedAnAppIsAskedFor() {
    #expect(state([]).connected.isEmpty)
    #expect(state([]).says == SetUpWords.pickAnApp)
    #expect(setUpAppsState(.loading).connected.isEmpty)
}

@Test func theAppConnectedLastIsNamed() {
    let two = state([
        madeUpConnector("slack", approved: approved(2)),
        madeUpConnector("gmail", approved: approved(1)),
    ])
    #expect(two.connected == [.gmail, .slack])
    #expect(two.says == SetUpWords.connected("Slack"))
    let every = state(SetUpApp.allCases.map { madeUpConnector($0.rawValue) })
    #expect(every.says.text.hasSuffix("That's all of them."))
}

@Test func anAppNotYetAllowedAnythingHasNoLight() {
    #expect(state([madeUpConnector("slack", .notApproved, approved: nil)]).connected.isEmpty)
    #expect(state([madeUpConnector("slack", .signInNeeded)]).connected.isEmpty)
    // Nor has one the step does not offer.
    #expect(state([madeUpConnector("made-up")]).newest == nil)
}

@Test func aPressGoesOnWithTheAccountThatWasBegun() {
    let begun = state([
        madeUpConnector("gmail-2", .notApproved, of: "gmail", approved: nil),
        madeUpConnector("slack", .signInNeeded),
    ])
    #expect(begun.opens(.gmail) == .connector(server: "gmail-2"))
    #expect(begun.opens(.slack) == .connector(server: "slack"))
    #expect(begun.opens(.notion) == .addAccount(service: "notion"))
}
