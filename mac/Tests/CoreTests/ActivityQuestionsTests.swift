// The page of past questions: its two groups from the pages of
// `question.history`, and what each row says of whose it was, when, and how
// it ended.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// 2:16:04 PM on Wednesday, December 9, 2026, in London.
private let now = Date(timeIntervalSince1970: 1_796_825_764)

private func asked(
    _ id: String, at time: String, ending: String?, session: String = "ses_one",
    job: String? = nil
) -> String {
    let ended = ending.map { #""\#($0)""# } ?? "null"
    let named = job.map { ActivityMadeUp.jobName($0) } ?? "null"
    return #"""
        {"kind": "question", "id": "\#(id)", "session": "\#(session)", "run": "made-up",
         "step": "made-up", "at": "\#(time)", "expires_at": "2026-12-09T21:00:00Z",
         "level": "press", "accepts": [],
         "summary": {"source": "harness", "text": "made-up \#(id)?", "cut": false, "unseen": []},
         "tool": "made-up", "label": "used_tool", "action_class": "read", "arguments": [],
         "can_undo": false,
         "outward": false, "rule": "made-up", "rule_reason": \#(ActivityMadeUp.harnessText),
         "shown": "made-up", "asked_on": "mac", "job": \#(named), "ending": \#(ended)}
        """#
}

private func page(_ questions: [String]) -> QuestionHistoryReturns {
    ActivityMadeUp.decoded(
        #"{"questions": [\#(questions.joined(separator: ","))], "next": null, "at_pos": 1}"#)
}

@MainActor private func state(_ pages: [[String]], more: MorePages = .end, store: Store = Store())
    -> ActivityQuestionsState
{
    activityQuestionsState(
        PagedList(pages: pages.map(page), more: more), store: store, now: now, zone: london)
}

@MainActor @Test func theLastSevenDaysComeFirstAndOlderQuestionsAfter() {
    let pages = [
        [
            asked("today", at: "2026-12-09T10:00:00Z", ending: "yes"),
            asked("thursday", at: "2026-12-03T00:00:00Z", ending: "no"),
        ],
        [asked("wednesday", at: "2026-12-02T23:59:59Z", ending: "no")],
    ]
    let shown = state(pages, more: .ready)
    #expect(shown.thisWeek.map(\.id.rawValue) == ["today", "thursday"])
    #expect(shown.earlier.map(\.id.rawValue) == ["wednesday"])
    #expect(shown.more == .ready)
}

@MainActor @Test func eachQuestionSaysWhoseItWasWhenAndHowItEnded() {
    let store = Store()
    store.sessions = [
        SessionId(rawValue: "ses_named"): ActivityMadeUp.session("ses_named", name: "Tax papers")
    ]
    let shown = state(
        [
            [
                asked("a", at: "2026-12-09T10:00:00Z", ending: "yes", job: "morning-notes"),
                asked("b", at: "2026-12-08T10:00:00Z", ending: "unexpected", session: "ses_named"),
                asked("c", at: "2026-12-07T10:00:00Z", ending: "expired"),
                asked("d", at: "2026-12-02T10:00:00Z", ending: "made_up_ending"),
                asked("e", at: "2026-11-25T10:00:00Z", ending: nil),
            ]
        ], store: store)
    let rows = shown.thisWeek + shown.earlier
    #expect(
        rows.map(\.title)
            == [
                "made-up a?", "made-up b?", "made-up c?", "made-up d?", "made-up e?",
            ].map {
                QuestionHeading.harness(
                    MarkedText(text: $0, source: .harness, unseen: [], cut: false))
            })
    #expect(
        rows.map(\.name) == [
            .record(RecordText("Morning notes")), .record(RecordText("Tax papers")),
            .words(ActivityWords.unnamed), .words(ActivityWords.unnamed),
            .words(ActivityWords.unnamed),
        ])
    #expect(rows.map(\.when) == ["today", "yesterday", "Monday", "last Wednesday", "Nov 25"])
    #expect(
        rows.map(\.ending) == [
            .words("You said yes."), .words("You said no, and that you did not expect it."),
            .words("No answer came in time, so it was a no."),
            .notKnown(RecordText("made_up_ending", look: .mono)),
            .words("Waiting for your answer"),
        ])
    #expect(rows.map(\.mark) == [.idle, .needs, .idle, .idle, .idle])
}

@Test func pastQuestionsHaveARouteLineThatNeedsTheChats() {
    let line = ActivityRoutes.lines.first { $0.route == .questionHistory }
    #expect(
        line
            == RouteLine(
                route: .questionHistory, screens: ["ActivityQuestions"],
                needs: ["watch", "sessions"]))
}

@MainActor @Test func aRowHasTheQuestionsTitleWithoutItsArgumentLines() {
    let withArgument =
        asked("a", at: "2026-12-09T10:00:00Z", ending: "yes")
        .replacingOccurrences(of: #""made-up a?""#, with: #""made-up a?\n  path: a.txt""#)
        .replacingOccurrences(
            of: #""arguments": []"#,
            with: #""arguments": [{"name": "path", "value": \#(ActivityMadeUp.harnessText)}]"#)
    #expect(
        state([[withArgument]]).thisWeek.map(\.title)
            == [.harness(MarkedText(text: "made-up a?", source: .harness, unseen: [], cut: false))])
}
