// The drawer of a run that could not be checked: how its check went, and
// the acts that move it out of Needs you, from the board's entry and
// `run.get`.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// 14:16:04 on Wednesday 9 December 2026, in London.
private let now = Date(timeIntervalSince1970: 1_796_825_764)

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

@MainActor @Test func theDrawerSaysTheRunWasNotCheckedAndOffersWhatMovesIt() {
    let detail =
        #"{"source": "harness", "text": "One page did not answer.", "cut": false, "unseen": []}"#
    let drawer = activityUncheckedState(
        jobEntry, run: read(#""detail": \#(detail),"#), store: auditStore(), now: now,
        zone: london)
    #expect(drawer.title == .record(RecordText("release-watch")))
    #expect(drawer.when == "Tue 21:00")
    #expect(
        drawer.opens
            == ActivityLink(route: .job(JobId(rawValue: "release-watch")), words: "Open the job"))
    guard case .read(let facts) = drawer.run else {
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
        jobEntry, run: read(#""seen": true,"#), store: Store(), now: now, zone: london)
    guard case .read(let seenFacts) = seen.run else {
        Issue.record("the run was read")
        return
    }
    #expect(seenFacts.acts == [.runAgain])
    #expect(seenFacts.check == "Not checked. Seen by you")
    let labelled = activityUncheckedState(
        jobEntry, run: read(#""label": "right","#), store: auditStore(), now: now,
        zone: london)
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
    let store = Store()
    store.sessions = [
        SessionId(rawValue: "ses_fix"):
            ActivityMadeUp.session("ses_fix", name: "Fix the failing date test")
    ]
    let drawer = activityUncheckedState(entry, run: .loading, store: store, now: now, zone: london)
    #expect(drawer.title == .record(RecordText("Fix the failing date test")))
    #expect(
        drawer.opens
            == ActivityLink(route: .chat(SessionId(rawValue: "ses_fix")), words: "Open the chat"))
    #expect(drawer.run == .loading)
    let failed = activityUncheckedState(
        entry, run: .failed(.noAnswer), store: store, now: now, zone: london)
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
    let drawer = activityUncheckedState(
        entry, run: .loaded(ActivityMadeUp.decoded(#"{"run": \#(run), "at_pos": 1}"#)),
        store: auditStore(), now: now, zone: london, jobsInForce: [JobId(rawValue: "mail-digest")])
    guard case .read(let facts) = drawer.run else {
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
    func drawer(_ fields: String, outcome: String) -> ActivityUncheckedState {
        let run = ActivityMadeUp.run(
            "run_bills", session: "ses_bills", outcome: outcome, fields: fields)
        return activityUncheckedState(
            entry, run: .loaded(ActivityMadeUp.decoded(#"{"run": \#(run), "at_pos": 1}"#)),
            store: auditStore(), now: now, zone: london,
            jobsInForce: [JobId(rawValue: "inbox-digest")])
    }
    let failed = drawer(#""detail": \#(detail),"#, outcome: "fail")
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
    guard case .read(let seen) = drawer(#""seen": true,"#, outcome: "fail").run else {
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
    func drawer(
        _ entry: AttentionEntry, jobsInForce: Set<JobId>?, fields: String = ""
    ) -> ActivityUncheckedState {
        let run = ActivityMadeUp.run(
            entry.run?.rawValue ?? "", session: entry.session?.rawValue ?? "", outcome: "fail",
            fields: fields)
        return activityUncheckedState(
            entry, run: .loaded(ActivityMadeUp.decoded(#"{"run": \#(run), "at_pos": 1}"#)),
            store: auditStore(), now: now, zone: london, jobsInForce: jobsInForce)
    }
    let fromChat = drawer(chat, jobsInForce: [])
    guard case .read(let facts) = fromChat.run else {
        Issue.record("the run was read")
        return
    }
    #expect(facts.mark == .fail && facts.check == ActivityWords.failed)
    #expect(facts.acts == [.markSeen, .runAgain])
    #expect(facts.note == ActivityWords.failedNote)
    #expect(!facts.labels)
    #expect(fromChat.when == "Thu 12:25")
    #expect(
        fromChat.opens
            == ActivityLink(route: .chat(SessionId(rawValue: "ses_chat")), words: "Open the chat"))
    // A job in force, or before `job.list` has said: the job's page. Only
    // a job known to be in force may run again.
    let bills = JobId(rawValue: "bills-reminder")
    for (inForce, acts) in [(Set([bills]), [.markSeen, .runAgain]), (nil, [.markSeen])]
        as [(Set<JobId>?, [ActivityUncheckedAct])]
    {
        let fromJob = drawer(job, jobsInForce: inForce)
        #expect(fromJob.opens == ActivityLink(route: .job(bills), words: "Open the job"))
        guard case .read(let jobFacts) = fromJob.run else {
            Issue.record("the run was read")
            return
        }
        #expect(jobFacts.acts == acts)
    }
    guard case .read(let seen) = drawer(chat, jobsInForce: nil, fields: #""seen": true,"#).run
    else {
        Issue.record("the run was read")
        return
    }
    #expect(seen.acts == [.runAgain])
}

@MainActor @Test func theRunsDrawerStaysOnlyWhileNeedsYouHoldsIt() {
    let opened = activityOpened(.object(["unchecked": .string("run_watch")]))
    #expect(opened == .unchecked(RunId(rawValue: "run_watch")))
    let entry = ActivityMadeUp.entry(
        "att_watch", kind: "unchecked_run", since: "2026-12-08T21:00:00Z",
        fields: #", "session": "ses_watch", "run": "run_watch", "job": "release-watch""#)
    let board = ActivityMadeUp.board(needsYou: [entry])
    #expect(
        opened.flatMap { activityDrawer($0, on: board) }
            == .unchecked(jobEntry, RunId(rawValue: "run_watch")))
    // Marked as seen, run again or labelled: the board moves it, and the
    // drawer closes.
    #expect(opened.flatMap { activityDrawer($0, on: ActivityMadeUp.board()) } == nil)
    // A failed run opens here too, and the drawer stays while Needs you
    // holds it.
    let failedEntry = ActivityMadeUp.entry(
        "att_watch", kind: "failed_run", fields: #", "run": "run_watch""#)
    let failed = ActivityMadeUp.board(needsYou: [failedEntry])
    #expect(
        opened.flatMap { activityDrawer($0, on: failed) }
            == .unchecked(ActivityMadeUp.decoded(failedEntry), RunId(rawValue: "run_watch")))
    let unfinished = ActivityMadeUp.board(needsYou: [
        ActivityMadeUp.entry("att_watch", kind: "unfinished_run", fields: #", "run": "run_watch""#)
    ])
    #expect(opened.flatMap { activityDrawer($0, on: unfinished) } != nil)
    let other = ActivityMadeUp.board(needsYou: [
        ActivityMadeUp.entry("att_other", kind: "question", fields: #", "run": "run_watch""#)
    ])
    #expect(opened.flatMap { activityDrawer($0, on: other) } == nil)
    guard
        case .columns(let columns) = activityBoardState(
            .loaded(board), store: Store(), now: now, zone: london)
    else {
        Issue.record("the board was read")
        return
    }
    let card = columns[2].cards[0]
    #expect(activityIsOpen(card, opened))
    #expect(!activityIsOpen(card, .unchecked(RunId(rawValue: "run_other"))))
}

@Test func theRunsDrawerStaysWhileTheBoardIsReadAgain() {
    let opened = ActivityOpened.unchecked(RunId(rawValue: "run_watch"))
    let drawn = ActivityDrawer.unchecked(jobEntry, RunId(rawValue: "run_watch"))
    #expect(activityDrawerShown(opened, on: nil, last: drawn) == drawn)
    let other = ActivityOpened.unchecked(RunId(rawValue: "run_other"))
    #expect(activityDrawerShown(other, on: nil, last: drawn) == nil)
    let dueOpened = ActivityOpened.upNext(
        job: JobId(rawValue: "release-watch"), at: Time(text: "2026-12-09T15:00:00Z")!)
    #expect(activityDrawerShown(dueOpened, on: nil, last: drawn) == nil)
}
