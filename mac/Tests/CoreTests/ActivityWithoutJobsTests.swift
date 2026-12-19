// Activity while the service offers no jobs: the page opens on Needs you
// alone, from the watched records the side menu counts, and a run that could
// not be checked is labelled only where the service keeps the audit.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// 14:16:04 on Wednesday 9 December 2026, in London.
private let now = Date(timeIntervalSince1970: 1_796_825_764)

/// A store holding what needs the owner: a fact for Memory, then a run that
/// could not be checked and a chat's question for Activity.
@MainActor private func storeNeedingYou() -> Store {
    let store = Store()
    store.attention = [
        ActivityMadeUp.decoded(ActivityMadeUp.entry("att_fact", kind: "held_fact")),
        ActivityMadeUp.decoded(
            ActivityMadeUp.entry(
                "att_watch", kind: "unchecked_run",
                fields: #", "session": "ses_watch", "run": "run_watch""#)),
        ActivityMadeUp.decoded(
            ActivityMadeUp.entry(
                "att_push", kind: "question", fields: #", "session": "ses_fix""#)),
    ]
    return store
}

@MainActor @Test func withoutJobsTheBoardIsNeedsYouFromWhatTheSideMenuCounts() {
    let store = storeNeedingYou()
    guard
        case .columns(let columns) = activityBoardWithoutJobs(
            store: store, now: now, zone: london)
    else {
        Issue.record("The board was not drawn")
        return
    }
    #expect(columns.map(\.kind) == [.needsYou])
    // Memory's fact is left to Memory, and the question comes first, as the
    // board puts it.
    #expect(columns.first?.cards.map(\.id) == ["needs att_push", "needs att_watch"])
}

@MainActor @Test func withoutJobsADrawerFromNeedsYouStaysWhileItsEntryDoes() {
    let store = storeNeedingYou()
    let opened = ActivityOpened.unchecked(RunId(rawValue: "run_watch"))
    let drawer = activityDrawer(opened, on: activityNeedsYouWithoutJobs(store))
    guard case .unchecked(let entry, _) = drawer else {
        Issue.record("The drawer was not drawn")
        return
    }
    #expect(entry.id == "att_watch")
    store.attention = []
    #expect(activityDrawer(opened, on: activityNeedsYouWithoutJobs(store)) == nil)
}

@Test func activityOpensWithTheWatchAndTheSessionsAlone() {
    let line = ActivityRoutes.lines.first { $0.route == .activity }
    #expect(line?.needs == ["watch", "sessions"] as Set)
}

@MainActor @Test func anUncheckedRunIsLabelledOnlyWhereTheServiceKeepsTheAudit() {
    let entry = storeNeedingYou().attention[1]
    let run = ActivityMadeUp.run("run_watch", session: "ses_watch", outcome: "unknown")
    let read: ReadState<RunGetReturns> = .loaded(
        ActivityMadeUp.decoded(#"{"run": \#(run), "at_pos": 1}"#))
    func labels(_ capabilities: [String]) -> Bool? {
        let store = Store()
        store.facts = LinkFacts(hello: MadeUp.hello(capabilities))
        guard
            case .read(let facts) = activityUncheckedState(
                entry, run: read, store: store, now: now, zone: london
            ).run
        else { return nil }
        return facts.labels
    }
    #expect(labels(["link", "watch", "sessions", "audit"]) == true)
    #expect(labels(["link", "watch", "sessions"]) == false)
}
