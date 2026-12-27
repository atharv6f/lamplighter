// The Activity page's list: what goes in Today and in what order, what can
// wait and under which folder, what is put off, and each row's words.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

@MainActor struct ActivityListTests {
    private let zone = DrawingZone(ownerZone: "UTC", orThisMacs: "UTC")
    /// Wednesday, December 9, 2026, 2:16 PM.
    private let now = Time(text: "2026-12-09T14:16:00Z")!.date

    @Test func todayIsWhatIsStoppedAndThenWhatWentWrong() {
        let list = list([
            entry("fail-old", .failedRun, "2026-12-08T09:00:00Z"),
            entry("ask-new", .question, "2026-12-09T14:00:00Z"),
            entry("unfinished", .unfinishedRun, "2026-12-09T09:00:00Z"),
            entry("held-back", .connectorHeldBack, "2026-12-09T12:00:00Z"),
            entry("ask-old", .question, "2026-12-09T10:00:00Z"),
            entry("kept", .keptMessage, "2026-12-09T13:00:00Z"),
        ])
        #expect(
            list.today.map(\.id) == [
                "ask-old", "held-back", "kept", "ask-new", "unfinished", "fail-old",
            ])
        #expect(list.canWait.isEmpty)
    }

    @Test func whatStopsNothingCanWait() {
        let list = list([
            entry("unchecked", .uncheckedRun, "2026-12-09T09:00:00Z"),
            entry("fact", .heldFact, "2026-12-09T10:00:00Z"),
            entry("change", .candidateReady, "2026-12-09T11:00:00Z"),
        ])
        #expect(list.today.isEmpty)
        #expect(list.canWait.map(\.heading) == [nil])
        #expect(list.canWait[0].rows.map(\.id) == ["unchecked", "fact", "change"])
    }

    @Test func aKindThisAppDoesNotKnowIsForToday() {
        let row = list([entry("new", AttentionKind(rawValue: "made_up"), "2026-12-09T09:00:00Z")])
            .today.first
        #expect(row?.title == .marked(madeUp))
    }

    @Test(arguments: [
        ("2026-12-09T09:00:00Z", true), ("2026-12-09T23:59:00Z", true),
        ("2026-12-10T00:00:00Z", false),
    ])
    func aSignInIsForTodayOnceItsLastDayHasCome(ends: String, today: Bool) {
        let list = list([
            entry(
                "sign-in", .signInEnding, "2026-12-02T09:00:00Z",
                fields: #""due": "\#(ends)", "connector": "google-calendar","#)
        ])
        #expect(list.today.count == (today ? 1 : 0))
        #expect(list.canWait.flatMap(\.rows).count == (today ? 0 : 1))
    }

    @Test func whatIsPutOffWaitsUntilItsTimeAndSaysWhenItIsBack() {
        let away = entry(
            "ask", .question, "2026-12-09T10:00:00Z",
            fields: #""put_off_until": "2026-12-10T09:00:00Z","#)
        #expect(list([away]).today.isEmpty)
        #expect(list([away]).canWait.first?.rows.first?.back?.text == "Back tomorrow at 9:00 AM")
        let morning = Time(text: "2026-12-10T09:00:00Z")!.date
        let back = activityNow(store([away]), now: morning, zone: zone)
        #expect(back.today.map(\.back) == [nil])
    }

    @Test func whatCanWaitIsUnderItsChatsFolder() {
        let store = store([
            entry("a", .uncheckedRun, "2026-12-09T09:00:00Z", fields: #""session": "trip","#),
            entry("b", .uncheckedRun, "2026-12-09T09:10:00Z", fields: #""session": "loose","#),
            entry("c", .uncheckedRun, "2026-12-09T09:20:00Z", fields: #""session": "site","#),
        ])
        for (id, name) in [("f1", "Travel"), ("f2", "Larkspur"), ("f3", "Empty")] {
            store.folders[FolderId(rawValue: id)] = ActivityMadeUp.decoded(
                #"{"id": "\#(id)", "name": "\#(name)", "sessions": 1}"#)
        }
        for (id, folder) in [("trip", "f1"), ("loose", nil), ("site", "f2")] {
            store.sessions[SessionId(rawValue: id)] = ActivityMadeUp.session(
                id, name: "Made-up \(id)", folder: folder)
        }
        let groups = activityNow(store, now: now, zone: zone).canWait
        #expect(
            groups.map(\.heading) == [
                line("", "Larkspur"), line("", "Travel"), JobsLine("Other"),
            ])
        #expect(groups.map { $0.rows.map(\.id) } == [["c"], ["a"], ["b"]])
    }

    @Test func aRowNamesItsJobAndSaysWhatWasMissing() {
        let said = """
            {"source": "model", "text": "I couldn't get to your mail", "cut": false, "unseen": []}
            """
        let row = list([
            entry(
                "unfinished", .unfinishedRun, "2026-12-09T09:00:00Z",
                fields: #""job": "inbox-digest", "run": "run-1", "said": \#(said),"#)
        ]).today[0]
        #expect(title(row) == line("", "Inbox digest", " couldn't finish"))
        #expect(row.detail == .marked(ActivityMadeUp.decoded(said)))
        #expect(row.from == line("Job: ", "Inbox digest"))
        #expect(row.since == ", since 9:00 AM")
        #expect(row.answer == .here("Open"))
    }

    @Test func aQuestionIsAskedAsItsCardAsksIt() {
        let store = store([
            entry(
                "ask", .question, "2026-12-09T10:00:00Z",
                fields: #""question": "q1", "session": "rota", "job": "flat-rota","#)
        ])
        let question = ActivityMadeUp.question("q1", session: "rota", job: "flat-rota")
        store.openQuestions[question.id] = question
        let row = activityNow(store, now: now, zone: zone).today[0]
        #expect(row.title == .question(question.heading))
        #expect(row.from == line("Job: ", "Flat rota"))
        #expect(row.since == ", since 10:00 AM")
        #expect(row.answer == .here("Answer"))
    }

    @Test func aQuestionsRowSaysWhatItWouldSendUnlessItsTitleDoes() {
        func value(_ text: String) -> String {
            #"{"source": "model", "text": "\#(text)", "cut": false, "unseen": []}"#
        }
        func detail(label: String) -> ActivityRowDetail? {
            let store = store([
                entry("ask", .question, "2026-12-09T10:00:00Z", fields: #""question": "q1","#)
            ])
            let question = ActivityMadeUp.question(
                "q1", session: "rota", job: nil, label: label,
                arguments: """
                    [{"name": "channel", "value": \(value("flat"))},
                     {"name": "text", "value": \(value("Bins: Alex"))}]
                    """)
            store.openQuestions[question.id] = question
            return activityNow(store, now: now, zone: zone).today[0].detail
        }
        #expect(detail(label: "used_tool") == .marked(ActivityMadeUp.decoded(value("Bins: Alex"))))
        // Its title goes on with the page's address.
        #expect(detail(label: "read_web_page") == nil)
    }

    @Test func aQuestionTheStoreHasNotReadOpensItsChat() {
        let row = list([
            entry(
                "ask", .question, "2026-12-09T10:00:00Z",
                fields: #""question": "q1", "session": "trip","#)
        ]).today[0]
        #expect(row.title == .marked(madeUp))
        #expect(row.answer == .page(.chat(SessionId(rawValue: "trip")), "Open"))
    }

    @Test func aSignInSaysWhetherItHasEnded() {
        func row(_ ends: String) -> ActivityRow? {
            let list = list([
                entry(
                    "sign-in", .signInEnding, "2026-12-02T09:00:00Z",
                    fields: """
                        "due": "\(ends)", "connector": "google-calendar",
                        "account": "Google Calendar: Work",
                        """)
            ])
            return (list.today + list.canWait.flatMap(\.rows)).first
        }
        let ended = row("2026-12-09T09:00:00Z")
        #expect(ended.map(title) == line("Sign in to ", "Google Calendar: Work", " again"))
        #expect(ended?.detail == .line(JobsLine("Chats and jobs can't use it until you do")))
        // The service counts it from a week before, which is not when it stopped.
        #expect(ended?.from == JobsLine("Connection"))
        #expect(ended != nil && ended?.since == nil)
        #expect(ended?.answer == .page(.connector(server: "google-calendar"), "Sign in"))
        #expect(
            row("2026-12-11T09:00:00Z")?.detail
                == .line(JobsLine("The sign-in ends Fri at 9:00 AM")))
    }

    @Test func aSignInSaysWhatWaitsForItAndSinceWhen() {
        func row(_ held: [String]) -> ActivityRow? {
            list([
                entry(
                    "sign-in", .signInEnding, "2026-12-09T08:30:00Z",
                    fields: """
                        "connector": "google-calendar", "holds_up": [\(held.joined(separator: ","))],
                        """)
            ]).today.first
        }
        func job(_ id: String) -> String {
            #"{"job": \#(ActivityMadeUp.jobName(id)), "since": "2026-12-09T08:30:00Z"}"#
        }
        let chat = #"{"session": "not-read", "since": "2026-12-09T08:40:00Z"}"#
        func said(_ held: [String]) -> String? {
            guard case .line(let line) = row(held)?.detail else { return nil }
            return line.pieces.map { piece in
                switch piece {
                case .words(let words): words.text
                case .record(let record):
                    record.drawnPieces.map { drawn in
                        if case .shown(let shown) = drawn { shown } else { "?" }
                    }.joined()
                }
            }.joined()
        }
        #expect(said([job("morning-mail")]) == "Morning mail is waiting")
        #expect(said([chat]) == "A chat is waiting")
        #expect(said([chat, chat]) == "2 chats are waiting")
        #expect(said([job("morning-mail"), chat]) == "Morning mail and 1 more are waiting")
        #expect(
            said([job("morning-mail"), job("ferry-times")])
                == "Morning mail and Ferry times are waiting")
        #expect(
            said([job("morning-mail"), job("ferry-times"), chat, chat])
                == "Morning mail, Ferry times and 2 more are waiting")
        #expect(row([chat])?.since?.text == ", since 8:30 AM")
    }

    @Test func aFactToKeepIsShownWithTheQuestion() {
        let fact = """
            {"source": "model", "text": "Waters the pear tree", "cut": false, "unseen": []}
            """
        let row = list([
            entry(
                "fact", .heldFact, "2026-12-09T10:00:00Z",
                fields: #""memory": "m-tree", "said": \#(fact),"#)
        ]).canWait.flatMap(\.rows).first
        #expect(row.flatMap(title) == JobsLine("Keep this fact?"))
        #expect(row?.detail == .marked(ActivityMadeUp.decoded(fact)))
    }

    @Test func aQuestionThatClosesBeforeItWouldBeBackIsNotPutOff() {
        func canWait(_ kind: AttentionKind, due: String) -> Bool {
            let entries = [
                entry("one", kind, "2026-12-09T10:00:00Z", fields: #""due": "\#(due)","#)
            ]
            let list = list(entries)
            return (list.today + list.canWait.flatMap(\.rows)).allSatisfy {
                activityCanWait($0, now: now, zone: zone)
            }
        }
        #expect(!canWait(.question, due: "2026-12-10T08:59:00Z"))
        #expect(canWait(.question, due: "2026-12-10T09:01:00Z"))
        // A sign-in that has ended stays there to be done.
        #expect(canWait(.signInEnding, due: "2026-12-09T09:00:00Z"))
    }

    @Test func laterIsNineTomorrowByTheOwnersClock() {
        let kolkata = DrawingZone(ownerZone: "Asia/Kolkata", orThisMacs: "UTC")
        // Already Thursday there, so tomorrow is Friday.
        let late = Time(text: "2026-12-09T20:00:00Z")!.date
        #expect(activityLater(now: late, zone: kolkata).text == "2026-12-11T03:30:00.000Z")
        #expect(activityLater(now: now, zone: zone).text == "2026-12-10T09:00:00.000Z")
    }

    private var madeUp: MarkedText {
        entry("any", .question, "2026-12-09T10:00:00Z").line
    }

    private func entry(
        _ id: String, _ kind: AttentionKind, _ since: String, fields: String = ""
    ) -> AttentionEntry {
        ActivityMadeUp.decoded(
            #"""
            {\#(fields) "id": "\#(id)", "kind": "\#(kind.rawValue)", "since": "\#(since)",
             "line": \#(ActivityMadeUp.harnessText)}
            """#)
    }

    private func store(_ entries: [AttentionEntry]) -> Store {
        let store = Store()
        store.attention = entries
        return store
    }

    private func list(_ entries: [AttentionEntry]) -> ActivityList {
        activityNow(store(entries), now: now, zone: zone)
    }

    private func title(_ row: ActivityRow) -> JobsLine? {
        guard case .line(let line) = row.title else { return nil }
        return line
    }

    /// The app's words with a record's text between them.
    private func line(_ before: AppWords, _ record: String, _ after: AppWords = "") -> JobsLine {
        JobsLine(
            [.words(before), .record(RecordText(record)), .words(after)].filter { $0 != .words("") }
        )
    }

    @Test func anAnsweredRowGivesWayToTheNextOneOfToday() {
        func asks(_ ids: [String]) -> ActivityList {
            list(ids.map { entry($0, .question, "2026-12-09T1\(ids.count):00:00Z") })
        }
        let all = asks(["a", "b", "c"])
        let open = ActivityOpenRow(id: "b", in: all)
        #expect(activityOne(open, in: all)?.row.id == "b")
        #expect(activityOne(open, in: all)?.place == 2)
        #expect(activityOne(open, in: all)?.next?.id == "c")
        #expect(activityOne(open, in: asks(["a", "c"]))?.row.id == "c")
        // The last one answered goes back to the ones passed over.
        #expect(activityOne(open, in: asks(["a"]))?.row.id == "a")
        #expect(activityOne(open, in: asks([])) == nil)
    }

    @Test func aRowThatCanWaitIsOpenOnItsOwn() {
        let waits = entry("fact", .heldFact, "2026-12-09T10:00:00Z")
        let ask = entry("ask", .question, "2026-12-09T10:00:00Z")
        let both = list([waits, ask])
        let open = ActivityOpenRow(id: "fact", in: both)
        #expect(activityOne(open, in: both)?.row.id == "fact")
        #expect(activityOne(open, in: both)?.place == nil)
        #expect(activityOne(open, in: list([ask])) == nil)
    }

    @Test func aRowPutOffOnItsOwnGivesWayToo() {
        let ask = entry("ask", .question, "2026-12-09T10:00:00Z")
        let open = ActivityOpenRow(id: "ask", in: list([ask]))
        let away = entry(
            "ask", .question, "2026-12-09T10:00:00Z",
            fields: #""put_off_until": "2026-12-10T09:00:00Z","#)
        #expect(activityOne(open, in: list([away])) == nil)
    }
}
