// When the main source raises a notification, of what kind, and when it is
// taken back. What it says is in `AlertTextTests.swift`.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

private func event(_ pos: Pos, _ changes: Change...) -> WatchChangesParams {
    WatchChangesParams(
        pos: pos, at: Time(Date(timeIntervalSince1970: 1_796_854_504)), changes: changes)
}

private func asked(_ id: String, in session: String, ending: String? = nil) -> Change {
    .item(
        ItemChange(
            session: SessionId(rawValue: session),
            item: .question(MadeUp.question(id, session: session, ending: ending))))
}

private func jobRun(_ id: String, reason: String = "failed", seen: Bool = false) -> Change {
    .run(
        RunChange(
            run: MadeUp.run(
                id, session: "job-chat",
                with: [
                    "state": .string("ended"), "reason": .string(reason), "seen": .bool(seen),
                    "job": .object([
                        "job": .string("made-up-job"), "kept_here": .bool(false),
                        "rehearsal": .bool(false),
                    ]),
                ])))
}

private func noticeOf(_ id: String, kind: String) -> Change {
    .notice(NoticeChange(notice: MadeUp.notice(id, kind: kind)))
}

private func safeMode(since: String) -> Signal {
    .status(
        StatusSignal(
            status: MadeUp.status(with: [
                "state": .string("safe_mode"),
                "safe_mode": .object(["since": .string(since), "kept_messages": .int(0)]),
            ])))
}

/// The kinds of the notifications shown, in the words they say while the Mac
/// hides the rest.
private func kinds(_ steps: [AlertStep]) -> [String] {
    steps.compactMap { if case .show(let text, _) = $0 { text.whenHidden } else { nil } }
}

private func tokens(_ steps: [AlertStep]) -> [String] {
    steps.compactMap { if case .show(_, let token) = $0 { token } else { nil } }
}

/// A store whose stream caught up at place 10 with one open question.
@MainActor private func caughtUpStore(_ rules: AlertRules) -> Store {
    let store = Store()
    store.applySnapshot(
        MadeUp.snapshot(
            head: 10, status: MadeUp.status("serving"),
            questions: [MadeUp.question("q-old", session: "s1")]))
    store.applyCaughtUp(WatchCaughtUpParams(pos: 10))
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    return store
}

@MainActor @Test func nothingIsRaisedBeforeTheStreamHasCaughtUp() {
    let rules = AlertRules(ids: CountingIds())
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 10))
    store.applyChanges(event(11, asked("q1", in: "s1")))
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    // What needs the owner when the stream first catches up was there when
    // the app started.
    store.applyCaughtUp(WatchCaughtUpParams(pos: 11))
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    store.applyChanges(event(12, asked("q2", in: "s1")))
    #expect(kinds(rules.look(at: store, jobs: nil, front: nil)) == ["A question is waiting"])
}

@MainActor @Test func eachThingRaisesOneNotificationForItsId() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    store.applyChanges(event(11, asked("q1", in: "s1")))
    #expect(tokens(rules.look(at: store, jobs: nil, front: nil)) == ["made-up-id-1"])
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    store.applyChanges(event(12, asked("q1", in: "s1")))
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    store.applyChanges(event(13, asked("q-old", in: "s1")))
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
}

@MainActor @Test func eachKindOfThingRaisesItsOwn() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    store.applyChanges(
        event(
            11, asked("q1", in: "s1"), jobRun("r1"),
            noticeOf("n1", kind: "key_enrolled"), noticeOf("n2", kind: "key_removed")))
    store.applySignal(safeMode(since: "2026-12-09T22:16:00Z"))
    #expect(
        kinds(rules.look(at: store, jobs: nil, front: nil)) == [
            "A question is waiting", "A job can't do its work", "Lamplighter is in safe mode",
            "A confirmation key was set up or removed", "A confirmation key was set up or removed",
        ])
}

@MainActor @Test func whatNeedsNobodyRaisesNothing() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    let chatRun = MadeUp.run(
        "r-chat", session: "s1", with: ["state": .string("ended"), "reason": .string("failed")])
    store.applyChanges(
        event(
            11, .run(RunChange(run: chatRun)), jobRun("r-stopped", reason: "stopped"),
            jobRun("r-seen", seen: true), noticeOf("n1", kind: "program_down"),
            .session(SessionChange(session: MadeUp.session("s9")))))
    store.applySignal(.status(StatusSignal(status: MadeUp.status("reading"))))
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
}

@MainActor @Test func aJobRunWhoseCheckFailedRaisesOne() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    let checked = MadeUp.run(
        "r1", session: "job-chat",
        with: [
            "state": .string("ended"), "reason": .string("done"),
            "verdict": .object([
                "outcome": .string("fail"), "strength": .string("verifies"),
                "measured": .string("clean"), "check": .string("made-up check"),
                "check_hash": .string("made-up-hash"), "read_outside": .bool(false),
                "evidence": .array([]),
            ]),
            "job": .object([
                "job": .string("made-up-job"), "kept_here": .bool(false), "rehearsal": .bool(false),
            ]),
        ])
    store.applyChanges(event(11, .run(RunChange(run: checked))))
    #expect(kinds(rules.look(at: store, jobs: nil, front: nil)) == ["A job can't do its work"])
}

@MainActor @Test func aNotificationIsTakenBackWhenItsThingEnds() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    store.applyChanges(
        event(11, asked("q1", in: "s1"), jobRun("r1"), noticeOf("n1", kind: "key_removed")))
    store.applySignal(safeMode(since: "2026-12-09T22:16:00Z"))
    #expect(rules.look(at: store, jobs: nil, front: nil).count == 4)
    store.applyChanges(event(12, asked("q1", in: "s1", ending: "answered")))
    #expect(rules.look(at: store, jobs: nil, front: nil) == [.takeBack(token: "made-up-id-1")])
    store.applyChanges(event(13, jobRun("r1", seen: true)))
    #expect(rules.look(at: store, jobs: nil, front: nil) == [.takeBack(token: "made-up-id-2")])
    store.applySignal(.status(StatusSignal(status: MadeUp.status("serving"))))
    #expect(rules.look(at: store, jobs: nil, front: nil) == [.takeBack(token: "made-up-id-3")])
    rules.noticeSeen(ItemId(rawValue: "n1"))
    #expect(rules.look(at: store, jobs: nil, front: nil) == [.takeBack(token: "made-up-id-4")])
}

@MainActor @Test func safeModeRaisesOneEachTimeItBegins() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    store.applySignal(safeMode(since: "2026-12-09T22:16:00Z"))
    #expect(rules.look(at: store, jobs: nil, front: nil).count == 1)
    store.applySignal(safeMode(since: "2026-12-09T22:16:00Z"))
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    store.applySignal(safeMode(since: "2026-12-09T23:00:00Z"))
    #expect(
        rules.look(at: store, jobs: nil, front: nil) == [
            .takeBack(token: "made-up-id-1"),
            .show(
                NotificationText(
                    title: "Lamplighter is in safe mode", body: nil,
                    whenHidden: "Lamplighter is in safe mode"),
                token: "made-up-id-2"),
        ])
}

@MainActor @Test func whatACheckFoundRaisesOneUntilItsChatIsSeen() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    let chat = Route.chat(ChecksMadeUp.chat)
    let found = { (ids: [String]) in [ChecksMadeUp.check("lease", found: ids.map { ($0, true) })] }
    // What was found before the app started was there when it did.
    #expect(rules.look(at: store, jobs: found(["f1"]), front: nil).isEmpty)
    #expect(
        rules.look(at: store, jobs: found(["f2", "f1"]), front: nil)
            == [
                .show(
                    NotificationText(
                        title: "A check found something", body: "Rosa wrote (f2)",
                        whenHidden: "A check found something"),
                    token: "made-up-id-1")
            ])
    #expect(rules.place(ofClicked: "made-up-id-1") == chat)
    // A read that failed takes nothing back and raises nothing twice.
    #expect(rules.look(at: store, jobs: found(["f2", "f1"]), front: nil).isEmpty)
    #expect(
        rules.look(at: store, jobs: found(["f2", "f1"]), front: chat)
            == [.takeBack(token: "made-up-id-1")])
    #expect(rules.look(at: store, jobs: found(["f2", "f1"]), front: nil).isEmpty)
    // One that comes while its chat is in front was seen there.
    #expect(rules.look(at: store, jobs: found(["f3", "f2", "f1"]), front: chat).isEmpty)
    #expect(rules.look(at: store, jobs: found(["f3", "f2", "f1"]), front: nil).isEmpty)
}

@MainActor @Test func whatACheckFoundFollowsTheSwitchForAJobsNews() {
    for on in [true, false] {
        let settings = OwnerSettings(
            defaultMode: .auto, defaultThinking: .normal, defaultAnswers: .normal,
            noticesToPhone: true, traceViewerUp: false, dayFollowsZone: false,
            tellJobTrouble: !on, tellJobNews: on)
        #expect(AlertKind.found.isOn(in: settings) == on)
    }
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    let found = [ChecksMadeUp.check("lease", found: [("f1", true)])]
    #expect(rules.look(at: store, jobs: [], front: nil).isEmpty)
    #expect(rules.look(at: store, jobs: found, front: nil) { $0 != .found }.isEmpty)
    #expect(rules.look(at: store, jobs: found, front: nil).isEmpty)
}

@MainActor @Test func nothingIsRaisedForTheChatTheWindowShowsInFront() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    let front = Route.chat(SessionId(rawValue: "s2"))
    store.applyChanges(event(11, asked("q1", in: "s2")))
    #expect(rules.look(at: store, jobs: nil, front: front).isEmpty)
    // The owner saw it there, so it raises nothing later either.
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    store.applyChanges(event(12, asked("q2", in: "s3")))
    #expect(kinds(rules.look(at: store, jobs: nil, front: front)) == ["A question is waiting"])
}

@MainActor @Test func whatComesBeforeTheSettingsAreReadIsHeldForThem() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    store.applyChanges(event(11, asked("q1", in: "s1"), jobRun("r1")))
    #expect(rules.look(at: store, jobs: nil, front: nil, wants: nil).isEmpty)
    #expect(
        kinds(rules.look(at: store, jobs: nil, front: nil) { $0 != .question })
            == ["A job can't do its work"])
}

@MainActor @Test func whatWaitedWhenTheAppStartedRaisesNothingOnceTheSettingsAreRead() {
    let rules = AlertRules(ids: CountingIds())
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 9))
    store.applyChanges(event(10, asked("q-old", in: "s1")))
    store.applyCaughtUp(WatchCaughtUpParams(pos: 10))
    #expect(rules.look(at: store, jobs: nil, front: nil, wants: nil).isEmpty)
    store.applyChanges(event(11, asked("q1", in: "s1")))
    #expect(kinds(rules.look(at: store, jobs: nil, front: nil)) == ["A question is waiting"])
}

@MainActor @Test func afterAReconnectOneNotificationCountsWhatArrived() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    store.applyConnectionLost()
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    store.applyChanges(event(11, asked("q1", in: "s1"), jobRun("r1")))
    store.applyChanges(event(12, asked("q-old", in: "s1", ending: "expired")))
    // Nothing is raised or taken back while the stream catches up.
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    store.applyCaughtUp(WatchCaughtUpParams(pos: 12))
    let steps = rules.look(at: store, jobs: nil, front: nil)
    #expect(kinds(steps) == ["There are things to look at"])
    #expect(tokens(steps) == ["made-up-id-1"])
    #expect(rules.place(ofClicked: "made-up-id-1") == .home)
    // It is taken back once everything it counted has ended.
    store.applyChanges(event(13, asked("q1", in: "s1", ending: "answered")))
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    store.applyChanges(event(14, jobRun("r1", seen: true)))
    #expect(rules.look(at: store, jobs: nil, front: nil) == [.takeBack(token: "made-up-id-1")])
}

@MainActor @Test func oneThingAfterAReconnectRaisesItsOwnKind() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    store.applyConnectionLost()
    _ = rules.look(at: store, jobs: nil, front: nil)
    store.applyChanges(event(11, jobRun("r1")))
    store.applyCaughtUp(WatchCaughtUpParams(pos: 11))
    #expect(kinds(rules.look(at: store, jobs: nil, front: nil)) == ["A job can't do its work"])
    #expect(rules.place(ofClicked: "made-up-id-1") == .job(JobId(rawValue: "made-up-job")))
}

@MainActor @Test func aClickOpensThePlaceOfItsToken() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    store.applyChanges(event(11, asked("q1", in: "s2"), noticeOf("n1", kind: "key_enrolled")))
    store.applySignal(safeMode(since: "2026-12-09T22:16:00Z"))
    _ = rules.look(at: store, jobs: nil, front: nil)
    #expect(rules.place(ofClicked: "made-up-id-1") == .chat(SessionId(rawValue: "s2")))
    #expect(rules.place(ofClicked: "made-up-id-2") == .status)
    #expect(rules.place(ofClicked: "made-up-id-3") == .status)
    #expect(rules.place(ofClicked: "a-token-of-an-earlier-run") == .home)
}

/// A run of the job or, with none, an answer in a chat, that ended well.
private func endedWell(
    _ id: String, job: Bool, _ fields: [String: Json] = [:]
) -> Change {
    let ownJob: [String: Json] = [
        "trigger": .string("job"),
        "job": .object([
            "job": .string("made-up-job"), "kept_here": .bool(false), "rehearsal": .bool(false),
        ]),
    ]
    return .run(
        RunChange(
            run: MadeUp.run(
                id, session: job ? "job-chat" : "s1",
                with: ["state": .string("ended"), "reason": .string("done")]
                    .merging(job ? ownJob : ["trigger": .string("message")]) { $1 }
                    .merging(fields) { $1 })))
}

private func jobSaid(_ ending: String) -> [String: Json] {
    [
        "job_ending": .object([
            "ending": .string(ending),
            "headline": .object([
                "text": .string("Made-up news"), "source": .string("model"),
                "unseen": .array([]), "cut": .bool(false),
            ]),
        ])
    ]
}

private func took(seconds: Int) -> [String: Json] {
    let began = Date(timeIntervalSince1970: 1_796_854_504)
    return [
        "started_at": .string(Time(began).text),
        "ended_at": .string(Time(began + TimeInterval(seconds)).text),
    ]
}

@MainActor @Test func aJobTellsNewsUnlessItFoundNothingNew() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    store.applyChanges(event(11, endedWell("r1", job: true, jobSaid("nothing_new"))))
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    store.applyChanges(event(12, endedWell("r2", job: true, jobSaid("done"))))
    #expect(
        kinds(rules.look(at: store, jobs: nil, front: nil)) == ["A job has something to tell you"])
    store.applyChanges(event(13, endedWell("r3", job: true, jobSaid("could_not_finish"))))
    #expect(kinds(rules.look(at: store, jobs: nil, front: nil)) == ["A job can't do its work"])
}

@MainActor @Test func onlyAnAnswerThatTookAMinuteIsTold() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    store.applyChanges(event(11, endedWell("quick", job: false, took(seconds: 59))))
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    store.applyChanges(event(12, endedWell("long", job: false, took(seconds: 60))))
    #expect(kinds(rules.look(at: store, jobs: nil, front: nil)) == ["A long answer is ready"])
    // Opening the chat is all it asks, so it is taken back there for good.
    #expect(
        rules.look(at: store, jobs: nil, front: .chat(SessionId(rawValue: "s1")))
            == [.takeBack(token: "made-up-id-1")])
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
}

@MainActor @Test func aKindTurnedOffRaisesNothingEvenOnceItIsOnAgain() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    store.applyChanges(event(11, asked("q1", in: "s1"), jobRun("r1")))
    #expect(
        kinds(rules.look(at: store, jobs: nil, front: nil) { $0 != .question })
            == ["A job can't do its work"])
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
}

@MainActor @Test func anAccountIsToldOfOnlyWhileAJobWaitsForIt() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    let ends: [String: Json] = ["kind": .string("sign_in_ending"), "connector": .string("gmail")]
    store.attention = [MadeUp.attention("a1", with: ends)]
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    let chat: Json = .array([
        .object([
            "session": .string("made-up-chat"), "since": .string("2026-12-09T09:00:00Z"),
        ])
    ])
    store.attention = [MadeUp.attention("a1", with: ends.merging(["holds_up": chat]) { $1 })]
    #expect(rules.look(at: store, jobs: nil, front: nil).isEmpty)
    let holds: Json = .array([
        .object([
            "job": .object([
                "job": .string("made-up-job"), "kept_here": .bool(false), "rehearsal": .bool(false),
            ]), "since": .string("2026-12-09T09:00:00Z"),
        ])
    ])
    store.attention = [MadeUp.attention("a1", with: ends.merging(["holds_up": holds]) { $1 })]
    #expect(kinds(rules.look(at: store, jobs: nil, front: nil)) == ["A job can't do its work"])
    #expect(rules.place(ofClicked: "made-up-id-1") == .connector(server: "gmail"))
}

@MainActor @Test func whatOnlyTheOwnerKnowsIsAQuestionToo() {
    let rules = AlertRules(ids: CountingIds())
    let store = caughtUpStore(rules)
    store.attention = [
        MadeUp.attention(
            "a1", with: ["kind": .string("choice"), "job": .string("made-up-job")])
    ]
    #expect(kinds(rules.look(at: store, jobs: nil, front: nil)) == ["A question is waiting"])
    #expect(rules.place(ofClicked: "made-up-id-1") == .job(JobId(rawValue: "made-up-job")))
}
