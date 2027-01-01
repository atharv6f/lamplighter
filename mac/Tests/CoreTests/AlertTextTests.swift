// What a notification says: whose it is, what it asks or tells, and what it
// keeps out of macOS's own list.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

private func marked(_ text: String, source: String = "model") -> Json {
    .object([
        "text": .string(text), "source": .string(source), "unseen": .array([]), "cut": .bool(false),
    ])
}

private func unseen(_ text: String, at place: Int, name: String) -> Json {
    .object([
        "text": .string(text), "source": .string("model"), "cut": .bool(false),
        "unseen": .array([
            .object(["start": .int(place), "end": .int(place + 1), "name": .string(name)])
        ]),
    ])
}

private let job: Json = .object([
    "job": .string("inbox-digest"), "private": .bool(false), "rehearsal": .bool(false),
])

/// A store that has caught up, with a named chat, and the rules that have
/// looked at it once.
@MainActor private final class Told {
    let store = Store()
    private let rules = AlertRules(ids: CountingIds())
    private var pos: Pos = 10

    init() {
        store.applySnapshot(MadeUp.snapshot(head: 10))
        store.applyCaughtUp(WatchCaughtUpParams(pos: 10))
        bring(.session(SessionChange(session: MadeUp.session("s1", with: named("Trip to Lisbon")))))
        _ = said()
    }

    func bring(_ changes: Change...) {
        pos += 1
        store.applyChanges(
            WatchChangesParams(
                pos: pos, at: Time(Date(timeIntervalSince1970: 1_796_854_504)), changes: changes))
    }

    /// What the notifications raised now say.
    func said(jobs: [Job]? = nil) -> [NotificationText] {
        rules.look(at: store, jobs: jobs, front: nil).compactMap {
            if case .show(let text, _) = $0 { text } else { nil }
        }
    }

    func ask(_ fields: [String: Json], in session: String = "s1") -> NotificationText? {
        let question = MadeUp.question("q\(pos)", session: session, with: fields)
        bring(.item(ItemChange(session: SessionId(rawValue: session), item: .question(question))))
        return said().first
    }

    /// A run that ended, after its reply when it has one.
    func end(
        _ fields: [String: Json], in session: String = "s1", reply: String? = nil
    ) -> NotificationText? {
        let id = "r\(pos)"
        if let reply {
            bring(
                .item(
                    ItemChange(
                        session: SessionId(rawValue: session), item: replyOf(id, saying: reply))))
        }
        let ended: [String: Json] = ["state": .string("ended"), "reason": .string("done")]
        bring(
            .run(
                RunChange(
                    run: MadeUp.run(id, session: session, with: ended.merging(fields) { $1 }))))
        return said().first
    }
}

private func named(_ name: String) -> [String: Json] { ["name": .string(name)] }

private func replyOf(_ run: String, saying words: String) -> Item {
    .reply(
        ReplyItem(
            id: ItemId(rawValue: "reply-" + run), run: RunId(rawValue: run),
            at: Time(Date(timeIntervalSince1970: 1_796_854_504)), replyKind: .reply,
            text: MarkedText(text: words, source: .model, unseen: [], cut: false), footer: nil,
            held: false, outId: nil, maybeRepeat: false, answer: nil))
}

private let long: [String: Json] = [
    "started_at": .string("2026-12-09T22:00:00Z"), "ended_at": .string("2026-12-09T22:02:00Z"),
]

private func jobRun(_ ending: String, _ said: [String: Json]) -> [String: Json] {
    [
        "trigger": .string("job"), "job": job,
        "job_ending": .object(["ending": .string(ending)].merging(said) { $1 }),
    ]
}

@MainActor @Test func aQuestionSaysItsChatAndWhatItAsks() {
    let text = Told().ask([
        "label": .string("saved_email_draft"),
        "arguments": .array([
            .object(["name": .string("subject"), "value": marked("Lunch on Friday")])
        ]),
    ])
    #expect(
        text
            == NotificationText(
                title: "Trip to Lisbon", body: "Save this draft? Lunch on Friday",
                whenHidden: "A question is waiting"))
}

@MainActor @Test func aJobsQuestionSaysTheJobAndOpensItsPage() {
    let told = Told()
    let text = told.ask(["label": .string("wrote_file"), "target": marked("a.txt"), "job": job])
    #expect(text?.title == "Inbox digest")
    #expect(text?.body == "Save this file? a.txt")
}

@MainActor @Test func aHelpersQuestionIsToldOnceUnderTheChatItWorksFor() throws {
    let told = Told()
    #expect(
        told.ask(["label": .string("wrote_file")], in: "helper")?.title == "A question is waiting")
    // Its session read a moment later says whose helper it is.
    let open = try #require(told.store.openQuestions.keys.first)
    told.bring(
        .session(
            SessionChange(
                session: MadeUp.session(
                    "helper",
                    with: [
                        "session_kind": .string("helper"), "parent": .string("s1"),
                        "question": .string(open.rawValue),
                    ]))))
    #expect(told.said().isEmpty)
    #expect(told.store.openQuestions[open] != nil)
    #expect(told.ask(["label": .string("wrote_file")], in: "helper")?.title == "Trip to Lisbon")
}

@MainActor @Test func aChatWithNoNameSaysHowItBegan() {
    let told = Told()
    told.bring(
        .session(
            SessionChange(
                session: MadeUp.session(
                    "s2", with: ["first_words": marked("Plan my week", source: "you")]))))
    #expect(told.ask(["label": .string("wrote_file")], in: "s2")?.title == "Plan my week")
}

@MainActor @Test func whatLamplighterAskedIsSaidAsItWasAsked() {
    let told = Told()
    let choice: Json = .object([
        "kind": .string("choice"), "id": .string("c1"), "session": .string("s1"),
        "run": .string("r1"),
        "at": .string("2026-12-09T22:15:04Z"), "question": marked("Which hotel do you want?"),
        "answers": .array([]),
    ])
    told.bring(
        .session(
            SessionChange(
                session: MadeUp.session(
                    "s1", with: named("Trip to Lisbon").merging(["choice": choice]) { $1 }))))
    told.store.attention = [
        MadeUp.attention("a1", with: ["kind": .string("choice"), "session": .string("s1")])
    ]
    #expect(told.said().map(\.body) == ["Which hotel do you want?"])
}

@MainActor @Test func aJobTellsItsNewsAndFirstWhatOnlyTheOwnerCanDo() {
    let told = Told()
    let news = told.end(jobRun("done", ["headline": marked("3 invoices filed")]))
    #expect(news?.title == "Inbox digest")
    #expect(news?.body == "3 invoices filed")
    let yours = told.end(
        jobRun(
            "done",
            ["headline": marked("3 invoices filed"), "user_must": marked("Pay the water bill")]))
    #expect(yours?.body == "Pay the water bill")
}

@MainActor @Test func aJobThatSaidNothingAtItsEndTellsHowItsReplyBegins() {
    let text = Told().end(
        ["trigger": .string("job"), "job": job], in: "job-chat", reply: "Nobody wrote today.")
    #expect(text?.body == "Nobody wrote today.")
}

@MainActor @Test func aJobInTroubleSaysWhy() {
    let told = Told()
    #expect(
        told.end(jobRun("could_not_finish", ["headline": marked("Gmail didn't open")]))?.body
            == "Gmail didn't open")
    let failed: [String: Json] = [
        "job": job, "reason": .string("failed"),
        "detail": marked("The run ended because no model could answer.", source: "harness"),
    ]
    #expect(told.end(failed)?.body == "The run ended because no model could answer.")
    #expect(told.end(["job": job, "reason": .string("failed")])?.body == "Didn't finish")
    let checked: [String: Json] = [
        "job": job,
        "verdict": .object([
            "outcome": .string("fail"), "strength": .string("verifies"),
            "measured": .string("clean"), "check": .string("made-up check"),
            "check_hash": .string("made-up-hash"), "read_outside": .bool(false),
            "evidence": .array([
                .object([
                    "evidence_kind": .string("made_up"),
                    "text": marked("No total in the note", source: "harness"),
                ])
            ]),
        ]),
    ]
    #expect(told.end(checked)?.body == "Check failed: No total in the note")
}

@MainActor @Test func anAccountAJobWaitsForIsNamed() {
    let told = Told()
    told.store.attention = [
        MadeUp.attention(
            "a1",
            with: [
                "kind": .string("sign_in_ending"), "connector": .string("gmail-work"),
                "account": .string("Gmail: Work"),
                "holds_up": .array([
                    .object(["job": job, "since": .string("2026-12-09T09:00:00Z")])
                ]),
            ])
    ]
    #expect(
        told.said() == [
            NotificationText(
                title: "Gmail: Work", body: "Sign in again", whenHidden: "A job can't do its work")
        ])
}

@MainActor @Test func aLongAnswerSaysHowItBeginsWithoutItsForms() {
    let told = Told()
    let text = told.end(
        long, reply: "# Hotels\n\n**Three** fit, all near [the river](https://example.invalid).")
    #expect(text?.title == "Trip to Lisbon")
    #expect(text?.body == "Three fit, all near the river.")
    #expect(text?.whenHidden == "A long answer is ready")
    // With no reply held, its kind stands in.
    #expect(told.end(long)?.body == "A long answer is ready")
}

@MainActor @Test func onlyTheStartOfALongTextIsSaidOnOneLine() throws {
    let told = Told()
    let words = String(repeating: "word\n", count: 5_000)
    let body = try #require(told.end(long, reply: words)?.body)
    #expect(body.count <= Limits.notificationTextCharacters + 1)
    #expect(body.hasSuffix("word…"))
    #expect(!body.contains("\n"))
    told.bring(
        .session(
            SessionChange(
                session: MadeUp.session("s1", with: named(String(repeating: "x", count: 200))))))
    #expect(
        told.ask(["label": .string("wrote_file")])?.title
            == String(repeating: "x", count: Limits.notificationTitleCharacters) + "…")
}

@MainActor @Test func whatLooksLikeASecretIsLeftOut() {
    let told = Told()
    #expect(
        told.ask(["label": .string("ran_command"), "target": marked("login --token=made-up-1")])?
            .body == "Run this command?")
    #expect(
        told.end(long, reply: "The password is made-up-word.")?.body == "A long answer is ready")
    told.bring(
        .session(
            SessionChange(session: MadeUp.session("s1", with: named("password: made-up-word")))))
    #expect(told.ask(["label": .string("wrote_file")])?.title == "A question is waiting")
}

@MainActor @Test func aHiddenCharacterIsNamedAndOutsideWordsSayWhereTheyAreFrom() {
    let told = Told()
    #expect(
        told.ask([
            "label": .string("wrote_file"),
            "target": unseen("a\u{202E}b", at: 1, name: "RIGHT-TO-LEFT OVERRIDE"),
        ])?.body == "Save this file? a[RIGHT-TO-LEFT OVERRIDE]b")
    #expect(
        told.ask(["label": .string("wrote_file"), "target": marked("c.txt", source: "outside")])?
            .body == "Save this file? From outside: c.txt")
}

@MainActor @Test func aKeysNotificationSaysWhichOfTheTwo() {
    let told = Told()
    told.bring(.notice(NoticeChange(notice: MadeUp.notice("n1", kind: "key_enrolled"))))
    #expect(told.said().map(\.title) == ["A confirmation key was set up"])
    told.bring(.notice(NoticeChange(notice: MadeUp.notice("n2", kind: "key_removed"))))
    #expect(told.said().map(\.title) == ["A confirmation key was removed"])
}

@MainActor @Test func severalAfterAReconnectNameWhoseTheyAreOnce() {
    let told = Told()
    told.store.applyConnectionLost()
    _ = told.said()
    for id in ["q1", "q2"] {
        told.bring(
            .item(
                ItemChange(
                    session: SessionId(rawValue: "s1"),
                    item: .question(MadeUp.question(id, session: "s1")))))
    }
    told.bring(
        .run(
            RunChange(
                run: MadeUp.run(
                    "r1", session: "job-chat",
                    with: ["state": .string("ended"), "reason": .string("failed"), "job": job]))))
    told.store.applyCaughtUp(WatchCaughtUpParams(pos: 20))
    #expect(
        told.said() == [
            NotificationText(
                title: "3 things to look at", body: "Trip to Lisbon, Inbox digest",
                whenHidden: "There are things to look at")
        ])
}

@MainActor @Test func everyHiddenTextIsOneTheMacWasToldOf() {
    // macOS takes these ahead of time, so one missing would show nothing.
    let told = Set(AlertRules.whenHidden.map(\.text))
    #expect(told.isSuperset(of: AlertKind.allCases.map(\.words.text)))
    #expect(told.contains(severalWhenHidden.text))
}

@MainActor @Test func aDeletedChatsReplyIsForgotten() {
    let told = Told()
    _ = told.end(long, reply: "Made-up answer.")
    #expect(told.store.newestReplies.count == 1)
    told.bring(.sessionDeleted(SessionDeleted(session: SessionId(rawValue: "s1"))))
    #expect(told.store.newestReplies.isEmpty)
}

@MainActor @Test func whatACheckFoundIsSaidUnderTheNameOfItsChat() {
    let told = Told()
    let chat = ChecksMadeUp.chat.rawValue
    told.bring(.session(SessionChange(session: MadeUp.session(chat, with: named("Flat hunt")))))
    #expect(told.said(jobs: []).isEmpty)
    #expect(
        told.said(jobs: [ChecksMadeUp.check("lease", found: [("f1", true)])]) == [
            NotificationText(
                title: "Flat hunt", body: "Rosa wrote (f1)", whenHidden: "A check found something")
        ])
}
