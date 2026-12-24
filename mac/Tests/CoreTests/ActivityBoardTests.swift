// The board of "Activity": its five columns all come from one
// `activity.board` answer, what feeds that read, a job's question offering
// answers only while it is open, and the words each column's cards say.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// 14:16:04 on Wednesday 9 December 2026, in London.
private let now = Date(timeIntervalSince1970: 1_796_825_764)

@MainActor private func columns(
    _ board: ActivityBoardReturns, store: Store = Store(), jobsInForce: Set<JobId>? = nil
) -> [ActivityColumn] {
    guard
        case .columns(let columns) = activityBoardState(
            .loaded(board), store: store, now: now, zone: london, jobsInForce: jobsInForce)
    else {
        Issue.record("The board was not drawn")
        return []
    }
    return columns
}

@MainActor private func cards(_ kind: ActivityColumnKind, _ columns: [ActivityColumn])
    -> [ActivityBoardCard]
{
    columns.first { $0.kind == kind }?.cards ?? []
}

@MainActor @Test func allFiveColumnsComeFromOneBoardAnswer() {
    let board = ActivityMadeUp.board(
        upNext: [ActivityMadeUp.due("release-watch", at: "2026-12-09T15:00:00Z")],
        running: [
            ActivityMadeUp.working(
                "ses_digest", job: "inbox-digest", step: 3, since: "2026-12-09T14:15:00Z")
        ],
        needsYou: [ActivityMadeUp.entry("att_bills", kind: "failed_run")],
        done: [ActivityMadeUp.run("run_notes", session: "ses_notes", outcome: "pass")],
        didNotRun: [
            ActivityMadeUp.occurrence(
                "occ_1", job: "release-watch", due: "2026-12-09T01:00:00Z", state: "skipped",
                reason: "collapsed")
        ])
    // The store holds other things that need the owner. The board never
    // mixes them in: its column is the answer's.
    let store = Store()
    store.attention = [
        ActivityMadeUp.decoded(ActivityMadeUp.entry("att_store_only", kind: "question"))
    ]
    let drawn = columns(board, store: store)
    #expect(drawn.map(\.kind) == [.upNext, .running, .needsYou, .done, .didNotRun])
    #expect(cards(.upNext, drawn).map(\.id) == ["due release-watch 2026-12-09T15:00:00Z"])
    #expect(cards(.running, drawn).map(\.id) == ["running ses_digest"])
    #expect(cards(.needsYou, drawn).map(\.id) == ["needs att_bills"])
    #expect(cards(.done, drawn).map(\.id) == ["done run_notes"])
    #expect(cards(.didNotRun, drawn).map(\.id) == ["missed occ_1"])
}

@Test func aDayLookedBackOnShowsNothingUpNextAndTheRestAsItCame() {
    let board = ActivityMadeUp.board(
        upNext: [ActivityMadeUp.due("release-watch", at: "2026-12-10T15:00:00Z")],
        done: [ActivityMadeUp.run("run_notes", session: "ses_notes", outcome: "pass")])
    guard case .loaded(let back) = activityLookingBack(.loaded(board)) else {
        Issue.record("the board was read")
        return
    }
    #expect(back.upNext.isEmpty)
    #expect(back.done == board.done && back.atPos == board.atPos)
    #expect(activityLookingBack(.loading) == .loading)
}

@MainActor @Test func aBoardNotYetReadIsLoadingAndOneThatFailedSaysSo() {
    let store = Store()
    #expect(activityBoardState(.notAsked, store: store, now: now, zone: london) == .loading)
    #expect(activityBoardState(.loading, store: store, now: now, zone: london) == .loading)
    #expect(
        activityBoardState(.failed(.noAnswer), store: store, now: now, zone: london) == .failed)
}

@MainActor @Test func theBoardsReadGoesAgainOnItsMarksAStatusSignalAndARun() {
    guard let row = readFeedRows.first(where: { $0.read == "activity.board" }) else {
        Issue.record("The board has no row")
        return
    }
    let store = Store()
    let fed = { (arrival: ReadArrival) in row.feeds(arrival, .null, store) }
    for mark in ["attention", "jobs", "job_runs"] {
        #expect(fed(.marksMoved([mark])), "\(mark)")
    }
    #expect(!fed(.marksMoved(["memory", "skills"])))
    #expect(fed(.statusSignal))
    #expect(
        fed(.run(ActivityMadeUp.decoded(ActivityMadeUp.run("run_1", session: "s", outcome: nil)))))
    let item: Item = ActivityMadeUp.decoded(
        #"{"kind": "message", "id": "i", "at": "2026-12-09T14:00:00Z", "text": \#(ActivityMadeUp.harnessText), "sent_from": "mac", "kept": false, "taken_back": false}"#
    )
    #expect(!fed(.item(item, in: SessionId(rawValue: "s"))))
}

@MainActor @Test func aJobsQuestionOffersAnswersOnlyWhileItIsOpen() {
    let entry = ActivityMadeUp.entry(
        "att_rota", kind: "question",
        fields: #", "session": "ses_rota", "question": "q_rota", "job": "flat-rota""#)
    let board = ActivityMadeUp.board(needsYou: [entry])
    let store = Store()
    store.openQuestions = [
        QuestionId(rawValue: "q_rota"):
            ActivityMadeUp.question("q_rota", session: "ses_rota", job: "flat-rota")
    ]
    let open = cards(.needsYou, columns(board, store: store))
    #expect(open.first?.opens == .question(QuestionId(rawValue: "q_rota")))
    #expect(open.first?.foot.when == "by 21:00")
    // The same entry once the question has closed: the card opens the job's
    // chat, which says how it ended, and offers no answer.
    let closed = cards(.needsYou, columns(board, store: Store()))
    #expect(closed.first?.opens == .route(.chat(SessionId(rawValue: "ses_rota"))))
    #expect(closed.first?.foot.when == "since 09:00")
}

@MainActor @Test func aChatsQuestionOpensItsChat() {
    let entry = ActivityMadeUp.entry(
        "att_push", kind: "question",
        fields: #", "session": "ses_fix", "question": "q_push""#)
    let store = Store()
    store.openQuestions = [
        QuestionId(rawValue: "q_push"): ActivityMadeUp.question(
            "q_push", session: "ses_fix", job: nil)
    ]
    store.sessions = [
        SessionId(rawValue: "ses_fix"):
            ActivityMadeUp.session("ses_fix", name: "Fix the failing date test")
    ]
    let card = cards(.needsYou, columns(ActivityMadeUp.board(needsYou: [entry]), store: store))[0]
    #expect(card.opens == .route(.chat(SessionId(rawValue: "ses_fix"))))
    #expect(card.title == .record(RecordText("Fix the failing date test")))
    #expect(card.foot.kind == .words("Chat"))
    #expect(card.mark == .needs)
}

@MainActor @Test func anOpenQuestionsCardAsksAsItsCardInTheChatAsks() {
    let entry = ActivityMadeUp.entry(
        "att_save", kind: "question",
        fields: #", "session": "ses_fix", "question": "q_save""#)
    let target = #"{"source": "model", "text": "spoon-note.txt", "cut": false, "unseen": []}"#
    let store = Store()
    let question = ActivityMadeUp.question(
        "q_save", session: "ses_fix", job: nil, label: "wrote_file", target: target)
    store.openQuestions = [QuestionId(rawValue: "q_save"): question]
    let board = ActivityMadeUp.board(needsYou: [entry])
    let card = cards(.needsYou, columns(board, store: store))[0]
    #expect(card.line == .question(.asks("Save this file?", target: question.target)))
    // Once the question has closed, the store holds it no longer, and the
    // card keeps the service's line.
    let closed = cards(.needsYou, columns(board, store: Store()))[0]
    #expect(
        closed.line
            == .marked(MarkedText(text: "made-up line", source: .harness, unseen: [], cut: false)))
}

@MainActor @Test func aRunThatCouldNotBeCheckedOpensItsDrawer() {
    let entry = ActivityMadeUp.entry(
        "att_unchecked", kind: "unchecked_run", since: "2026-12-08T21:00:00Z",
        fields: #", "run": "run_watch", "job": "release-watch""#)
    let card = cards(.needsYou, columns(ActivityMadeUp.board(needsYou: [entry])))[0]
    #expect(card.opens == .unchecked(RunId(rawValue: "run_watch")))
    #expect(card.mark == .unknown)
    #expect(card.foot == ActivityFoot(kind: .words("Job"), when: "Tue 21:00"))
}

@MainActor @Test func onlyAPassIsSaidAsDone() {
    let runs = [
        ActivityMadeUp.run("run_a", session: "s", outcome: "pass", strength: "verifies"),
        ActivityMadeUp.run("run_b", session: "s", outcome: "pass", strength: "necessary_only"),
        ActivityMadeUp.run("run_c", session: "s", outcome: "fail"),
        ActivityMadeUp.run("run_d", session: "s", outcome: "unknown"),
        ActivityMadeUp.run("run_e", session: "s", outcome: "unknown", fields: #""seen": true,"#),
    ]
    let done = cards(.done, columns(ActivityMadeUp.board(done: runs)))
    #expect(
        done.map(\.line) == [
            .words("Verified"), .words("Check passed"), .words("Failed"),
            .words("Not checked"), .words("Not checked. Seen by you"),
        ])
    #expect(done.map(\.mark) == [.pass, .light, .fail, .unknown, .unknown])
}

@MainActor @Test func aPassOfTheBuiltInCheckSaysWhatTheRunDid() {
    let job = #""job": {"job": "bills", "private": false, "rehearsal": false},"#
    func run(_ id: String, _ fields: String) -> String {
        ActivityMadeUp.run(
            id, session: "s", outcome: "pass", strength: "necessary_only", check: "claims",
            fields: fields)
    }
    let runs = [
        run("run_answer", ""), run("run_wrote", #""changes": 3,"#), run("run_job", job),
    ]
    let done = cards(.done, columns(ActivityMadeUp.board(done: runs)))
    #expect(done.map(\.line) == [.words("Answered"), .words("3 changes"), .words("Ran")])
}

@MainActor @Test func aPassWorthASecondLookIsFlaggedUntilItIsSeen() {
    let reason =
        #""second_look": [{"reason": "ran_late", "line": \#(ActivityMadeUp.harnessText)}],"#
    let runs = [
        ActivityMadeUp.run("run_late", session: "s", outcome: "pass", fields: reason),
        ActivityMadeUp.run(
            "run_seen", session: "s", outcome: "pass", fields: reason + #""seen": true,"#),
    ]
    let done = cards(.done, columns(ActivityMadeUp.board(done: runs)))
    #expect(done.map(\.flag?.words) == ["Worth a second look", nil])
}

@MainActor @Test func theFlagSaysWhyThePassIsWorthASecondLook() {
    func looks(_ reasons: String...) -> String {
        let each = reasons.map { #"{"reason": "\#($0)", "line": \#(ActivityMadeUp.harnessText)}"# }
        return #""second_look": [\#(each.joined(separator: ", "))],"#
    }
    let runs = [
        ActivityMadeUp.run(
            "run_new", session: "s", outcome: "pass", fields: looks("first_after_change")),
        ActivityMadeUp.run(
            "run_two", session: "s", outcome: "pass", fields: looks("ran_late", "moved_up")),
        ActivityMadeUp.run(
            "run_later", session: "s", outcome: "pass", fields: looks("a_reason_from_later")),
    ]
    let done = cards(.done, columns(ActivityMadeUp.board(done: runs)))
    #expect(
        done.map { $0.flag?.why } == [
            [.words("First run since a change")], [.words("Ran late, and 1 more")],
            [.value(RecordText("a_reason_from_later", look: .mono))],
        ])
}

@MainActor @Test func timesInARowThatDidNotRunForOneReasonAreOneCard() {
    let missed = [
        ActivityMadeUp.occurrence(
            "occ_1", job: "release-watch", due: "2026-12-09T01:00:00Z", state: "skipped",
            reason: "collapsed"),
        ActivityMadeUp.occurrence(
            "occ_3", job: "release-watch", due: "2026-12-09T03:00:00Z", state: "skipped",
            reason: "collapsed"),
        ActivityMadeUp.occurrence(
            "occ_tidy", job: "tidy-downloads", due: "2026-12-09T02:00:00Z", state: "refused",
            reason: "a_reason_from_later"),
    ]
    let drawn = cards(.didNotRun, columns(ActivityMadeUp.board(didNotRun: missed)))
    #expect(drawn.map(\.id) == ["missed occ_1", "missed occ_tidy"])
    #expect(
        drawn[0].line
            == .words("Skipped at 01:00 and 03:00. A later time ran in its place."))
    // A reason this app does not know is drawn as its own text.
    #expect(
        drawn[1].line
            == .said([
                .words("Not run at 02:00."), .words(" "),
                .value(RecordText("a_reason_from_later", look: .mono)),
            ]))
}

@MainActor @Test func whatIsDueSaysWhenAndASkippedTimeSaysSo() {
    let due = [
        ActivityMadeUp.due("release-watch", at: "2026-12-09T15:00:00Z"),
        ActivityMadeUp.due("tidy-downloads", at: "2026-12-10T02:00:00Z", skipped: true),
    ]
    let drawn = cards(.upNext, columns(ActivityMadeUp.board(upNext: due)))
    #expect(
        drawn.map(\.line) == [
            .words("At 15:00"), .words("Tomorrow at 02:00. Skipped by you"),
        ])
    #expect(drawn[0].opens == .dueTime(ActivityMadeUp.decoded(due[0])))
}

@MainActor @Test func aRunningCardCountsItsMinutesAndStopsTheSessionsOpenRun() {
    let working = ActivityMadeUp.working(
        "ses_digest", job: "inbox-digest", step: 3, since: "2026-12-09T14:15:00Z")
    let store = Store()
    store.sessions = [
        SessionId(rawValue: "ses_digest"):
            ActivityMadeUp.decoded(
                #"""
                {"id": "ses_digest", "session_kind": "job", "began_on": "mac",
                 "reply_place": "mac", "private": false, "read_outside": false, "mode": "auto",
                 "started_at": "2026-12-09T14:15:00Z", "last_at": "2026-12-09T14:16:00Z",
                 "state": "working", "run": "run_digest"}
                """#)
    ]
    let card = cards(.running, columns(ActivityMadeUp.board(running: [working]), store: store))[0]
    #expect(card.title == .record(RecordText("inbox-digest")))
    #expect(card.line == .words("Step 3"))
    #expect(card.foot == ActivityFoot(kind: .words("Job"), when: "1 min"))
    #expect(
        card.stops
            == ActivityStop(
                session: SessionId(rawValue: "ses_digest"), run: RunId(rawValue: "run_digest")))
    // A job's run opens its details in a drawer beside the board.
    #expect(card.opens == .running(card.stops!))
    // With the session not held, there is no run to name, so no stop, and
    // the card opens the job's chat.
    let bare = cards(.running, columns(ActivityMadeUp.board(running: [working])))[0]
    #expect(bare.stops == nil)
    #expect(bare.opens == .route(.chat(SessionId(rawValue: "ses_digest"))))
    // A chat at work opens the chat.
    let chat = ActivityMadeUp.working(
        "ses_digest", job: nil, step: 3, since: "2026-12-09T14:15:00Z")
    let chatCard = cards(.running, columns(ActivityMadeUp.board(running: [chat]), store: store))[0]
    #expect(chatCard.opens == .route(.chat(SessionId(rawValue: "ses_digest"))))
    // Once the store has the run as ended, a stop would stop nothing.
    store.runs = [
        RunId(rawValue: "run_digest"):
            ActivityMadeUp.decoded(
                ActivityMadeUp.run("run_digest", session: "ses_digest", outcome: "pass"))
    ]
    let ended = cards(.running, columns(ActivityMadeUp.board(running: [working]), store: store))
    #expect(ended[0].stops == nil)
}

@Test func theBoardOffersTodayAndTheSixDaysBefore() {
    let days = activityDayChoices(now: now, in: london)
    #expect(
        days.map(\.words) == [
            "Today", "Yesterday", "Mon 7 Dec", "Sun 6 Dec", "Sat 5 Dec", "Fri 4 Dec", "Thu 3 Dec",
        ])
    #expect(days.first?.day == Day(rawValue: "2026-12-09"))
    #expect(days.last?.day == Day(rawValue: "2026-12-03"))
}

@Test func aMomentIsSaidNearToday() {
    let at = { (text: String) in Time(text: text)?.date ?? .distantPast }
    #expect(activityMoment(at("2026-12-09T09:00:00Z"), now: now, in: london) == "09:00")
    #expect(activityMoment(at("2026-12-08T21:00:00Z"), now: now, in: london) == "Tue 21:00")
    #expect(activityMoment(at("2026-12-03T10:00:00Z"), now: now, in: london) == "Thu 10:00")
    #expect(activityMoment(at("2026-12-15T10:00:00Z"), now: now, in: london) == "Tue 10:00")
    #expect(activityMoment(at("2026-12-02T10:00:00Z"), now: now, in: london) == "2 Dec, 10:00")
    #expect(activityMoment(at("2026-11-20T21:00:00Z"), now: now, in: london) == "20 Nov, 21:00")
    #expect(activityDue(at("2026-12-09T15:00:00Z"), now: now, in: london) == "At 15:00")
    #expect(activityDue(at("2026-12-10T02:00:00Z"), now: now, in: london) == "Tomorrow at 02:00")
    #expect(activityDue(at("2026-12-12T02:00:00Z"), now: now, in: london) == "Sat at 02:00")
}

@MainActor @Test func eachThingThatWaitsOpensItsOwnPlace() {
    let entries = [
        ActivityMadeUp.entry(
            "att_bills", kind: "failed_run",
            fields: #", "session": "ses_bills", "run": "run_bills", "job": "bills-reminder""#),
        ActivityMadeUp.entry(
            "att_skill", kind: "candidate_ready", fields: #", "candidate": "cfg_7""#),
        ActivityMadeUp.entry("att_any_skill", kind: "candidate_ready"),
        ActivityMadeUp.entry("att_fact", kind: "held_fact", fields: #", "memory": "mem_4""#),
        ActivityMadeUp.entry(
            "att_gmail", kind: "connector_held_back", fields: #", "connector": "gmail""#),
        ActivityMadeUp.entry("att_sign_in", kind: "sign_in_ending"),
        ActivityMadeUp.entry("att_new", kind: "made_up_kind", fields: #", "session": "ses_new""#),
        ActivityMadeUp.entry("att_none", kind: "made_up_kind"),
    ]
    let opens = cards(.needsYou, columns(ActivityMadeUp.board(needsYou: entries))).map(\.opens)
    #expect(
        opens == [
            .route(.job(JobId(rawValue: "bills-reminder"))),
            .route(.candidate(ConfigId(rawValue: "cfg_7"))),
            .route(.improvement),
            .route(.memoryFact(MemoryId(rawValue: "mem_4"))),
            .route(.connector(server: "gmail")),
            .route(.connections),
            .route(.chat(SessionId(rawValue: "ses_new"))),
            .nothing,
        ])
}

@MainActor @Test func aRemovedJobsFailedRunOpensInTheDrawer() {
    let failed = ActivityMadeUp.board(needsYou: [
        ActivityMadeUp.entry(
            "att_bills", kind: "failed_run",
            fields: #", "session": "ses_bills", "run": "run_bills", "job": "bills-reminder""#)
    ])
    func opens(_ jobsInForce: Set<JobId>?) -> ActivityOpening? {
        cards(.needsYou, columns(failed, jobsInForce: jobsInForce)).first?.opens
    }
    let bills = JobId(rawValue: "bills-reminder")
    // In force, or not known yet: the job's page, as before.
    #expect(opens([bills]) == .route(.job(bills)))
    #expect(opens(nil) == .route(.job(bills)))
    // Removed: the run's drawer, as the job has no page.
    #expect(opens([JobId(rawValue: "inbox-digest")]) == .unchecked(RunId(rawValue: "run_bills")))
    #expect(opens([]) == .unchecked(RunId(rawValue: "run_bills")))
}

@Test func aRunsDrawerStaysWhileRunningListsItsSession() {
    let stop = ActivityStop(
        session: SessionId(rawValue: "ses_digest"), run: RunId(rawValue: "run_digest"))
    let local: Json = .object([
        "running": .object(["session": .string("ses_digest"), "run": .string("run_digest")])
    ])
    #expect(activityOpened(local) == .running(stop))
    #expect(activityOpened(.object(["running": .string("run_digest")])) == nil)
    let working = ActivityMadeUp.working(
        "ses_digest", job: "inbox-digest", step: 3, since: "2026-12-09T14:15:00Z")
    let board = ActivityMadeUp.board(running: [working])
    #expect(activityDrawer(.running(stop), on: board) == .running(stop))
    // The run ended: Running no longer lists the session, and the drawer
    // closes.
    #expect(activityDrawer(.running(stop), on: ActivityMadeUp.board()) == nil)
    // Kept while the board is read again, only while it is the one open.
    let other = ActivityStop(
        session: SessionId(rawValue: "ses_other"), run: RunId(rawValue: "run_other"))
    #expect(activityDrawerShown(.running(stop), on: nil, last: .running(stop)) == .running(stop))
    #expect(activityDrawerShown(.running(other), on: nil, last: .running(stop)) == nil)
}

@Test func theRunsDrawerIsOnTheBoardsLine() {
    let line = ActivityRoutes.lines.first { $0.route == .activity }
    #expect(line?.screens.contains("ActivityCard") == true)
}
