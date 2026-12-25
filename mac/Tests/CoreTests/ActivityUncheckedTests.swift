// A run that could not be checked, open on the Activity page: how its check
// went, and the acts that take it off the list, from its entry and `run.get`.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let jobEntry: AttentionEntry = ActivityMadeUp.decoded(
    ActivityMadeUp.entry(
        "att_watch", kind: "unchecked_run", since: "2026-12-08T21:00:00Z",
        fields: #", "session": "ses_watch", "run": "run_watch", "job": "release-watch""#))

/// A store whose service keeps the audit, so a run may be labelled.
@MainActor private func auditStore() -> Store {
    let store = Store()
    store.facts = LinkFacts(hello: MadeUp.hello(["link", "watch", "sessions", "audit"]))
    return store
}

private func read(_ fields: String = "") -> ReadState<RunGetReturns> {
    let run = ActivityMadeUp.run(
        "run_watch", session: "ses_watch", outcome: "unknown", fields: fields)
    return .loaded(ActivityMadeUp.decoded(#"{"run": \#(run), "at_pos": 1}"#))
}

@MainActor @Test func theRunSaysItWasNotCheckedAndOffersWhatMovesIt() {
    let detail =
        #"{"source": "harness", "text": "One page did not answer.", "cut": false, "unseen": []}"#
    let open = activityUncheckedState(
        jobEntry, run: read(#""detail": \#(detail),"#), store: auditStore())
    #expect(
        open.opens
            == ActivityLink(route: .job(JobId(rawValue: "release-watch")), words: "Open the job"))
    guard case .read(let facts) = open.run else {
        Issue.record("the run was read")
        return
    }
    #expect(facts.mark == .unknown)
    #expect(facts.check == "Not checked")
    #expect(facts.detail?.text == "One page did not answer.")
    #expect(facts.acts == [.markSeen, .runAgain])
    #expect(facts.labels)
}

@MainActor @Test func aRunSeenOrLabelledIsNotOfferedTheSameAgain() {
    let seen = activityUncheckedState(
        jobEntry, run: read(#""seen": true,"#), store: Store())
    guard case .read(let seenFacts) = seen.run else {
        Issue.record("the run was read")
        return
    }
    #expect(seenFacts.acts == [.runAgain])
    #expect(seenFacts.check == "Not checked. Seen by you")
    let labelled = activityUncheckedState(
        jobEntry, run: read(#""label": "right","#), store: auditStore())
    guard case .read(let labelledFacts) = labelled.run else {
        Issue.record("the run was read")
        return
    }
    #expect(!labelledFacts.labels)
}

@MainActor @Test func aChatsUncheckedRunOpensItsChatAndWaitsForItsRead() {
    let entry: AttentionEntry = ActivityMadeUp.decoded(
        ActivityMadeUp.entry(
            "att_chat", kind: "unchecked_run", fields: #", "session": "ses_fix", "run": "run_fix""#
        ))
    let open = activityUncheckedState(entry, run: .loading, store: Store())
    #expect(
        open.opens
            == ActivityLink(route: .chat(SessionId(rawValue: "ses_fix")), words: "Open the chat"))
    #expect(open.run == .loading)
    let failed = activityUncheckedState(
        entry, run: .failed(.noAnswer), store: Store())
    #expect(failed.run == .failed)
}

@MainActor @Test func anUnfinishedRunSaysWhatWasMissingAndNeverThatItPassed() {
    let missing =
        #"{"source": "model", "text": "No Gmail account", "cut": false, "unseen": []}"#
    let entry: AttentionEntry = ActivityMadeUp.decoded(
        ActivityMadeUp.entry(
            "att_mail", kind: "unfinished_run", since: "2026-12-08T09:00:00Z",
            fields:
                #", "session": "ses_mail", "run": "run_mail", "job": "mail-digest", "said": \#(missing)"#
        ))
    let run = ActivityMadeUp.run("run_mail", session: "ses_mail", outcome: "pass")
    let open = activityUncheckedState(
        entry, run: .loaded(ActivityMadeUp.decoded(#"{"run": \#(run), "at_pos": 1}"#)),
        store: auditStore(), jobsInForce: [JobId(rawValue: "mail-digest")])
    guard case .read(let facts) = open.run else {
        Issue.record("the run was read")
        return
    }
    #expect(facts.mark == .needs && facts.check == "Couldn't finish")
    #expect(facts.detail?.text == "No Gmail account")
    #expect(facts.acts == [.markSeen, .runAgain])
    #expect(!facts.labels)
}

@MainActor @Test func aRemovedJobsFailedRunOffersOnlyMarkAsSeenAndItsChat() {
    let entry: AttentionEntry = ActivityMadeUp.decoded(
        ActivityMadeUp.entry(
            "att_bills", kind: "failed_run", since: "2026-12-08T21:00:00Z",
            fields: #", "session": "ses_bills", "run": "run_bills", "job": "bills-reminder""#))
    let detail =
        #"{"source": "harness", "text": "The model did not answer.", "cut": false, "unseen": []}"#
    func open(_ fields: String, outcome: String) -> ActivityUncheckedState {
        let run = ActivityMadeUp.run(
            "run_bills", session: "ses_bills", outcome: outcome, fields: fields)
        return activityUncheckedState(
            entry, run: .loaded(ActivityMadeUp.decoded(#"{"run": \#(run), "at_pos": 1}"#)),
            store: auditStore(),
            jobsInForce: [JobId(rawValue: "inbox-digest")])
    }
    let failed = open(#""detail": \#(detail),"#, outcome: "fail")
    guard case .read(let facts) = failed.run else {
        Issue.record("the run was read")
        return
    }
    #expect(facts.mark == .fail && facts.check == ActivityWords.failed)
    #expect(facts.detail?.text == "The model did not answer.")
    #expect(facts.acts == [.markSeen])
    #expect(!facts.labels)
    #expect(facts.note == ActivityWords.removedJobsRunNote)
    #expect(
        failed.opens
            == ActivityLink(
                route: .chat(SessionId(rawValue: "ses_bills")), words: ActivityWords.openChat))
    guard case .read(let seen) = open(#""seen": true,"#, outcome: "fail").run else {
        Issue.record("the run was read")
        return
    }
    #expect(seen.acts.isEmpty)
}

@MainActor @Test func aFailedRunOffersMarkAsSeenAndRunningItAgain() {
    let chat: AttentionEntry = ActivityMadeUp.decoded(
        ActivityMadeUp.entry(
            "att_chat", kind: "failed_run", since: "2026-12-03T12:25:00Z",
            fields: #", "session": "ses_chat", "run": "run_chat""#))
    let job: AttentionEntry = ActivityMadeUp.decoded(
        ActivityMadeUp.entry(
            "att_bills", kind: "failed_run",
            fields: #", "session": "ses_bills", "run": "run_bills", "job": "bills-reminder""#))
    func open(
        _ entry: AttentionEntry, jobsInForce: Set<JobId>?, fields: String = ""
    ) -> ActivityUncheckedState {
        let run = ActivityMadeUp.run(
            entry.run?.rawValue ?? "", session: entry.session?.rawValue ?? "", outcome: "fail",
            fields: fields)
        return activityUncheckedState(
            entry, run: .loaded(ActivityMadeUp.decoded(#"{"run": \#(run), "at_pos": 1}"#)),
            store: auditStore(), jobsInForce: jobsInForce)
    }
    let fromChat = open(chat, jobsInForce: [])
    guard case .read(let facts) = fromChat.run else {
        Issue.record("the run was read")
        return
    }
    #expect(facts.mark == .fail && facts.check == ActivityWords.failed)
    #expect(facts.acts == [.markSeen, .runAgain])
    #expect(facts.note == nil)
    #expect(!facts.labels)
    #expect(
        fromChat.opens
            == ActivityLink(route: .chat(SessionId(rawValue: "ses_chat")), words: "Open the chat"))
    // A job in force, or before `job.list` has said: the job's page. Only
    // a job known to be in force may run again.
    let bills = JobId(rawValue: "bills-reminder")
    for (inForce, acts) in [(Set([bills]), [.markSeen, .runAgain]), (nil, [.markSeen])]
        as [(Set<JobId>?, [ActivityUncheckedAct])]
    {
        let fromJob = open(job, jobsInForce: inForce)
        #expect(fromJob.opens == ActivityLink(route: .job(bills), words: "Open the job"))
        guard case .read(let jobFacts) = fromJob.run else {
            Issue.record("the run was read")
            return
        }
        #expect(jobFacts.acts == acts)
    }
    // A run that ended failed, with a verdict no check could reach, is said
    // as failed.
    let run = ActivityMadeUp.run(
        "run_chat", session: "ses_chat", outcome: "unknown", check: "claims",
        fields: #""reason": "failed","#)
    let unreached = activityUncheckedState(
        chat, run: .loaded(ActivityMadeUp.decoded(#"{"run": \#(run), "at_pos": 1}"#)),
        store: auditStore())
    guard case .read(let unreachedFacts) = unreached.run else {
        Issue.record("the run was read")
        return
    }
    #expect(unreachedFacts.mark == .fail && unreachedFacts.check == ActivityWords.failed)
    guard case .read(let seen) = open(chat, jobsInForce: nil, fields: #""seen": true,"#).run
    else {
        Issue.record("the run was read")
        return
    }
    #expect(seen.acts == [.runAgain])
}
