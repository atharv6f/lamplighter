// "Compare two runs": the runs to pick from are the store's and today's, each
// once, newest first; the jobs come from those runs; and the difference and
// the first failure are said in plain words around the code's ids.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

@MainActor private func held(_ store: Store, today: [Run]) -> RecordCompareState {
    let day = RecordDayReturns(
        models: [], runs: today, checks: [:], noReplyCalls: 0, lines: [], atPos: 3)
    return recordCompareState(
        picks: RecordComparePicks(
            first: RunId(rawValue: "r2"), second: RunId(rawValue: "r1"),
            job: JobId(rawValue: "release-watch")),
        today: .loaded(day), compared: .loading, found: .loading, store: store, now: developerNow,
        zone: developerZone)
}

@MainActor @Test func theRunsToPickAreTheStoresAndTodaysEachOnceNewestFirst() {
    let store = Store()
    store.applyNewestPage(
        MadeUp.timelinePage(
            [], runs: [developerRun("r1", began: "15:00", day: "2026-12-07", job: "release-watch")],
            at: 2),
        of: SessionId(rawValue: "s1"))
    let state = held(
        store,
        today: [
            developerRun("r2", began: "09:00", job: "release-watch"),
            developerRun("r1", began: "15:00", day: "2026-12-07", job: "release-watch"),
            developerRun("r3", began: "11:00"),
        ])
    #expect(state.choices.map(\.id.rawValue) == ["r3", "r2", "r1"])
    #expect(state.first?.id.rawValue == "r2")
    #expect(state.second?.name.when == "Dec 7, 3:00 PM")
    #expect(state.jobs.map(\.id.rawValue) == ["release-watch"])
    #expect(state.job?.name == RecordText("release-watch"))
}

@Test func theDifferenceSaysTheFirstStepAndWhatRanDifferently() throws {
    let difference: RunDifference = try developerRecord(
        #"{"config_differs": true, "code_differs": false, "first_step": 4,"#
            + #" "line": \#(developerMarked("It read a different page.")),"#
            + #" "parts": [{"surface": "skill", "target": "summarise release notes","#
            + #" "before": \#(developerMarked("old")), "after": \#(developerMarked("new")),"#
            + #" "loosens": true}]}"#)
    let shown = recordCompareDifference(difference)
    #expect(shown.firstStep == "The first step that differs is step 4")
    #expect(shown.versions == "They ran with different configs and the same code.")
    #expect(shown.parts.map(\.surface) == [RecordText("skill", look: .mono)])
    #expect(shown.parts.map(\.loosens) == [true])
    let same: RunDifference = try developerRecord(
        #"{"config_differs": false, "code_differs": false, "parts": []}"#)
    #expect(recordCompareDifference(same).firstStep == "No step differs")
    #expect(
        recordCompareDifference(same).versions
            == "They ran with the same config and the same code.")
}

@MainActor @Test func theFirstFailureNamesTheConfigsAroundIt() throws {
    let found: RecordFirstFailureReturns = try developerRecord(
        #"{"config": "8873a0c4e91b", "before": "41d0c7e2a9f3", "at_pos": 3}"#)
    let state = recordCompareState(
        picks: RecordComparePicks(first: nil, second: nil, job: nil), today: .loading,
        compared: .notAsked, found: .loaded(found), store: Store(), now: developerNow,
        zone: developerZone)
    #expect(
        state.finding
            == .loaded(
                RecordCompareFinding(
                    passedOn: RecordText("41d0c7e2a9f3", look: .mono),
                    failedOn: RecordText("8873a0c4e91b", look: .mono))))
    #expect(state.choices.isEmpty)
    #expect(state.difference == .notAsked)
}
