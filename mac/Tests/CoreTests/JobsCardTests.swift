// The lines of a job that is about to be set up, as its card and the
// form's review say them.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")

private func shown(_ lines: [JobsCardLine]) -> [String] {
    lines.map { line in
        let value =
            switch line.value {
            case .marked(let text): text.text
            case .line(let line): plain(line)
            }
        return line.name.text + ": " + value
    }
}

private func plain(_ line: JobsLine) -> String {
    line.pieces.map { piece in
        switch piece {
        case .words(let words): words.text
        case .record(let text):
            text.drawnPieces.map { piece in
                if case .shown(let characters) = piece { return characters }
                return "?"
            }.joined()
        }
    }.joined()
}

@Test func aDraftSaysWhatItDoesWhenWhereInWhichModeAndHowItsCheckDid() {
    let draft = JobsMadeUp.draft(
        "draft_1", job: "garden-water", checkDrafted: true,
        jobFields: [
            "days": .array([.string("sun")]), "times": .array([.string("18:00")]),
            "private": .bool(true),
        ],
        planted: [
            (wrong: true, caught: true), (wrong: true, caught: true), (wrong: true, caught: false),
            (wrong: false, caught: true),
        ])
    #expect(
        shown(jobsCardLines(draft, zone: london)) == [
            "Does: Made-up words of a job.",
            "When: Sundays at 6:00 PM, up to 12 hours late",
            "Replies to: This Mac",
            "Mode: Auto",
            "Check: It caught 2 of 3 planted wrong answers and passed 1 of 1 right ones.",
        ])
}

@Test func aCodingJobNamesItsRepository() {
    let repo: [String: Json] = ["repo": .string("made-up/shed"), "base": .string("main")]
    let new = JobsMadeUp.draft(
        "draft_1", job: "tidy-tests", checkDrafted: false, jobFields: repo)
    #expect(shown(jobsCardLines(new, zone: london)).contains("Works in: made-up/shed, from main"))
    let changed = JobsMadeUp.draft(
        "draft_2", job: "tidy-tests", checkDrafted: false, jobFields: repo,
        changed: ["repo", "base"], before: [:])
    #expect(
        shown(jobsCardLines(changed, zone: london)) == [
            "Works in: No repository", "Becomes: made-up/shed, from main",
        ])
}

@Test func theCardNamesThePageAJobIsToKeepUpToDate() {
    let new = JobsMadeUp.draft("draft_1", job: "log", checkDrafted: false, page: "Training log")
    #expect(shown(jobsCardLines(new, zone: london)).contains("Keeps up to date: Training log"))
    let given = JobsMadeUp.draft(
        "draft_2", job: "log", checkDrafted: false, changed: ["keeps"], before: [:],
        page: "Training log")
    #expect(shown(jobsCardLines(given, zone: london)) == ["Keeps up to date: Training log"])
    let keeps: [String: Json] = ["keeps": .string("a-00000000000a")]
    let taken = JobsMadeUp.draft(
        "draft_3", job: "log", checkDrafted: false, changed: ["keeps"], before: keeps)
    #expect(shown(jobsCardLines(taken, zone: london)) == ["Keeps up to date: Nothing"])
    // Another change of a job that keeps one says nothing of it.
    let paused = JobsMadeUp.draft(
        "draft_4", job: "log", checkDrafted: false,
        jobFields: keeps.merging(["repo": .string("made-up/shed")]) { $1 }, changed: ["repo"],
        before: keeps)
    #expect(!shown(jobsCardLines(paused, zone: london)).contains { $0.hasPrefix("Keeps") })
}

private func place(_ name: String, _ to: String, most: Int = 1) -> Json {
    .object([
        "tool": .string("slack__send_message"), "to": .string(to), "name": .string(name),
        "most": .int(most),
    ])
}

@Test func aPlaceAJobSendsToByItselfIsSaidWithItsIdAndThatNothingIsShownFirst() {
    let sends: [String: Json] = [
        "sends": .array([place("#book-club", "C0123ABC"), place("#garden", "C777", most: 3)])
    ]
    let one = "#book-club (C0123ABC) in Slack, at most 1 message each time. You won't see it first."
    let three = "#garden (C777) in Slack, at most 3 messages each time. You won't see them first."
    let new = JobsMadeUp.draft(
        "draft_1", job: "book-club", checkDrafted: true, jobFields: sends)
    let lines = shown(jobsCardLines(new, zone: london))
    #expect(lines.contains("Sends to: \(one)") && lines.contains("Sends to: \(three)"))
    let more = JobsMadeUp.draft(
        "draft_2", job: "book-club", checkDrafted: false, jobFields: sends, changed: ["sends"],
        before: [:])
    #expect(
        shown(jobsCardLines(more, zone: london)) == [
            "Sends to: Nowhere without asking", "Becomes: \(one)", "Becomes: \(three)",
        ])
    let none = JobsMadeUp.draft(
        "draft_3", job: "book-club", checkDrafted: false, changed: ["sends"], before: sends)
    #expect(
        shown(jobsCardLines(none, zone: london)) == [
            "Sends to: \(one)", "Sends to: \(three)", "Becomes: Nowhere without asking",
        ])
    // Another change may change what those people are told, so the card says it too.
    let same = JobsMadeUp.draft(
        "draft_4", job: "book-club", checkDrafted: false, jobFields: sends, changed: ["skill"],
        before: sends)
    #expect(
        shown(jobsCardLines(same, zone: london)).suffix(2) == [
            "Sends to: \(one)", "Sends to: \(three)",
        ])
}

@Test func aNewCheckForTheSameWordsSaysHowItDidInPlaceOfTheOld() {
    func lines(brief: String, before: String) -> [String] {
        shown(
            jobsCardLines(
                JobsMadeUp.draft(
                    "draft_1", job: "garden-water", checkDrafted: true,
                    jobFields: ["check": .string("drafted-2")],
                    planted: [(wrong: true, caught: true)], changed: ["check"],
                    before: ["check": .string(before), "brief": jobsMarked(brief)]),
                zone: london)
        ).suffix(2)
    }
    let caught = "Becomes: It caught 1 of 1 planted wrong answers."
    let same = "Made-up words of a job."
    #expect(lines(brief: same, before: "drafted-1") == ["Check: Its old one", caught])
    #expect(lines(brief: same, before: "claims") == ["Check: None", caught])
    let old = lines(brief: "Older.", before: "drafted-1")
    #expect(old == ["Check: Made for the old words", caught])
}

@Test func whatAJobMayUseAndWhereItLooksFirstAreListed() {
    let draft = JobsMadeUp.draft(
        "draft_1", job: "release-watch", checkDrafted: true,
        jobFields: [
            "reply_place": .string("phone"), "catch_up_hours": .int(1),
            "connector_tools": .array([.string("gmail.search"), .string("gmail.read")]),
            "first_look": .object([
                "addresses": .array([.string("example.org"), .string("example.net")])
            ]),
        ])
    #expect(
        shown(jobsCardLines(draft, zone: london)) == [
            "Does: Made-up words of a job.",
            "When: Every day at 2:15 PM, when a page has changed, up to 1 hour late",
            "Replies to: Your phone",
            "Mode: Auto",
            "May use: gmail.search and gmail.read",
            "Looks first at: example.org and example.net",
            "Check: Drafted with the job. Not tried on planted answers yet",
        ])
}

@Test func aCheckNotDraftedYetSaysSo() {
    let draft = JobsMadeUp.draft("draft_1", job: "inbox-digest", checkDrafted: false)
    #expect(jobsCardCheck(draft) == "Being drafted")
    // A chat's proposal gets no check later, so it is not said to wait for one.
    let proposed = JobsMadeUp.draft(
        "draft_1", job: "inbox-digest", checkDrafted: false, fromChat: "made-up-session")
    #expect(jobsCardCheck(proposed) == "None")
}
