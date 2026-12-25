// Activity while the service offers no jobs or keeps no audit: the page still
// opens, and a run that could not be checked is labelled only where the
// service keeps the audit.

import LinkRecords
import TestKit
import Testing

@testable import Core

@Test func activityOpensWithTheWatchAndTheSessionsAlone() {
    let line = ActivityRoutes.lines.first { $0.route == .activity }
    #expect(line?.needs == ["watch", "sessions"] as Set)
}

@MainActor @Test func anUncheckedRunIsLabelledOnlyWhereTheServiceKeepsTheAudit() {
    let entry: AttentionEntry = ActivityMadeUp.decoded(
        ActivityMadeUp.entry(
            "att_watch", kind: "unchecked_run",
            fields: #", "session": "ses_watch", "run": "run_watch""#))
    let run = ActivityMadeUp.run("run_watch", session: "ses_watch", outcome: "unknown")
    let read: ReadState<RunGetReturns> = .loaded(
        ActivityMadeUp.decoded(#"{"run": \#(run), "at_pos": 1}"#))
    func labels(_ capabilities: [String]) -> Bool? {
        let store = Store()
        store.facts = LinkFacts(hello: MadeUp.hello(capabilities))
        guard
            case .read(let facts) = activityUncheckedState(
                entry, run: read, store: store
            ).run
        else { return nil }
        return facts.labels
    }
    #expect(labels(["link", "watch", "sessions", "audit"]) == true)
    #expect(labels(["link", "watch", "sessions"]) == false)
}
