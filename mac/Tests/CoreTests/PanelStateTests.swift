// The menu bar's panel, from the main store: the first two things that need
// the owner, questions closing soonest first, each only a link into the main
// window whatever it asks; the sessions at work with what "Stop" sends; and
// the foot, the state's word with the next job and never the day's spend.
// The data is made up.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:15:04 PM in London.
private let now = Date(timeIntervalSince1970: 1_796_825_704)

private func decoded<Record: Decodable>(_ type: Record.Type, _ json: String) -> Record {
    do {
        return try JSONDecoder().decode(type, from: Data(json.utf8))
    } catch {
        preconditionFailure("A made-up record did not decode: \(error)")
    }
}

private func text(_ words: String) -> String {
    #"{"source": "harness", "text": "\#(words)", "cut": false, "unseen": []}"#
}

/// A thing that needs the owner, of the kind given, in a session and for a
/// question when given.
private func entry(
    _ id: String, kind: String = "question", session: String? = nil, question: String? = nil,
    job: String? = nil
) -> AttentionEntry {
    func field(_ value: String?) -> String { value.map { #""\#($0)""# } ?? "null" }
    return decoded(
        AttentionEntry.self,
        """
        {"id": "\(id)", "kind": "\(kind)", "since": "2026-12-09T14:00:00Z",
         "line": \(text("made-up line \(id)")), "session": \(field(session)),
         "connector": \(kind == "connector_held_back" ? #""made-up""# : "null"),
         "question": \(field(question)), "job": \(field(job))}
        """)
}

/// A status with the questions asking, the sessions working and the next
/// jobs given, and the day's spend set, so a foot that said it would show.
private func status(
    asking: String = "[]", working: String = "[]", nextJobs: String = "[]", keepHere: Bool = false,
    pausedSince: String = "null"
) -> Status {
    decoded(
        Status.self,
        """
        {"state": "serving", "now": "2026-12-09T14:15:04Z", "up_since": "2026-12-09T13:21:00Z",
         "working": \(working), "asking": \(asking),
         "today": {"day": "2026-12-09", "resets_at": "2026-12-10T00:00:00Z", "spent": 400000,
                   "cap": 3000000, "unpriced_calls": 0, "runs": 14, "cap_runs": 100},
         "phone": {"set_up": false, "from_others": 0},
         "heartbeat": {"set_up": false}, "programs": [], "next_jobs": \(nextJobs),
         "results_waiting": 0, "keep_here": \(keepHere),
         "paused_since": \(pausedSince)}
        """)
}

@MainActor private func store(
    _ status: Status, attention: [AttentionEntry] = [], sessions: [Session] = [],
    capabilities: [String] = ["link", "watch", "sessions", "jobs", "privacy"]
) -> Store {
    let store = Store()
    store.facts = LinkFacts(hello: MadeUp.hello(capabilities))
    store.status = status
    store.attention = attention
    for session in sessions { store.sessions[session.id] = session }
    return store
}

@MainActor private func panel(_ store: Store, state: WatcherState = .serving) -> PanelState {
    panelState(store, state: state, now: now, zone: london)
}

@MainActor @Test func theFirstTwoThingsAreShownWithHowManyMore() {
    let entries = (1...8).map { entry("made-up-\($0)", kind: "failed_run", job: "job-\($0)") }
    let state = panel(store(status(), attention: entries))
    #expect(state.needsYouCount == 8)
    #expect(
        state.needsYou.map(\.line.text) == ["made-up line made-up-8", "made-up line made-up-7"])
    #expect(state.more == "and 6 more")
    let two = panel(store(status(), attention: Array(entries.prefix(2))))
    #expect(two.more == nil)
}

@MainActor @Test func questionsThatCloseComeFirstSoonestFirstWithTheirChatAndTime() {
    let chat = MadeUp.session("made-up-chat", with: ["name": .string("Fix the failing date test")])
    let other = MadeUp.session("made-up-other", with: ["name": .string("Invoices")])
    let asking = """
        [{"question": "q-late", "session": "made-up-other", "tool": "web_read",
          "closes_at": "2026-12-09T14:41:00Z"},
         {"question": "q-soon", "session": "made-up-chat", "tool": "git_push",
          "closes_at": "2026-12-09T14:38:00Z"}]
        """
    let state = panel(
        store(
            status(asking: asking),
            attention: [
                entry("failed", kind: "failed_run"), entry("fact", kind: "held_fact"),
                entry("late", session: "made-up-other", question: "q-late"),
                entry("soon", session: "made-up-chat", question: "q-soon"),
            ], sessions: [chat, other]))
    #expect(state.needsYou.map(\.line.text) == ["made-up line soon", "made-up line late"])
    #expect(state.needsYou[0].chat == .named(RecordText("Fix the failing date test")))
    #expect(state.needsYou[0].closes == "Closes at 2:38 PM")
    #expect(state.more == "and 1 more")
}

@MainActor @Test func thePanelHoldsNoAnswerForAnyKindOfQuestionOnlyTheWayToIt() {
    // Whatever a question asks, at whatever level, its row is a link into
    // the chat that asks it; the panel's state has nothing that answers.
    let canWait = ["held_fact", "unchecked_run", "candidate_ready"]
    let kinds =
        AttentionKind.known.map(\.rawValue).filter { !canWait.contains($0) } + ["made_up_kind"]
    let account = NeedsYouPlace.account("made-up").page
    for kind in kinds {
        let state = panel(
            store(
                status(), attention: [entry("e", kind: kind, session: "s", question: "q")]))
        #expect(
            state.needsYou.map(\.opens) == [
                kind == "connector_held_back" ? account : .chat(SessionId(rawValue: "s"))
            ])
    }
}

@MainActor @Test func aThingWithNoChatOpensItsJobItsAccountOrTheStatus() {
    let rows = panel(
        store(
            status(),
            attention: [
                entry("job", kind: "failed_run", job: "release-watch"),
                entry("other", kind: "made_up_kind"),
            ])
    ).needsYou
    #expect(rows.map(\.opens) == [.status, .job(JobId(rawValue: "release-watch"))])
    let connector = panel(store(status(), attention: [entry("c", kind: "connector_held_back")]))
    #expect(connector.needsYou.map(\.opens) == [.connector(server: "made-up")])
}

@MainActor @Test func aSessionAtWorkStopsTheRunThatIsDrawn() {
    let chat = MadeUp.session(
        "made-up-digest", with: ["state": .string("working"), "run": .string("made-up-run")])
    let working = """
        [{"session": "made-up-digest", "step": 3, "since": "2026-12-09T14:02:00Z",
          "job": {"job": "inbox-digest", "kept_here": false, "rehearsal": false}}]
        """
    let state = panel(store(status(working: working), sessions: [chat]))
    #expect(state.working.count == 1)
    #expect(state.working[0].session == SessionId(rawValue: "made-up-digest"))
    #expect(state.working[0].name == .job(RecordText("inbox-digest")))
    #expect(state.working[0].line == "Step 3, began at 2:02 PM")
    #expect(
        state.working[0].stop
            == SessionStopParams(
                session: SessionId(rawValue: "made-up-digest"), run: RunId(rawValue: "made-up-run"))
    )
}

@MainActor @Test func aSessionAtWorkWithNoRunHeldHasNoStop() {
    let working = #"[{"session": "made-up-gone", "step": 1, "since": "2026-12-09T14:02:00Z"}]"#
    let state = panel(store(status(working: working)))
    #expect(state.working[0].name == .chat(.unnamed))
    #expect(state.working[0].stop == nil)
}

@MainActor @Test func theFootIsTheStatesWordAndWhatIsNextWithNoSpend() {
    let next = """
        [{"job": {"job": "tidy-downloads", "kept_here": false, "rehearsal": false},
          "at": "2026-12-09T18:00:00Z"},
         {"job": {"job": "release-watch", "kept_here": false, "rehearsal": false},
          "at": "2026-12-09T15:00:00Z"}]
        """
    let foot = panel(store(status(nextJobs: next))).foot
    #expect(foot.word == "Running")
    #expect(foot.light == .lit)
    #expect(foot.next == PanelNextJob(job: RecordText("release-watch"), at: "3:00 PM"))
    let kept = panel(store(status(nextJobs: next, keepHere: true))).foot
    #expect(kept.word == "Running. Kept on this Mac")
    #expect(panel(store(status()), state: .safeMode).foot.word == "Safe mode")
}

@MainActor @Test func whileEverythingIsPausedNothingIsNextAndTheSwitchSaysSinceWhen() {
    let next = """
        [{"job": {"job": "release-watch", "kept_here": false, "rehearsal": false},
          "at": "2026-12-09T15:00:00Z"}]
        """
    let paused = status(nextJobs: next, pausedSince: #""2026-12-09T14:00:00Z""#)
    let offered = ["link", "watch", "jobs", "pause_work"]
    let state = panel(store(paused, capabilities: offered))
    #expect(state.foot.word == "Paused")
    #expect(state.foot.next == nil)
    #expect(state.pause == PauseShown(on: true, line: "Paused since 2:00 PM", press: .yes))
}

@MainActor @Test func withoutJobsListedTheFootSaysNothingNext() {
    let next = """
        [{"job": {"job": "release-watch", "kept_here": false, "rehearsal": false},
          "at": "2026-12-09T15:00:00Z"}]
        """
    let foot = panel(store(status(nextJobs: next), capabilities: ["link", "watch"])).foot
    #expect(foot == PanelFoot(word: "Running", light: .lit, next: nil))
}

@MainActor @Test func theSwitchShowsWhatTheStatusSays() {
    #expect(!panel(store(status())).keepHere)
    #expect(panel(store(status(keepHere: true))).keepHere)
}
