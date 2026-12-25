// What finished, folded under the Activity page's list.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

@MainActor struct ActivityFinishedTests {
    private let zone = DrawingZone(ownerZone: "UTC", orThisMacs: "UTC")
    /// Wednesday, December 9, 2026, 2:16 PM.
    private let now = Time(text: "2026-12-09T14:16:00Z")!.date

    @Test func eachChatIsOneRowTheNewestFirstAndJobsAreCounted() {
        let store = Store()
        for id in ["trip", "notes"] {
            store.sessions[SessionId(rawValue: id)] = ActivityMadeUp.session(
                id, name: "Made-up \(id)")
        }
        let today = ActivityMadeUp.board(done: [
            run("r1", "trip", "2026-12-09T09:00:00Z"), run("r2", "trip", "2026-12-09T11:00:00Z"),
            run("r3", "digest", "2026-12-09T09:00:00Z", job: "inbox-digest"),
        ])
        let yesterday = ActivityMadeUp.board(done: [
            run("r4", "notes", "2026-12-08T18:00:00Z"), run("r5", "gone", "2026-12-08T19:00:00Z"),
            run("r6", "digest-2", "2026-12-08T09:00:00Z", job: "inbox-digest"),
        ])
        // Read out of order, as two reads answer.
        let found = activityFinished(
            [.loaded(yesterday), .loaded(today)], store: store, now: now, zone: zone)
        guard case .finished(let chats, let jobRuns) = found else {
            Issue.record("both days were read")
            return
        }
        #expect(chats.map(\.session.rawValue) == ["trip", "gone", "notes"])
        #expect(chats.map(\.when.text) == ["11:00 AM", "Tue 7:00 PM", "Tue 6:00 PM"])
        #expect(chats[1].name == JobsLine("A chat with no words yet"))
        #expect(jobRuns == 2)
    }

    @Test func aChatUnderAJobsResultIsNamedByTheJob() {
        let store = Store()
        let job = Json.object([
            "job": .string("inbox-digest"), "private": .bool(false), "rehearsal": .bool(false),
        ])
        let session = MadeUp.session("digest", with: ["job": job])
        store.sessions[session.id] = session
        // A reply to a result is a run of the chat, so the run names no job.
        let today = ActivityMadeUp.board(done: [run("r1", "digest", "2026-12-09T09:00:00Z")])
        let found = activityFinished([.loaded(today)], store: store, now: now, zone: zone)
        guard case .finished(let chats, _) = found else {
            Issue.record("the day was read")
            return
        }
        #expect(chats.map(\.name) == [JobsLine([.record(RecordText("Inbox digest"))])])
        #expect(
            ActivityNames(store: store).title(job: nil, session: session.id)
                == .record(RecordText("Inbox digest")))
    }

    @Test func aDayNotReadIsNeverShownAsNothing() {
        let store = Store()
        let failure = ReadFailure.noAnswer
        let read = ReadState.loaded(ActivityMadeUp.board())
        #expect(
            activityFinished([read, .loading], store: store, now: now, zone: zone) == .loading)
        #expect(
            activityFinished([read, .notAsked], store: store, now: now, zone: zone) == .loading)
        #expect(
            activityFinished([read, .failed(failure)], store: store, now: now, zone: zone)
                == .failed)
    }

    @Test func theDaysAreTheOwnersTodayAndTheOnesBefore() {
        let kolkata = DrawingZone(ownerZone: "Asia/Kolkata", orThisMacs: "UTC")
        // Already Thursday there.
        let late = Time(text: "2026-12-09T20:00:00Z")!.date
        #expect(
            activityFinishedDays(1, now: late, in: kolkata).map(\.rawValue) == [
                "2026-12-10", "2026-12-09",
            ])
        #expect(activityFinishedDays(3, now: now, in: zone).count == 4)
    }

    private func run(_ id: String, _ session: String, _ ended: String, job: String? = nil) -> String
    {
        let named = job.map { #""job": \#(ActivityMadeUp.jobName($0)),"# } ?? ""
        return ActivityMadeUp.run(
            id, session: session, outcome: "pass", fields: #"\#(named) "ended_at": "\#(ended)","#)
    }
}
